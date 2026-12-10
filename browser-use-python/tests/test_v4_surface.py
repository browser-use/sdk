"""Request and response shaping for the v4 run, session and integration additions (mocked HTTP)."""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from typing import Any, Callable

import pytest

from browser_use_sdk.v4 import (
    AsyncBrowserUse,
    AuditEventListResponse,
    AuditExport,
    BrowserAccessEventList,
    BrowserAccessTokenList,
    BrowserAccessTokenRevoked,
    BrowserLiveLink,
    BrowserProxyMode,
    BrowserProxyView,
    BrowserUploadUrl,
    BrowserUse,
    CustomProxy,
    NetworkPolicyDefaultAction,
    NetworkPolicyDomainList,
    NetworkPolicyListResponse,
    NetworkPolicyView,
    ProxyProtocol,
    QueuedMessage,
    RunListResponse,
    RunModel,
    SessionCompactResponse,
    SessionShareInfo,
    WorkspaceListResponse,
)
from browser_use_sdk.v4 import client as client_module
from browser_use_sdk.v4.resources.audit_events import AuditEvents
from browser_use_sdk.v4.resources.browsers import AsyncBrowsers, Browsers
from browser_use_sdk.v4.resources.integrations import Integrations
from browser_use_sdk.v4.resources.profiles import Profiles
from browser_use_sdk.v4.resources.runs import Runs
from browser_use_sdk.v4.resources.sessions import Sessions

from .test_v4 import FakeAsyncHttp, FakeSyncHttp, _queued_message

SESSION_ID = "00000000-0000-0000-0000-000000000002"
LINK_ID = "00000000-0000-0000-0000-000000000021"
PROFILE_ID = "00000000-0000-0000-0000-000000000040"

_RUN = {
    "id": "00000000-0000-0000-0000-000000000001",
    "status": "queued",
    "model": "bu-ultrafast",
    "sessionId": SESSION_ID,
    "workspaceId": "00000000-0000-0000-0000-000000000003",
    "eventsUrl": "https://api.browser-use.com/api/v4/runs/x/events",
}
_SESSION = {
    "sessionId": SESSION_ID,
    "workspaceId": None,
    "latestRunId": "00000000-0000-0000-0000-000000000001",
    "task": "Find pricing",
    "title": None,
    "status": "completed",
    "createdAt": "2026-01-01T00:00:00Z",
    "updatedAt": "2026-01-01T00:00:00Z",
}
_SHARE = {
    "id": "00000000-0000-0000-0000-000000000030",
    "shareToken": "tok",
    "sessionId": SESSION_ID,
    "isActive": False,
    "viewCount": 0,
    "createdAt": "2026-01-01T00:00:00Z",
    "shareUrl": "https://cloud.browser-use.com/share/v4/tok",
}
_ANY = object()

# Shaping the wire depends on: snake_case kwargs to camelCase bodies, the enum unwrapped to its
# value, the unset-vs-None title sentinel, query names, and a null share body. Plain path
# passthroughs are covered by test_vibe.py's endpoint map.
CASES: list[Any] = [
    pytest.param(
        Runs,
        lambda r: r.create(
            "Buy the cheapest one",
            model=RunModel.bu_ultrafast,
            metadata={"flow": "checkout"},
            stripeLinkConnectionId=LINK_ID,
            op_vault_id="vault",
            op_vault_allowed_domains=["amazon.com"],
            keep_alive=None,
        ),
        _RUN,
        (
            "POST",
            "/runs",
            {
                "task": "Buy the cheapest one",
                "model": "bu-ultrafast",
                "metadata": {"flow": "checkout"},
                "opVaultId": "vault",
                "opVaultAllowedDomains": ["amazon.com"],
                "stripeLinkConnectionId": LINK_ID,
                "keepAlive": None,
            },
            None,
        ),
        _ANY,
        id="runs.create camelCases the new fields, passes extras through and unwraps the model enum",
    ),
    pytest.param(
        Sessions,
        lambda s: s.update(SESSION_ID, title=None),
        _SESSION,
        ("PATCH", f"/sessions/{SESSION_ID}", {"title": None}, None),
        _ANY,
        id="sessions.update sends a null title to clear it",
    ),
    pytest.param(
        Sessions,
        lambda s: s.update(SESSION_ID),
        _SESSION,
        ("PATCH", f"/sessions/{SESSION_ID}", {}, None),
        _ANY,
        id="sessions.update without a title sends an empty body",
    ),
    pytest.param(
        Sessions,
        lambda s: s.update_share(SESSION_ID, is_active=False),
        _SHARE,
        ("PUT", f"/sessions/{SESSION_ID}/share", {"isActive": False}, None),
        _ANY,
        id="sessions.update_share camelCases is_active",
    ),
    pytest.param(
        Sessions,
        lambda s: s.get_share(SESSION_ID),
        None,
        ("GET", f"/sessions/{SESSION_ID}/share", None, None),
        None,
        id="sessions.get_share returns None for a never-shared session",
    ),
    pytest.param(
        Sessions,
        lambda s: s.update_cost_cap(SESSION_ID, max_cost_usd="2.50"),
        {"sessionId": SESSION_ID, "maxCostUsd": "2.50"},
        ("PATCH", f"/sessions/{SESSION_ID}/cost-cap", {"maxCostUsd": "2.50"}, None),
        _ANY,
        id="sessions.update_cost_cap camelCases max_cost_usd",
    ),
    pytest.param(
        Profiles,
        lambda p: p.update(PROFILE_ID, name=None),
        {"id": PROFILE_ID, "createdAt": "2026-01-01T00:00:00Z", "updatedAt": "2026-01-01T00:00:00Z"},
        ("PATCH", f"/profiles/{PROFILE_ID}", {"name": None}, None),
        _ANY,
        id="profiles.update sends a null name to clear it and omits unset user_id",
    ),
    pytest.param(
        Profiles,
        lambda p: p.list(page_size=5, page_number=2),
        {"items": [], "totalItems": 0, "pageNumber": 2, "pageSize": 5},
        ("GET", "/profiles", None, {"query": None, "pageSize": 5, "pageNumber": 2}),
        _ANY,
        id="profiles.list passes the API's camelCase query names",
    ),
    pytest.param(
        Integrations,
        lambda i: i.list(limit=5, search="gmail", connected_only=True),
        {"integrations": [], "total": 0, "limit": 5, "offset": 0},
        (
            "GET",
            "/integrations",
            None,
            {"limit": 5, "offset": None, "search": "gmail", "popular_only": None, "connected_only": True},
        ),
        _ANY,
        id="integrations.list passes the API's query names",
    ),
]


@pytest.mark.parametrize(("resource", "call", "response", "expected_call", "expected_result"), CASES)
def test_v4_request_shaping(
    resource: Callable[[Any], Any],
    call: Callable[[Any], Any],
    response: Any,
    expected_call: tuple[Any, ...],
    expected_result: Any,
) -> None:
    http = FakeSyncHttp([response])
    result = call(resource(http))
    assert http.calls == [expected_call]
    if expected_result is not _ANY:
        assert result == expected_result


_BROWSER = {
    "id": SESSION_ID,
    "status": "active",
    "timeoutAt": "2026-01-01T01:00:00Z",
    "startedAt": "2026-01-01T00:00:00Z",
}
_MINTED = {"token": "bucdp_ticket", "cdpBaseUrl": "https://abc.cdp.example.com", "expiresAt": "2026-01-01T00:01:00Z"}


def _run(result: Any) -> Any:
    return asyncio.run(result) if asyncio.iscoroutine(result) else result


_BROWSERS = pytest.mark.parametrize(
    ("resource", "fake"), [(Browsers, FakeSyncHttp), (AsyncBrowsers, FakeAsyncHttp)], ids=["sync", "async"]
)


@_BROWSERS
def test_browsers_create_sends_the_callers_idempotency_key_and_a_new_one_for_each_call_without_it(
    resource: Any, fake: Any
) -> None:
    http = fake([_BROWSER, _BROWSER, _BROWSER])
    browsers = resource(http)

    _run(browsers.create(idempotency_key="order-17"))
    _run(browsers.create())
    _run(browsers.create())

    keys = [headers["Idempotency-Key"] for headers in http.headers if headers]
    assert keys[0] == "order-17"
    assert len(keys[1]) == 36 and keys[1] != keys[2]
    assert http.calls[0][2] == {}, "the key must not go into the body"


@_BROWSERS
def test_browsers_connect_mints_a_token_and_returns_the_websocket_url_and_the_bearer_header(
    resource: Any, fake: Any
) -> None:
    http = fake([_MINTED])

    connection = _run(resource(http).connect(SESSION_ID, ttl_seconds=120))

    assert http.calls == [("POST", f"/browsers/{SESSION_ID}/access-tokens", {"ttlSeconds": 120}, None)]
    # A ticket mint refuses an Idempotency-Key with 422.
    assert http.headers == [None]
    assert connection.url == "wss://abc.cdp.example.com"
    assert connection.headers == {"Authorization": "Bearer bucdp_ticket"}
    assert connection.token == "bucdp_ticket"
    assert "bucdp_ticket" not in repr(connection)
    assert connection.expires_at.isoformat() == "2026-01-01T00:01:00+00:00"


class _FakeChromium:
    def __init__(self) -> None:
        self.calls: list[tuple[str, dict[str, str]]] = []

    def connect_over_cdp(self, url: str, *, headers: dict[str, str]) -> str:
        self.calls.append((url, headers))
        return "browser"


class _FakeAsyncChromium(_FakeChromium):
    async def connect_over_cdp(self, url: str, *, headers: dict[str, str]) -> str:  # type: ignore[override]
        return super().connect_over_cdp(url, headers=headers)


def test_browsers_connect_over_cdp_gives_playwright_the_url_and_the_headers_of_a_new_token() -> None:
    expected = [("wss://abc.cdp.example.com", {"Authorization": "Bearer bucdp_ticket"})]
    chromium, async_chromium = _FakeChromium(), _FakeAsyncChromium()

    http = FakeSyncHttp([_MINTED])
    assert Browsers(http).connect_over_cdp(chromium, SESSION_ID) == "browser"  # type: ignore[arg-type]
    assert asyncio.run(AsyncBrowsers(FakeAsyncHttp([_MINTED])).connect_over_cdp(async_chromium, SESSION_ID)) == "browser"  # type: ignore[arg-type]

    assert chromium.calls == expected and async_chromium.calls == expected
    assert http.calls[0][2] == {"ttlSeconds": 60}, "the default life keeps a key with no restriction from a token with no end"


_POLICY = {
    "id": SESSION_ID,
    "name": "Block ads",
    "defaultAction": "allow",
    "allow": {"domains": []},
    "block": {"domains": ["ads.example.com"]},
    "version": 1,
    "createdAt": "2026-01-01T00:00:00Z",
    "updatedAt": "2026-01-01T00:00:00Z",
}
_PROXY = {"mode": "custom", "country": None, "exitIp": "192.0.2.1"}
_POLICY_PATH = f"/network-policies/{SESSION_ID}"
_PROXY_PATH = f"/browsers/{SESSION_ID}/proxy"
# An event of a key of today has no credential, and the answer names each absent field as null.
_AUDIT_EVENT = {
    "id": LINK_ID, "projectId": PROFILE_ID, "credentialId": None, "credentialKind": None, "secretId": None,
    "actorUserId": None, "createdAt": "2026-01-01T00:00:00Z", "type": "browser.token.created", "sourceIp": None,
    "userAgent": None, "requestId": None, "operation": None, "resourceId": SESSION_ID, "status": None, "detail": None,
}
_ACCESS_TOKEN = {
    "id": "tok_1", "label": None, "kind": "ticket", "scopes": ["browser:write"], "allowedCidrs": None,
    "createdAt": "2026-01-01T00:00:00Z", "expiresAt": None, "closeConnectionsOnExpiry": False, "lastUsedAt": None,
}
_ACCESS_EVENT = {
    "id": LINK_ID, "type": "browser.token.created", "createdAt": "2026-01-01T00:00:00Z", "browserId": SESSION_ID,
    "tokenId": "tok_1", "tokenKind": "ticket", "tokenScopes": ["browser:write"], "actor": {"type": "credential"},
    "request": None, "connection": None,
}


@pytest.mark.parametrize(
    ("call", "response", "expected_call", "model"),
    [
        pytest.param(
            lambda c: c.network_policies.create(
                "Block ads", default_action=NetworkPolicyDefaultAction.allow, future=True
            ),
            _POLICY,
            ("POST", "/network-policies", {"name": "Block ads", "defaultAction": "allow", "future": True}, None),
            NetworkPolicyView,
            id="network-policies-create",
        ),
        pytest.param(
            lambda c: c.network_policies.list(page_size=5, page_number=2),
            {"items": [], "totalItems": 0, "pageNumber": 2, "pageSize": 5},
            ("GET", "/network-policies", None, {"pageSize": 5, "pageNumber": 2}),
            NetworkPolicyListResponse,
            id="network-policies-list",
        ),
        pytest.param(
            lambda c: c.network_policies.get(SESSION_ID),
            _POLICY,
            ("GET", _POLICY_PATH, None, None),
            NetworkPolicyView,
            id="network-policies-get",
        ),
        pytest.param(
            lambda c: c.network_policies.update(SESSION_ID, block=NetworkPolicyDomainList(domains=[]), future=True),
            {**_POLICY, "block": {"domains": []}},
            ("PATCH", _POLICY_PATH, {"block": {"domains": []}, "future": True}, None),
            NetworkPolicyView,
            id="network-policies-update",
        ),
        pytest.param(
            lambda c: c.network_policies.delete(SESSION_ID),
            None,
            ("DELETE", _POLICY_PATH, None, None),
            None,
            id="network-policies-delete",
        ),
        pytest.param(
            lambda c: c.browsers.get_proxy(SESSION_ID),
            _PROXY,
            ("GET", _PROXY_PATH, None, None),
            BrowserProxyView,
            id="browsers-get-proxy",
        ),
        pytest.param(
            lambda c: c.browsers.update_proxy(
                SESSION_ID,
                mode=BrowserProxyMode.custom,
                custom_proxy=CustomProxy.model_validate(
                    {"host": "proxy.example.com", "port": 443, "protocol": ProxyProtocol.https, "caBundle": "pem"}
                ),
                future=True,
            ),
            _PROXY,
            (
                "PATCH",
                _PROXY_PATH,
                {
                    "mode": "custom",
                    "customProxy": {
                        "host": "proxy.example.com", "port": 443, "ignoreCertErrors": False,
                        "protocol": "https", "caBundle": "pem",
                    },
                    "future": True,
                },
                None,
            ),
            BrowserProxyView,
            id="browsers-update-proxy",
        ),
        pytest.param(
            lambda c: c.sessions.compact(SESSION_ID),
            {"sessionId": SESSION_ID, "requested": True},
            ("POST", f"/sessions/{SESSION_ID}/compact", None, None),
            SessionCompactResponse,
            id="sessions-compact",
        ),
        pytest.param(
            lambda c: c.sessions.send_message(SESSION_ID, confirm_input_id=7),
            {**_queued_message(), "needsConfirmation": True, "reason": "review required"},
            ("POST", f"/sessions/{SESSION_ID}/queue", {"confirmInputId": 7}, None),
            QueuedMessage,
            id="sessions-confirm-input",
        ),
        pytest.param(
            lambda c: c.runs.list(metadata=["flow", "source=api"]),
            {"runs": [], "nextCursor": None},
            ("GET", "/runs", None, {"sessionId": None, "cursor": None, "limit": None, "metadata": ["flow", "source=api"]}),
            RunListResponse,
            id="runs-list-metadata",
        ),
        pytest.param(
            lambda c: c.sessions.create_share(SESSION_ID, ttl_seconds=3600),
            _SHARE,
            ("POST", f"/sessions/{SESSION_ID}/share", {"ttlSeconds": 3600}, None),
            SessionShareInfo,
            id="sessions-create-share-life",
        ),
        pytest.param(
            lambda c: c.sessions.create_share(SESSION_ID),
            _SHARE,
            ("POST", f"/sessions/{SESSION_ID}/share", None, None),
            SessionShareInfo,
            id="sessions-create-share-no-body",
        ),
        pytest.param(
            lambda c: c.workspaces.list(page_size=5, page_number=2),
            {"items": [], "totalItems": 0, "pageNumber": 2, "pageSize": 5},
            ("GET", "/workspaces", None, {"pageSize": 5, "pageNumber": 2}),
            WorkspaceListResponse,
            id="workspaces-list",
        ),
        pytest.param(
            lambda c: c.browsers.live_link(SESSION_ID, ttl_seconds=120, mode="view"),
            {"liveUrl": "https://live.example.com/?token=t"},
            ("POST", f"/browsers/{SESSION_ID}/live-links", {"ttlSeconds": 120, "mode": "view"}, None),
            BrowserLiveLink,
            id="browsers-live-link",
        ),
        pytest.param(
            lambda c: c.browsers.upload_url(
                SESSION_ID, file_name="report.pdf", content_type="application/pdf", size_bytes=1024, future=True
            ),
            {"url": "https://s3.example.com", "method": "POST", "fields": {"key": "k"}, "fileName": "ab_report.pdf", "expiresIn": 120},
            (
                "POST",
                f"/browsers/{SESSION_ID}/files",
                {"fileName": "report.pdf", "contentType": "application/pdf", "sizeBytes": 1024, "future": True},
                None,
            ),
            BrowserUploadUrl,
            id="browsers-upload-url",
        ),
        pytest.param(
            lambda c: c.browsers.access_tokens(SESSION_ID),
            {"items": [_ACCESS_TOKEN]},
            ("GET", f"/browsers/{SESSION_ID}/access-tokens", None, None),
            BrowserAccessTokenList,
            id="browsers-access-tokens",
        ),
        pytest.param(
            lambda c: c.browsers.revoke_access_token(SESSION_ID, "tok_1"),
            {"effectiveBy": "2026-01-01T00:00:05Z"},
            ("DELETE", f"/browsers/{SESSION_ID}/access-tokens/tok_1", None, None),
            BrowserAccessTokenRevoked,
            id="browsers-revoke-access-token",
        ),
        pytest.param(
            lambda c: c.browsers.revoke_all_access_tokens(SESSION_ID),
            {"effectiveBy": None},
            ("POST", f"/browsers/{SESSION_ID}/access-tokens/revoke-all", None, None),
            BrowserAccessTokenRevoked,
            id="browsers-revoke-all-access-tokens",
        ),
        pytest.param(
            lambda c: c.browsers.access_events(SESSION_ID, cursor="c1", limit=2),
            {"items": [_ACCESS_EVENT], "nextCursor": None, "hasMore": False},
            ("GET", f"/browsers/{SESSION_ID}/access-events", None, {"cursor": "c1", "limit": 2}),
            BrowserAccessEventList,
            id="browsers-access-events",
        ),
        pytest.param(
            lambda c: c.audit_events.list(
                limit=2, cursor="7." + SESSION_ID, credential_id=SESSION_ID, type=["api.request"],
                from_=datetime(2026, 1, 1, tzinfo=timezone.utc), to=datetime(2026, 1, 2, tzinfo=timezone.utc),
            ),
            {"items": [_AUDIT_EVENT], "nextCursor": "7." + SESSION_ID, "hasMore": True},
            (
                "GET",
                "/audit-events",
                None,
                {
                    "limit": 2, "cursor": "7." + SESSION_ID, "credentialId": SESSION_ID, "type": ["api.request"],
                    "from": "2026-01-01T00:00:00+00:00", "to": "2026-01-02T00:00:00+00:00",
                },
            ),
            AuditEventListResponse,
            id="audit-events-list",
        ),
        pytest.param(
            lambda c: c.audit_events.export(datetime(2026, 1, 1, 12, tzinfo=timezone.utc)),
            {"day": "2026-01-01", "url": "https://s3.example.com/f", "expiresInSeconds": 300, "rowCount": 1, "sha256": "ab"},
            ("GET", "/audit-events/exports", None, {"day": "2026-01-01"}),
            AuditExport,
            id="audit-events-export",
        ),
    ],
)
@pytest.mark.parametrize("asynchronous", [False, True], ids=["sync", "async"])
def test_v4_client_requests(
    call: Callable[[Any], Any],
    response: Any,
    expected_call: tuple[Any, ...],
    model: Any,
    asynchronous: bool,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    if asynchronous:
        http = FakeAsyncHttp([response])
        monkeypatch.setattr(client_module, "AsyncHttpClient", lambda **kwargs: http)
        result = asyncio.run(call(AsyncBrowserUse(api_key="test")))
    else:
        http = FakeSyncHttp([response])
        monkeypatch.setattr(client_module, "SyncHttpClient", lambda **kwargs: http)
        result = call(BrowserUse(api_key="test"))

    assert http.calls == [expected_call]
    assert result == (model.model_validate(response) if model else None)


@pytest.mark.parametrize("field", ["from_", "to"])
def test_audit_events_list_refuses_a_datetime_with_no_time_zone_before_the_request(field: str) -> None:
    http = FakeSyncHttp([])
    with pytest.raises(ValueError, match="time zone"):
        AuditEvents(http).list(**{field: datetime(2026, 1, 1)})  # type: ignore[arg-type]
    assert http.calls == [], f"got {http.calls}, expected no request"
