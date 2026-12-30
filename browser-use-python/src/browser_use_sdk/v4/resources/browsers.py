from __future__ import annotations

from datetime import datetime
from collections.abc import Sequence
from typing import TYPE_CHECKING, Any, Literal
from uuid import uuid4

from pydantic import ConfigDict, Field

from ..._core import _UNSET
from ..._core.http import AsyncHttpClient, SyncHttpClient
from ..._core.models import BaseModel
from ...generated.v4.models import (
    BrowserAccessEventList,
    BrowserAccessTokenList,
    BrowserAccessTokenRevoked,
    BrowserDownloadListResponse,
    BrowserProxyView,
    BrowserSecureTokensResponse,
    BrowserSessionItemView,
    BrowserSessionListResponse,
    BrowserSessionView,
    CustomProxy,
    Mode2 as BrowserProxyMode,
    SecureFileBinding,
    SecureLinkBinding,
    SecureTokenBinding,
)
from .runs import _secure_tokens_body

if TYPE_CHECKING:
    from uuid import UUID


class BrowserConnection(BaseModel):
    """What a CDP client needs to connect: a WebSocket URL and the header with a short-lived token."""

    url: str
    # The repr leaves the token out, so a log line of the connection holds no secret.
    headers: dict[str, str] = Field(repr=False)
    token: str = Field(repr=False)
    expires_at: datetime


class BrowserLiveLink(BaseModel):
    """A short-lived link to the live view of a browser."""

    model_config = ConfigDict(extra="allow", populate_by_name=True)

    live_url: str = Field(alias="liveUrl")


class BrowserUploadUrl(BaseModel):
    """A presigned form: POST ``fields`` and then the file as multipart form data to ``url``."""

    model_config = ConfigDict(populate_by_name=True)

    url: str
    method: str
    fields: dict[str, str]
    file_name: str = Field(alias="fileName")
    expires_in: int = Field(alias="expiresIn")


def _connection(minted: dict[str, Any]) -> BrowserConnection:
    base = minted["cdpBaseUrl"]
    return BrowserConnection(
        url="ws" + base[len("http"):] if base.startswith("http") else base,
        headers={"Authorization": f"Bearer {minted['token']}"},
        token=minted["token"],
        expires_at=minted["expiresAt"],
    )


def _build_connect_body(
    ttl_seconds: int, allowed_cidrs: list[str] | None, extra: dict[str, Any]
) -> dict[str, Any]:
    body: dict[str, Any] = {"ttlSeconds": ttl_seconds}
    if allowed_cidrs is not None:
        body["allowedCidrs"] = allowed_cidrs
    body.update(extra)
    return body


def _build_live_link_body(
    ttl_seconds: int | None, mode: Literal["view", "interact"] | None, extra: dict[str, Any]
) -> dict[str, Any]:
    body: dict[str, Any] = {}
    if ttl_seconds is not None:
        body["ttlSeconds"] = ttl_seconds
    if mode is not None:
        body["mode"] = mode
    body.update(extra)
    return body


def _build_create_body(
    *,
    profile_id: str | None = None,
    network_policy_id: str | UUID | None = None,
    proxy_country_code: str | None = _UNSET,  # type: ignore[assignment]
    metadata: dict[str, str] | None = None,
    timeout: int | None = None,
    browser_screen_width: int | None = None,
    browser_screen_height: int | None = None,
    allow_resizing: bool | None = None,
    pdf_renderer_enabled: bool | None = None,
    solve_captchas: bool | None = None,
    custom_proxy: CustomProxy | None = None,
    enable_recording: bool | None = None,
    extension_ids: list[str] | None = None,
    secure_tokens: Sequence[SecureTokenBinding | SecureLinkBinding | dict[str, Any]] | None = None,
    **extra: Any,
) -> dict[str, Any]:
    if metadata is not None and len(metadata) > 10:
        raise ValueError("metadata supports at most 10 key-value pairs")

    body: dict[str, Any] = {}
    if profile_id is not None:
        body["profileId"] = profile_id
    if network_policy_id is not None:
        body["networkPolicyId"] = str(network_policy_id)
    if proxy_country_code is not _UNSET:
        body["proxyCountryCode"] = (
            proxy_country_code.lower()
            if isinstance(proxy_country_code, str)
            else proxy_country_code
        )
    if metadata is not None:
        body["metadata"] = metadata
    if timeout is not None:
        body["timeout"] = timeout
    if browser_screen_width is not None:
        body["browserScreenWidth"] = browser_screen_width
    if browser_screen_height is not None:
        body["browserScreenHeight"] = browser_screen_height
    if allow_resizing is not None:
        body["allowResizing"] = allow_resizing
    if pdf_renderer_enabled is not None:
        body["pdfRendererEnabled"] = pdf_renderer_enabled
    if solve_captchas is not None:
        body["solveCaptchas"] = solve_captchas
    if custom_proxy is not None:
        body["customProxy"] = custom_proxy.model_dump(by_alias=True, exclude_none=True, mode="json")
    if enable_recording is not None:
        body["enableRecording"] = enable_recording
    if extension_ids is not None:
        body["extensionIds"] = extension_ids
    if secure_tokens is not None:
        body["secureTokens"] = _secure_tokens_body(secure_tokens)
    body.update(extra)
    return body


def _build_proxy_body(
    mode: BrowserProxyMode | Literal["managed", "direct", "custom"] | None,
    country: str | None,
    target: str | None,
    rotate: bool | None,
    custom_proxy: CustomProxy | None,
    extra: dict[str, Any],
) -> dict[str, Any] | None:
    body: dict[str, Any] = {}
    if mode is not None:
        body["mode"] = mode.value if isinstance(mode, BrowserProxyMode) else mode
    if country is not None:
        body["country"] = country
    if target is not None:
        body["target"] = target
    if rotate is not None:
        body["rotate"] = rotate
    if custom_proxy is not None:
        body["customProxy"] = custom_proxy.model_dump(by_alias=True, exclude_none=True, mode="json")
    body.update(extra)
    return body or None


class Browsers:
    def __init__(self, http: SyncHttpClient) -> None:
        self._http = http

    def create(
        self,
        *,
        profile_id: str | None = None,
        network_policy_id: str | UUID | None = None,
        proxy_country_code: str | None = _UNSET,  # type: ignore[assignment]
        metadata: dict[str, str] | None = None,
        timeout: int | None = None,
        browser_screen_width: int | None = None,
        browser_screen_height: int | None = None,
        allow_resizing: bool | None = None,
        pdf_renderer_enabled: bool | None = None,
        solve_captchas: bool | None = None,
        custom_proxy: CustomProxy | None = None,
        enable_recording: bool | None = None,
        extension_ids: list[str] | None = None,
        secure_tokens: Sequence[SecureTokenBinding | SecureLinkBinding | dict[str, Any]] | None = None,
        idempotency_key: str | None = None,
        **extra: Any,
    ) -> BrowserSessionItemView:
        """Create a new standalone browser session; a repeat with the same ``idempotency_key`` returns the first browser of a restricted credential."""
        body = _build_create_body(
            profile_id=profile_id,
            network_policy_id=network_policy_id,
            proxy_country_code=proxy_country_code,
            metadata=metadata,
            timeout=timeout,
            browser_screen_width=browser_screen_width,
            browser_screen_height=browser_screen_height,
            allow_resizing=allow_resizing,
            pdf_renderer_enabled=pdf_renderer_enabled,
            solve_captchas=solve_captchas,
            custom_proxy=custom_proxy,
            enable_recording=enable_recording,
            extension_ids=extension_ids,
            secure_tokens=secure_tokens,
            **extra,
        )
        return BrowserSessionItemView.model_validate(
            self._http.request(
                "POST",
                "/browsers",
                json=body,
                headers={"Idempotency-Key": idempotency_key or str(uuid4())},
            )
        )

    def connect(
        self,
        session_id: str | UUID,
        *,
        ttl_seconds: int = 60,
        allowed_cidrs: list[str] | None = None,
        **extra: Any,
    ) -> BrowserConnection:
        """Mint an access token that a CDP client must use within ``ttl_seconds`` (a single-use ticket for a restricted credential), and return its WebSocket URL and headers."""
        body = _build_connect_body(ttl_seconds, allowed_cidrs, extra)
        return _connection(
            self._http.request("POST", f"/browsers/{session_id}/access-tokens", json=body)
        )

    def connect_over_cdp(self, playwright: Any, session_id: str | UUID, **connect: Any) -> Any:
        """Connect Playwright to the browser with a new access token; pass Playwright's ``chromium`` object."""
        connection = self.connect(session_id, **connect)
        return playwright.connect_over_cdp(connection.url, headers=connection.headers)

    def access_tokens(self, session_id: str | UUID) -> BrowserAccessTokenList:
        """List the live access tokens of the browser, with no token value."""
        return BrowserAccessTokenList.model_validate(
            self._http.request("GET", f"/browsers/{session_id}/access-tokens")
        )

    def revoke_access_token(self, session_id: str | UUID, token_id: str) -> BrowserAccessTokenRevoked:
        """Revoke one access token of the browser and close its connections; a viewer token answers 409."""
        return BrowserAccessTokenRevoked.model_validate(
            self._http.request("DELETE", f"/browsers/{session_id}/access-tokens/{token_id}")
        )

    def revoke_all_access_tokens(self, session_id: str | UUID) -> BrowserAccessTokenRevoked:
        """Revoke each access token of the browser and close its connections."""
        return BrowserAccessTokenRevoked.model_validate(
            self._http.request("POST", f"/browsers/{session_id}/access-tokens/revoke-all")
        )

    def access_events(
        self, session_id: str | UUID, *, cursor: str | None = None, limit: int | None = None
    ) -> BrowserAccessEventList:
        """List the token and connection events of the browser, oldest first."""
        return BrowserAccessEventList.model_validate(
            self._http.request(
                "GET", f"/browsers/{session_id}/access-events", params={"cursor": cursor, "limit": limit}
            )
        )

    def live_link(
        self,
        session_id: str | UUID,
        *,
        ttl_seconds: int | None = None,
        mode: Literal["view", "interact"] | None = None,
        **extra: Any,
    ) -> BrowserLiveLink:
        """Mint a short-lived link to the live view of the browser."""
        body = _build_live_link_body(ttl_seconds, mode, extra)
        return BrowserLiveLink.model_validate(
            self._http.request("POST", f"/browsers/{session_id}/live-links", json=body)
        )

    def add_secure_tokens(
        self,
        session_id: str | UUID,
        secure_tokens: Sequence[SecureTokenBinding | SecureLinkBinding | SecureFileBinding | dict[str, Any]],
        **extra: Any,
    ) -> BrowserSecureTokensResponse:
        """Add secure tokens to a standalone browser while it runs. Returns all secure tokens of the browser."""
        return BrowserSecureTokensResponse.model_validate(
            self._http.request(
                "POST",
                f"/browsers/{session_id}/secure-tokens",
                json={"secureTokens": _secure_tokens_body(secure_tokens), **extra},
            )
        )

    def stop(self, session_id: str | UUID) -> BrowserSessionView:
        """Stop a browser session and refund its unused time."""
        return BrowserSessionView.model_validate(
            self._http.request(
                "PATCH", f"/browsers/{session_id}", json={"action": "stop"}
            )
        )

    def list(
        self,
        *,
        page_size: int | None = None,
        page_number: int | None = None,
        filter_by: str | None = None,
        agent_session_id: str | UUID | None = None,
        metadata: list[str] | None = None,
    ) -> BrowserSessionListResponse:
        """List browser sessions; ``metadata`` terms are ``key`` or ``key=value``."""
        return BrowserSessionListResponse.model_validate(
            self._http.request(
                "GET",
                "/browsers",
                params={
                    "pageSize": page_size,
                    "pageNumber": page_number,
                    "filterBy": filter_by,
                    "agentSessionId": (
                        str(agent_session_id) if agent_session_id is not None else None
                    ),
                    "metadata": metadata,
                },
            )
        )

    def get(self, session_id: str | UUID) -> BrowserSessionView:
        """Get a browser session, including its recording URL when ready."""
        return BrowserSessionView.model_validate(
            self._http.request("GET", f"/browsers/{session_id}")
        )

    def get_proxy(self, session_id: str | UUID) -> BrowserProxyView:
        """Get the proxy for a browser session."""
        return BrowserProxyView.model_validate(
            self._http.request("GET", f"/browsers/{session_id}/proxy")
        )

    def update_proxy(
        self,
        session_id: str | UUID,
        *,
        mode: BrowserProxyMode | Literal["managed", "direct", "custom"] | None = None,
        country: str | None = None,
        target: str | None = None,
        rotate: bool | None = None,
        custom_proxy: CustomProxy | None = None,
        **extra: Any,
    ) -> BrowserProxyView:
        """Update the proxy for a browser session."""
        body = _build_proxy_body(mode, country, target, rotate, custom_proxy, extra)
        return BrowserProxyView.model_validate(
            self._http.request("PATCH", f"/browsers/{session_id}/proxy", json=body)
        )

    def upload_url(
        self,
        session_id: str | UUID,
        *,
        file_name: str,
        content_type: str,
        size_bytes: int,
        **extra: Any,
    ) -> BrowserUploadUrl:
        """Get a presigned form that uploads one file for the browser; the form expires after 120 seconds."""
        body = {"fileName": file_name, "contentType": content_type, "sizeBytes": size_bytes, **extra}
        return BrowserUploadUrl.model_validate(
            self._http.request("POST", f"/browsers/{session_id}/files", json=body)
        )

    def downloads(
        self,
        session_id: str | UUID,
        *,
        limit: int | None = None,
        cursor: str | None = None,
        include_urls: bool | None = None,
    ) -> BrowserDownloadListResponse:
        """List files the browser downloaded during the session."""
        return BrowserDownloadListResponse.model_validate(
            self._http.request(
                "GET",
                f"/browsers/{session_id}/downloads",
                params={
                    "limit": limit,
                    "cursor": cursor,
                    "includeUrls": include_urls,
                },
            )
        )


class AsyncBrowsers:
    def __init__(self, http: AsyncHttpClient) -> None:
        self._http = http

    async def create(
        self,
        *,
        profile_id: str | None = None,
        network_policy_id: str | UUID | None = None,
        proxy_country_code: str | None = _UNSET,  # type: ignore[assignment]
        metadata: dict[str, str] | None = None,
        timeout: int | None = None,
        browser_screen_width: int | None = None,
        browser_screen_height: int | None = None,
        allow_resizing: bool | None = None,
        pdf_renderer_enabled: bool | None = None,
        solve_captchas: bool | None = None,
        custom_proxy: CustomProxy | None = None,
        enable_recording: bool | None = None,
        extension_ids: list[str] | None = None,
        secure_tokens: Sequence[SecureTokenBinding | SecureLinkBinding | dict[str, Any]] | None = None,
        idempotency_key: str | None = None,
        **extra: Any,
    ) -> BrowserSessionItemView:
        """Create a new standalone browser session; a repeat with the same ``idempotency_key`` returns the first browser of a restricted credential."""
        body = _build_create_body(
            profile_id=profile_id,
            network_policy_id=network_policy_id,
            proxy_country_code=proxy_country_code,
            metadata=metadata,
            timeout=timeout,
            browser_screen_width=browser_screen_width,
            browser_screen_height=browser_screen_height,
            allow_resizing=allow_resizing,
            pdf_renderer_enabled=pdf_renderer_enabled,
            solve_captchas=solve_captchas,
            custom_proxy=custom_proxy,
            enable_recording=enable_recording,
            extension_ids=extension_ids,
            secure_tokens=secure_tokens,
            **extra,
        )
        return BrowserSessionItemView.model_validate(
            await self._http.request(
                "POST",
                "/browsers",
                json=body,
                headers={"Idempotency-Key": idempotency_key or str(uuid4())},
            )
        )

    async def connect(
        self,
        session_id: str | UUID,
        *,
        ttl_seconds: int = 60,
        allowed_cidrs: list[str] | None = None,
        **extra: Any,
    ) -> BrowserConnection:
        """Mint an access token that a CDP client must use within ``ttl_seconds`` (a single-use ticket for a restricted credential), and return its WebSocket URL and headers."""
        body = _build_connect_body(ttl_seconds, allowed_cidrs, extra)
        return _connection(
            await self._http.request("POST", f"/browsers/{session_id}/access-tokens", json=body)
        )

    async def connect_over_cdp(self, playwright: Any, session_id: str | UUID, **connect: Any) -> Any:
        """Connect Playwright to the browser with a new access token; pass Playwright's ``chromium`` object."""
        connection = await self.connect(session_id, **connect)
        return await playwright.connect_over_cdp(connection.url, headers=connection.headers)

    async def access_tokens(self, session_id: str | UUID) -> BrowserAccessTokenList:
        """List the live access tokens of the browser, with no token value."""
        return BrowserAccessTokenList.model_validate(
            await self._http.request("GET", f"/browsers/{session_id}/access-tokens")
        )

    async def revoke_access_token(self, session_id: str | UUID, token_id: str) -> BrowserAccessTokenRevoked:
        """Revoke one access token of the browser and close its connections; a viewer token answers 409."""
        return BrowserAccessTokenRevoked.model_validate(
            await self._http.request("DELETE", f"/browsers/{session_id}/access-tokens/{token_id}")
        )

    async def revoke_all_access_tokens(self, session_id: str | UUID) -> BrowserAccessTokenRevoked:
        """Revoke each access token of the browser and close its connections."""
        return BrowserAccessTokenRevoked.model_validate(
            await self._http.request("POST", f"/browsers/{session_id}/access-tokens/revoke-all")
        )

    async def access_events(
        self, session_id: str | UUID, *, cursor: str | None = None, limit: int | None = None
    ) -> BrowserAccessEventList:
        """List the token and connection events of the browser, oldest first."""
        return BrowserAccessEventList.model_validate(
            await self._http.request(
                "GET", f"/browsers/{session_id}/access-events", params={"cursor": cursor, "limit": limit}
            )
        )

    async def live_link(
        self,
        session_id: str | UUID,
        *,
        ttl_seconds: int | None = None,
        mode: Literal["view", "interact"] | None = None,
        **extra: Any,
    ) -> BrowserLiveLink:
        """Mint a short-lived link to the live view of the browser."""
        body = _build_live_link_body(ttl_seconds, mode, extra)
        return BrowserLiveLink.model_validate(
            await self._http.request("POST", f"/browsers/{session_id}/live-links", json=body)
        )

    async def add_secure_tokens(
        self,
        session_id: str | UUID,
        secure_tokens: Sequence[SecureTokenBinding | SecureLinkBinding | SecureFileBinding | dict[str, Any]],
        **extra: Any,
    ) -> BrowserSecureTokensResponse:
        """Add secure tokens to a standalone browser while it runs. Returns all secure tokens of the browser."""
        return BrowserSecureTokensResponse.model_validate(
            await self._http.request(
                "POST",
                f"/browsers/{session_id}/secure-tokens",
                json={"secureTokens": _secure_tokens_body(secure_tokens), **extra},
            )
        )

    async def stop(self, session_id: str | UUID) -> BrowserSessionView:
        """Stop a browser session and refund its unused time."""
        return BrowserSessionView.model_validate(
            await self._http.request(
                "PATCH", f"/browsers/{session_id}", json={"action": "stop"}
            )
        )

    async def list(
        self,
        *,
        page_size: int | None = None,
        page_number: int | None = None,
        filter_by: str | None = None,
        agent_session_id: str | UUID | None = None,
        metadata: list[str] | None = None,
    ) -> BrowserSessionListResponse:
        """List browser sessions; ``metadata`` terms are ``key`` or ``key=value``."""
        return BrowserSessionListResponse.model_validate(
            await self._http.request(
                "GET",
                "/browsers",
                params={
                    "pageSize": page_size,
                    "pageNumber": page_number,
                    "filterBy": filter_by,
                    "agentSessionId": (
                        str(agent_session_id) if agent_session_id is not None else None
                    ),
                    "metadata": metadata,
                },
            )
        )

    async def get(self, session_id: str | UUID) -> BrowserSessionView:
        """Get a browser session, including its recording URL when ready."""
        return BrowserSessionView.model_validate(
            await self._http.request("GET", f"/browsers/{session_id}")
        )

    async def get_proxy(self, session_id: str | UUID) -> BrowserProxyView:
        """Get the proxy for a browser session."""
        return BrowserProxyView.model_validate(
            await self._http.request("GET", f"/browsers/{session_id}/proxy")
        )

    async def update_proxy(
        self,
        session_id: str | UUID,
        *,
        mode: BrowserProxyMode | Literal["managed", "direct", "custom"] | None = None,
        country: str | None = None,
        target: str | None = None,
        rotate: bool | None = None,
        custom_proxy: CustomProxy | None = None,
        **extra: Any,
    ) -> BrowserProxyView:
        """Update the proxy for a browser session."""
        body = _build_proxy_body(mode, country, target, rotate, custom_proxy, extra)
        return BrowserProxyView.model_validate(
            await self._http.request("PATCH", f"/browsers/{session_id}/proxy", json=body)
        )

    async def upload_url(
        self,
        session_id: str | UUID,
        *,
        file_name: str,
        content_type: str,
        size_bytes: int,
        **extra: Any,
    ) -> BrowserUploadUrl:
        """Get a presigned form that uploads one file for the browser; the form expires after 120 seconds."""
        body = {"fileName": file_name, "contentType": content_type, "sizeBytes": size_bytes, **extra}
        return BrowserUploadUrl.model_validate(
            await self._http.request("POST", f"/browsers/{session_id}/files", json=body)
        )

    async def downloads(
        self,
        session_id: str | UUID,
        *,
        limit: int | None = None,
        cursor: str | None = None,
        include_urls: bool | None = None,
    ) -> BrowserDownloadListResponse:
        """List files the browser downloaded during the session."""
        return BrowserDownloadListResponse.model_validate(
            await self._http.request(
                "GET",
                f"/browsers/{session_id}/downloads",
                params={
                    "limit": limit,
                    "cursor": cursor,
                    "includeUrls": include_urls,
                },
            )
        )
