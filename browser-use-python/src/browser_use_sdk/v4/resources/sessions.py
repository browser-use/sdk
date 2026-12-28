from __future__ import annotations

from typing import TYPE_CHECKING, Any

from pydantic import ConfigDict, Field, model_validator

from ..._core import _UNSET
from ..._core.http import AsyncHttpClient, SyncHttpClient
from ..._core.models import BaseModel
from ...generated.v4.models import (
    AttachedFileIds,
    QueuedMessage,
    QueueListResponse,
    SessionCompactResponse,
    SessionCostCapResponse,
    SessionCostResponse,
    SessionInfo,
    SessionListResponse,
    SessionShareInfo,
)

if TYPE_CHECKING:
    from uuid import UUID


class QueueMessageRequest(BaseModel):
    """Body of a queued message: a text, or the ID of a pending instruction to confirm."""

    # The generated model is a union of 2 forms, and this model keeps the constructor and the fields of 3.12.1.
    model_config = ConfigDict(extra="forbid")
    text: str | None = Field(default=None, min_length=1)
    interrupt: bool | None = False
    attached_file_ids: AttachedFileIds | None = Field(default=None, alias="attachedFileIds")
    confirm_input_id: int | None = Field(default=None, alias="confirmInputId", ge=1, le=2147483647)

    @model_validator(mode="after")
    def _text_or_confirmation(self) -> QueueMessageRequest:
        if self.text is None and self.confirm_input_id is None:
            raise ValueError("text or confirmInputId is required")
        if self.confirm_input_id is not None and self.model_fields_set - {"confirm_input_id"}:
            raise ValueError("confirmInputId cannot be combined with text, interrupt, or attachedFileIds")
        return self


def _build_message_body(
    text: str | None,
    interrupt: bool | None,
    attached_file_ids: list[str | UUID] | None,
    confirm_input_id: int | None,
    extra: dict[str, Any],
) -> dict[str, Any]:
    body: dict[str, Any] = {}
    if text is not None:
        body["text"] = text
    if confirm_input_id is not None:
        body["confirmInputId"] = confirm_input_id
    if interrupt is not None:
        body["interrupt"] = interrupt
    if attached_file_ids is not None:
        body["attachedFileIds"] = [str(f) for f in attached_file_ids]
    body.update(extra)
    return body


class Sessions:
    def __init__(self, http: SyncHttpClient) -> None:
        self._http = http

    def list(
        self,
        *,
        cursor: str | None = None,
        limit: int | None = None,
    ) -> SessionListResponse:
        """List sessions with cursor-based pagination, most recent first."""
        return SessionListResponse.model_validate(
            self._http.request(
                "GET",
                "/sessions",
                params={
                    "cursor": cursor,
                    "limit": limit,
                },
            )
        )

    def get(self, session_id: str | UUID) -> SessionInfo:
        """Get session metadata (latest run id, status, ...)."""
        return SessionInfo.model_validate(
            self._http.request("GET", f"/sessions/{session_id}")
        )

    def compact(self, session_id: str | UUID) -> SessionCompactResponse:
        """Request compaction of the session context."""
        return SessionCompactResponse.model_validate(
            self._http.request("POST", f"/sessions/{session_id}/compact")
        )

    def purge(self, session_id: str | UUID) -> None:
        """Immediately purge all data for a session on a ZDR-enabled project."""
        self._http.request("POST", f"/sessions/{session_id}/purge")

    def update(
        self,
        session_id: str | UUID,
        *,
        title: str | None = _UNSET,  # type: ignore[assignment]
        **extra: Any,
    ) -> SessionInfo:
        """Rename a session; pass ``title=None`` to clear its name."""
        body: dict[str, Any] = {}
        if title is not _UNSET:
            body["title"] = title
        body.update(extra)
        return SessionInfo.model_validate(
            self._http.request("PATCH", f"/sessions/{session_id}", json=body)
        )

    def delete(self, session_id: str | UUID) -> None:
        """Delete a session, cancelling its active run and pending messages."""
        self._http.request_idempotent("DELETE", f"/sessions/{session_id}")

    def cost(self, session_id: str | UUID) -> SessionCostResponse:
        """Get what the session has cost so far: LLM, search, browser and proxy."""
        return SessionCostResponse.model_validate(
            self._http.request("GET", f"/sessions/{session_id}/cost")
        )

    def update_cost_cap(
        self, session_id: str | UUID, *, max_cost_usd: float | str, **extra: Any
    ) -> SessionCostCapResponse:
        """Set the USD spend cap (``max_cost_usd``)."""
        return SessionCostCapResponse.model_validate(
            self._http.request(
                "PATCH",
                f"/sessions/{session_id}/cost-cap",
                json={"maxCostUsd": max_cost_usd, **extra},
            )
        )

    def get_share(self, session_id: str | UUID) -> SessionShareInfo | None:
        """Get the session's public share link, or None if it was never shared."""
        data = self._http.request("GET", f"/sessions/{session_id}/share")
        return None if data is None else SessionShareInfo.model_validate(data)

    def create_share(
        self, session_id: str | UUID, *, ttl_seconds: int | None = None, **extra: Any
    ) -> SessionShareInfo:
        """Enable a public share link for the session, reusing its token if one exists."""
        body: dict[str, Any] = {} if ttl_seconds is None else {"ttlSeconds": ttl_seconds}
        body.update(extra)
        return SessionShareInfo.model_validate(
            self._http.request("POST", f"/sessions/{session_id}/share", json=body or None)
        )

    def update_share(
        self, session_id: str | UUID, *, is_active: bool, **extra: Any
    ) -> SessionShareInfo:
        """Turn the session's public share link on or off."""
        return SessionShareInfo.model_validate(
            self._http.request(
                "PUT",
                f"/sessions/{session_id}/share",
                json={"isActive": is_active, **extra},
            )
        )

    def send_message(
        self,
        session_id: str | UUID,
        text: str | None = None,
        *,
        interrupt: bool | None = None,
        attached_file_ids: list[str | UUID] | None = None,
        deduplicate: str | None = None,
        confirm_input_id: int | None = None,
        **extra: Any,
    ) -> QueuedMessage:
        """Send a message to the session.

        Runs as the next turn when the session is busy; pass ``interrupt=True``
        to cancel the active run so the message runs immediately. Pass
        ``deduplicate="exact-text-v1"`` to reuse an equivalent queued message.
        """
        request_kwargs: dict[str, Any] = {
            "json": _build_message_body(text, interrupt, attached_file_ids, confirm_input_id, extra)
        }
        if deduplicate is not None:
            request_kwargs["headers"] = {"X-V4-Queue-Deduplicate": deduplicate}
        return QueuedMessage.model_validate(
            self._http.request("POST", f"/sessions/{session_id}/queue", **request_kwargs)
        )

    def queue(self, session_id: str | UUID) -> QueueListResponse:
        """List the session's pending queued messages."""
        return QueueListResponse.model_validate(
            self._http.request("GET", f"/sessions/{session_id}/queue")
        )

    def get_message(self, session_id: str | UUID, message_id: int) -> QueuedMessage:
        """Get one queued message, including terminal handoff states."""
        return QueuedMessage.model_validate(
            self._http.request("GET", f"/sessions/{session_id}/queue/{message_id}")
        )

    def remove_message(self, session_id: str | UUID, message_id: int) -> QueuedMessage:
        """Remove a pending message from the session's queue."""
        return QueuedMessage.model_validate(
            self._http.request("DELETE", f"/sessions/{session_id}/queue/{message_id}")
        )


class AsyncSessions:
    def __init__(self, http: AsyncHttpClient) -> None:
        self._http = http

    async def list(
        self,
        *,
        cursor: str | None = None,
        limit: int | None = None,
    ) -> SessionListResponse:
        """List sessions with cursor-based pagination, most recent first."""
        return SessionListResponse.model_validate(
            await self._http.request(
                "GET",
                "/sessions",
                params={
                    "cursor": cursor,
                    "limit": limit,
                },
            )
        )

    async def get(self, session_id: str | UUID) -> SessionInfo:
        """Get session metadata (latest run id, status, ...)."""
        return SessionInfo.model_validate(
            await self._http.request("GET", f"/sessions/{session_id}")
        )

    async def compact(self, session_id: str | UUID) -> SessionCompactResponse:
        """Request compaction of the session context."""
        return SessionCompactResponse.model_validate(
            await self._http.request("POST", f"/sessions/{session_id}/compact")
        )

    async def purge(self, session_id: str | UUID) -> None:
        """Immediately purge all data for a session on a ZDR-enabled project."""
        await self._http.request("POST", f"/sessions/{session_id}/purge")

    async def update(
        self,
        session_id: str | UUID,
        *,
        title: str | None = _UNSET,  # type: ignore[assignment]
        **extra: Any,
    ) -> SessionInfo:
        """Rename a session; pass ``title=None`` to clear its name."""
        body: dict[str, Any] = {}
        if title is not _UNSET:
            body["title"] = title
        body.update(extra)
        return SessionInfo.model_validate(
            await self._http.request("PATCH", f"/sessions/{session_id}", json=body)
        )

    async def delete(self, session_id: str | UUID) -> None:
        """Delete a session, cancelling its active run and pending messages."""
        await self._http.request_idempotent("DELETE", f"/sessions/{session_id}")

    async def cost(self, session_id: str | UUID) -> SessionCostResponse:
        """Get what the session has cost so far: LLM, search, browser and proxy."""
        return SessionCostResponse.model_validate(
            await self._http.request("GET", f"/sessions/{session_id}/cost")
        )

    async def update_cost_cap(
        self, session_id: str | UUID, *, max_cost_usd: float | str, **extra: Any
    ) -> SessionCostCapResponse:
        """Set the USD spend cap (``max_cost_usd``)."""
        return SessionCostCapResponse.model_validate(
            await self._http.request(
                "PATCH",
                f"/sessions/{session_id}/cost-cap",
                json={"maxCostUsd": max_cost_usd, **extra},
            )
        )

    async def get_share(self, session_id: str | UUID) -> SessionShareInfo | None:
        """Get the session's public share link, or None if it was never shared."""
        data = await self._http.request("GET", f"/sessions/{session_id}/share")
        return None if data is None else SessionShareInfo.model_validate(data)

    async def create_share(
        self, session_id: str | UUID, *, ttl_seconds: int | None = None, **extra: Any
    ) -> SessionShareInfo:
        """Enable a public share link for the session, reusing its token if one exists."""
        body: dict[str, Any] = {} if ttl_seconds is None else {"ttlSeconds": ttl_seconds}
        body.update(extra)
        return SessionShareInfo.model_validate(
            await self._http.request("POST", f"/sessions/{session_id}/share", json=body or None)
        )

    async def update_share(
        self, session_id: str | UUID, *, is_active: bool, **extra: Any
    ) -> SessionShareInfo:
        """Turn the session's public share link on or off."""
        return SessionShareInfo.model_validate(
            await self._http.request(
                "PUT",
                f"/sessions/{session_id}/share",
                json={"isActive": is_active, **extra},
            )
        )

    async def send_message(
        self,
        session_id: str | UUID,
        text: str | None = None,
        *,
        interrupt: bool | None = None,
        attached_file_ids: list[str | UUID] | None = None,
        deduplicate: str | None = None,
        confirm_input_id: int | None = None,
        **extra: Any,
    ) -> QueuedMessage:
        """Send a message to the session.

        Runs as the next turn when the session is busy; pass ``interrupt=True``
        to cancel the active run so the message runs immediately. Pass
        ``deduplicate="exact-text-v1"`` to reuse an equivalent queued message.
        """
        request_kwargs: dict[str, Any] = {
            "json": _build_message_body(text, interrupt, attached_file_ids, confirm_input_id, extra)
        }
        if deduplicate is not None:
            request_kwargs["headers"] = {"X-V4-Queue-Deduplicate": deduplicate}
        return QueuedMessage.model_validate(
            await self._http.request(
                "POST", f"/sessions/{session_id}/queue", **request_kwargs
            )
        )

    async def queue(self, session_id: str | UUID) -> QueueListResponse:
        """List the session's pending queued messages."""
        return QueueListResponse.model_validate(
            await self._http.request("GET", f"/sessions/{session_id}/queue")
        )

    async def get_message(
        self, session_id: str | UUID, message_id: int
    ) -> QueuedMessage:
        """Get one queued message, including terminal handoff states."""
        return QueuedMessage.model_validate(
            await self._http.request(
                "GET", f"/sessions/{session_id}/queue/{message_id}"
            )
        )

    async def remove_message(self, session_id: str | UUID, message_id: int) -> QueuedMessage:
        """Remove a pending message from the session's queue."""
        return QueuedMessage.model_validate(
            await self._http.request("DELETE", f"/sessions/{session_id}/queue/{message_id}")
        )
