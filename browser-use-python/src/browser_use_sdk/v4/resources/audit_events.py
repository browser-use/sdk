"""The audit log routes, with hand-written models that accept field names and give ids as strings."""

from __future__ import annotations

from datetime import date, datetime
from typing import TYPE_CHECKING, Any

from pydantic import ConfigDict, Field

from ..._core.http import AsyncHttpClient, SyncHttpClient
from ..._core.models import BaseModel

if TYPE_CHECKING:
    from uuid import UUID


class AuditEvent(BaseModel):
    """One event of the audit log."""

    model_config = ConfigDict(populate_by_name=True)

    id: str
    project_id: str = Field(alias="projectId")
    credential_id: str | None = Field(None, alias="credentialId")
    credential_kind: str | None = Field(None, alias="credentialKind")
    secret_id: str | None = Field(None, alias="secretId")
    actor_user_id: str | None = Field(None, alias="actorUserId")
    created_at: datetime = Field(alias="createdAt")
    type: str
    source_ip: str | None = Field(None, alias="sourceIp")
    user_agent: str | None = Field(None, alias="userAgent")
    request_id: str | None = Field(None, alias="requestId")
    operation: str | None = None
    resource_id: str | None = Field(None, alias="resourceId")
    status: int | None = None
    detail: dict[str, Any] | None = None


class AuditEventListResponse(BaseModel):
    """One page of audit events; a poll continues at the newest ``next_cursor``, also after a page with no event."""

    model_config = ConfigDict(populate_by_name=True)

    items: list[AuditEvent]
    next_cursor: str = Field(alias="nextCursor")
    has_more: bool = Field(alias="hasMore")


class AuditExport(BaseModel):
    """A signed URL of the audit file of one day."""

    model_config = ConfigDict(populate_by_name=True)

    day: date
    url: str
    expires_in_seconds: int = Field(alias="expiresInSeconds")
    row_count: int = Field(alias="rowCount")
    sha256: str


def _day(value: date | str) -> str:
    return str(value.date() if isinstance(value, datetime) else value)


def _time(value: datetime | str | None) -> str | None:
    if not isinstance(value, datetime):
        return value
    # The API reads RFC 3339, so a datetime must have a time zone.
    if value.utcoffset() is None:
        raise ValueError("from_ and to need a datetime with a time zone")
    return value.isoformat()


def _list_params(
    limit: int | None,
    cursor: str | None,
    credential_id: str | UUID | None,
    type: list[str] | None,
    from_: datetime | str | None,
    to: datetime | str | None,
) -> dict[str, Any]:
    return {
        "limit": limit,
        "cursor": cursor,
        "credentialId": str(credential_id) if credential_id is not None else None,
        "type": type,
        "from": _time(from_),
        "to": _time(to),
    }


class AuditEvents:
    def __init__(self, http: SyncHttpClient) -> None:
        self._http = http

    def list(
        self,
        *,
        limit: int | None = None,
        cursor: str | None = None,
        credential_id: str | UUID | None = None,
        type: list[str] | None = None,
        from_: datetime | str | None = None,
        to: datetime | str | None = None,
    ) -> AuditEventListResponse:
        """List the audit events of the project, oldest first; needs the permission ``audit:read``."""
        return AuditEventListResponse.model_validate(
            self._http.request(
                "GET", "/audit-events", params=_list_params(limit, cursor, credential_id, type, from_, to)
            )
        )

    def export(self, day: date | str) -> AuditExport:
        """Get a signed URL of the audit file of one day (``YYYY-MM-DD``); needs the permission ``audit:read``."""
        return AuditExport.model_validate(
            self._http.request("GET", "/audit-events/exports", params={"day": _day(day)})
        )


class AsyncAuditEvents:
    def __init__(self, http: AsyncHttpClient) -> None:
        self._http = http

    async def list(
        self,
        *,
        limit: int | None = None,
        cursor: str | None = None,
        credential_id: str | UUID | None = None,
        type: list[str] | None = None,
        from_: datetime | str | None = None,
        to: datetime | str | None = None,
    ) -> AuditEventListResponse:
        """List the audit events of the project, oldest first; needs the permission ``audit:read``."""
        return AuditEventListResponse.model_validate(
            await self._http.request(
                "GET", "/audit-events", params=_list_params(limit, cursor, credential_id, type, from_, to)
            )
        )

    async def export(self, day: date | str) -> AuditExport:
        """Get a signed URL of the audit file of one day (``YYYY-MM-DD``); needs the permission ``audit:read``."""
        return AuditExport.model_validate(
            await self._http.request("GET", "/audit-events/exports", params={"day": _day(day)})
        )
