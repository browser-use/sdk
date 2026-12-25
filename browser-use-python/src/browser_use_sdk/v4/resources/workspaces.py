from __future__ import annotations

import asyncio
import mimetypes
from pathlib import Path
from typing import TYPE_CHECKING, Any

import httpx
from pydantic import BaseModel, ConfigDict, Field

from ..._core import _UNSET
from ..._core.http import AsyncHttpClient, SyncHttpClient, check_upload_response
from ...generated.v4.models import (
    WorkspaceFileListResponse,
    WorkspaceFileUploadItem,
    WorkspaceFileUploadResponse,
    WorkspaceFileUploadResponseItem,
    WorkspaceInfo,
    WorkspaceSizeInfo,
)

if TYPE_CHECKING:
    from uuid import UUID


class WorkspaceListResponse(BaseModel):
    """One page of workspaces."""

    model_config = ConfigDict(populate_by_name=True)

    items: list[WorkspaceInfo]
    total_items: int = Field(alias="totalItems")
    page_number: int = Field(alias="pageNumber")
    page_size: int = Field(alias="pageSize")


def _guess_content_type(path: str) -> str:
    ct, _ = mimetypes.guess_type(path)
    return ct or "application/octet-stream"


def _presign_items(resolved: list[Path]) -> list[WorkspaceFileUploadItem]:
    """Build the presign request from each file's size via `stat` — no payload
    held in memory yet. Bytes are read one file at a time at PUT time (see
    `_read_checked`) so a multi-file upload never buffers everything at once."""
    return [
        WorkspaceFileUploadItem(
            name=p.name,
            contentType=_guess_content_type(str(p)),
            size=p.stat().st_size,
        )
        for p in resolved
    ]


def _read_checked(path: Path, expected_size: int) -> bytes:
    """Read a file's bytes and confirm they match the size sent at presign time.

    The presigned URL is pinned to the stat'd size; if the file changed between
    stat and read the PUT would fail opaquely, so we catch it here with a clear
    error instead."""
    data = path.read_bytes()
    if len(data) != expected_size:
        raise ValueError(
            f"File {path} changed size during upload (presigned {expected_size} bytes, "
            f"read {len(data)}). Retry the upload."
        )
    return data


def _check_presign_length(
    resp_files: list[WorkspaceFileUploadResponseItem],
    items: list[WorkspaceFileUploadItem],
) -> None:
    """Raise a descriptive error if the presign response is short an upload URL."""
    if len(resp_files) < len(items):
        missing = ", ".join(
            f"{it.name} (position {len(resp_files) + i})"
            for i, it in enumerate(items[len(resp_files) :])
        )
        raise ValueError(
            f"Presign response has {len(resp_files)} upload URL(s) but "
            f"{len(items)} file(s) were requested. Missing upload URL for: {missing}"
        )


class Workspaces:
    def __init__(self, http: SyncHttpClient) -> None:
        self._http = http

    def create(
        self,
        *,
        name: str | None = None,
        **extra: Any,
    ) -> WorkspaceInfo:
        """Create a new workspace."""
        body: dict[str, Any] = {}
        if name is not None:
            body["name"] = name
        body.update(extra)
        return WorkspaceInfo.model_validate(
            self._http.request("POST", "/workspaces", json=body)
        )

    def list(
        self,
        *,
        page_size: int | None = None,
        page_number: int | None = None,
    ) -> WorkspaceListResponse:
        """List the workspaces of the project."""
        return WorkspaceListResponse.model_validate(
            self._http.request(
                "GET", "/workspaces", params={"pageSize": page_size, "pageNumber": page_number}
            )
        )

    def get(self, workspace_id: str | UUID) -> WorkspaceInfo:
        """Get workspace details."""
        return WorkspaceInfo.model_validate(
            self._http.request("GET", f"/workspaces/{workspace_id}")
        )

    def update(
        self,
        workspace_id: str | UUID,
        *,
        name: str | None = _UNSET,  # type: ignore[assignment]
        **extra: Any,
    ) -> WorkspaceInfo:
        """Rename a workspace; pass ``name=None`` to clear its name."""
        body: dict[str, Any] = {}
        if name is not _UNSET:
            body["name"] = name
        body.update(extra)
        return WorkspaceInfo.model_validate(
            self._http.request("PATCH", f"/workspaces/{workspace_id}", json=body)
        )

    def delete(self, workspace_id: str | UUID) -> None:
        """Archive a workspace."""
        self._http.request("DELETE", f"/workspaces/{workspace_id}")

    def size(self, workspace_id: str | UUID) -> WorkspaceSizeInfo:
        """Get current storage usage and the workspace quota."""
        return WorkspaceSizeInfo.model_validate(
            self._http.request("GET", f"/workspaces/{workspace_id}/size")
        )

    def files(
        self,
        workspace_id: str | UUID,
        *,
        prefix: str | None = None,
        limit: int | None = None,
        cursor: str | None = None,
        include_urls: bool | None = None,
        content_disposition: str | None = None,
    ) -> WorkspaceFileListResponse:
        """List files in a workspace with cursor-based pagination."""
        return WorkspaceFileListResponse.model_validate(
            self._http.request(
                "GET",
                f"/workspaces/{workspace_id}/files",
                params={
                    "prefix": prefix,
                    "limit": limit,
                    "cursor": cursor,
                    "includeUrls": include_urls,
                    "contentDisposition": content_disposition,
                },
            )
        )

    def upload_files(
        self,
        workspace_id: str | UUID,
        files: list[WorkspaceFileUploadItem],
        *,
        allow_overrides: bool = True,
        **extra: Any,
    ) -> WorkspaceFileUploadResponse:
        """Get presigned PUT URLs for workspace file uploads."""
        body: dict[str, Any] = {
            "files": [f.model_dump(by_alias=True, exclude_none=True) for f in files],
            "allowOverrides": allow_overrides,
        }
        body.update(extra)
        return WorkspaceFileUploadResponse.model_validate(
            self._http.request(
                "POST",
                f"/workspaces/{workspace_id}/files/upload",
                json=body,
            )
        )

    def delete_file(self, workspace_id: str | UUID, *, path: str) -> None:
        """Delete one exact path from a workspace."""
        self._http.request(
            "DELETE",
            f"/workspaces/{workspace_id}/files",
            params={"path": path},
        )

    def upload(
        self,
        workspace_id: str | UUID,
        *paths: str | Path,
    ) -> list[WorkspaceFileUploadResponseItem]:
        """Upload local files to a workspace: presign + PUT in one call.

        Returns the upload items — pass their ``id``s as ``attached_file_ids``
        in ``runs.create()`` to attach the files to a run.

        Usage::

            uploaded = client.workspaces.upload(ws_id, "data.csv")
            client.runs.create("...", workspace_id=ws_id, attached_file_ids=[f.id for f in uploaded])
        

        Each file is read at PUT time and its byte length checked against the
        presigned size; a size change raises. Don't modify a file while it is
        being uploaded — a same-length in-place edit could upload newer bytes.
        """
        if not paths:
            raise ValueError("at least one file path is required")
        resolved = [Path(p) for p in paths]
        items = _presign_items(resolved)
        resp = self.upload_files(workspace_id, items)
        _check_presign_length(resp.files, items)
        # Read + PUT one file at a time so only one payload is ever in memory.
        with httpx.Client(timeout=60) as http:
            for path, item, resp_item in zip(resolved, items, resp.files):
                data = _read_checked(path, item.size)
                r = http.put(
                    resp_item.upload_url,
                    content=data,
                    headers={"Content-Type": item.content_type or "application/octet-stream"},
                )
                check_upload_response(r)
                del r, data
        return list(resp.files)


class AsyncWorkspaces:
    def __init__(self, http: AsyncHttpClient) -> None:
        self._http = http

    async def create(
        self,
        *,
        name: str | None = None,
        **extra: Any,
    ) -> WorkspaceInfo:
        """Create a new workspace."""
        body: dict[str, Any] = {}
        if name is not None:
            body["name"] = name
        body.update(extra)
        return WorkspaceInfo.model_validate(
            await self._http.request("POST", "/workspaces", json=body)
        )

    async def list(
        self,
        *,
        page_size: int | None = None,
        page_number: int | None = None,
    ) -> WorkspaceListResponse:
        """List the workspaces of the project."""
        return WorkspaceListResponse.model_validate(
            await self._http.request(
                "GET", "/workspaces", params={"pageSize": page_size, "pageNumber": page_number}
            )
        )

    async def get(self, workspace_id: str | UUID) -> WorkspaceInfo:
        """Get workspace details."""
        return WorkspaceInfo.model_validate(
            await self._http.request("GET", f"/workspaces/{workspace_id}")
        )

    async def update(
        self,
        workspace_id: str | UUID,
        *,
        name: str | None = _UNSET,  # type: ignore[assignment]
        **extra: Any,
    ) -> WorkspaceInfo:
        """Rename a workspace; pass ``name=None`` to clear its name."""
        body: dict[str, Any] = {}
        if name is not _UNSET:
            body["name"] = name
        body.update(extra)
        return WorkspaceInfo.model_validate(
            await self._http.request(
                "PATCH", f"/workspaces/{workspace_id}", json=body
            )
        )

    async def delete(self, workspace_id: str | UUID) -> None:
        """Archive a workspace."""
        await self._http.request("DELETE", f"/workspaces/{workspace_id}")

    async def size(self, workspace_id: str | UUID) -> WorkspaceSizeInfo:
        """Get current storage usage and the workspace quota."""
        return WorkspaceSizeInfo.model_validate(
            await self._http.request("GET", f"/workspaces/{workspace_id}/size")
        )

    async def files(
        self,
        workspace_id: str | UUID,
        *,
        prefix: str | None = None,
        limit: int | None = None,
        cursor: str | None = None,
        include_urls: bool | None = None,
        content_disposition: str | None = None,
    ) -> WorkspaceFileListResponse:
        """List files in a workspace with cursor-based pagination."""
        return WorkspaceFileListResponse.model_validate(
            await self._http.request(
                "GET",
                f"/workspaces/{workspace_id}/files",
                params={
                    "prefix": prefix,
                    "limit": limit,
                    "cursor": cursor,
                    "includeUrls": include_urls,
                    "contentDisposition": content_disposition,
                },
            )
        )

    async def upload_files(
        self,
        workspace_id: str | UUID,
        files: list[WorkspaceFileUploadItem],
        *,
        allow_overrides: bool = True,
        **extra: Any,
    ) -> WorkspaceFileUploadResponse:
        """Get presigned PUT URLs for workspace file uploads."""
        body: dict[str, Any] = {
            "files": [f.model_dump(by_alias=True, exclude_none=True) for f in files],
            "allowOverrides": allow_overrides,
        }
        body.update(extra)
        return WorkspaceFileUploadResponse.model_validate(
            await self._http.request(
                "POST",
                f"/workspaces/{workspace_id}/files/upload",
                json=body,
            )
        )

    async def delete_file(self, workspace_id: str | UUID, *, path: str) -> None:
        """Delete one exact path from a workspace."""
        await self._http.request(
            "DELETE",
            f"/workspaces/{workspace_id}/files",
            params={"path": path},
        )

    async def upload(
        self,
        workspace_id: str | UUID,
        *paths: str | Path,
    ) -> list[WorkspaceFileUploadResponseItem]:
        """Upload local files to a workspace: presign + PUT in one call.

        Returns the upload items — pass their ``id``s as ``attached_file_ids``
        in ``runs.create()`` to attach the files to a run.

        Usage::

            uploaded = await client.workspaces.upload(ws_id, "data.csv")
        

        Each file is read at PUT time and its byte length checked against the
        presigned size; a size change raises. Don't modify a file while it is
        being uploaded — a same-length in-place edit could upload newer bytes.
        """
        if not paths:
            raise ValueError("at least one file path is required")
        resolved = [Path(p) for p in paths]
        # stat is cheap; run it off the loop anyway to keep all disk I/O on a
        # thread. No payload in memory here — bytes are read per-file below.
        items = await asyncio.to_thread(_presign_items, resolved)
        resp = await self.upload_files(workspace_id, items)
        _check_presign_length(resp.files, items)
        # Read + PUT one file at a time (reads offloaded to a thread) so only one
        # payload is ever in memory and the event loop never blocks on disk.
        async with httpx.AsyncClient(timeout=60) as http:
            for path, item, resp_item in zip(resolved, items, resp.files):
                data = await asyncio.to_thread(_read_checked, path, item.size)
                r = await http.put(
                    resp_item.upload_url,
                    content=data,
                    headers={"Content-Type": item.content_type or "application/octet-stream"},
                )
                check_upload_response(r)
                del r, data
        return list(resp.files)
