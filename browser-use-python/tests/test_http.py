import asyncio
import copy
import json
import pickle
import traceback
from collections.abc import Callable
from datetime import date, datetime, time as dt_time, timezone
from unittest.mock import patch
from uuid import UUID

import h11
import httpx
import pytest

from browser_use_sdk import (
    APIKeySpendLimitError,
    BrowserSessionStatus,
    BrowserUseError,
    CredentialNotSupportedError,
    ProxyCountryCode,
    SessionSettings,
    SkillCategory,
)
from browser_use_sdk._core.http import AsyncHttpClient, SyncHttpClient, _check_api_key, _clean_params
from browser_use_sdk.v2.resources.browsers import Browsers
from browser_use_sdk.v2.resources.skills import AsyncSkills
from browser_use_sdk.v4.resources.runs import Runs
from browser_use_sdk.v4.resources.sessions import Sessions

_RUN_SUMMARY = {
    "id": "00000000-0000-0000-0000-000000000001",
    "task": "t",
    "title": None,
    "model": "minimax-m3",
    "contextLimit": 200000,
    "status": "cancelled",
    "result": None,
    "error": None,
    "sessionId": "00000000-0000-0000-0000-000000000002",
    "workspaceId": None,
    "totalInputTokens": 1,
    "totalOutputTokens": 1,
    "totalCostUsd": "0.01",
    "createdAt": "2026-01-01T00:00:00Z",
    "updatedAt": "2026-01-01T00:00:00Z",
}


def test_clean_params_repeats_sequence_values() -> None:
    cleaned = _clean_params(
        {
            "metadata": ["team", "env=prod"],
            "pageSize": 10,
            "includeUrls": False,
            "cursor": None,
        }
    )
    assert cleaned == {
        "metadata": ["team", "env=prod"],
        "pageSize": "10",
        "includeUrls": "false",
    }
    assert httpx.QueryParams(cleaned).multi_items() == [
        ("metadata", "team"),
        ("metadata", "env=prod"),
        ("pageSize", "10"),
        ("includeUrls", "false"),
    ]


def test_clean_params_serializes_enums_and_temporal_values() -> None:
    ts = datetime(2026, 3, 15, 12, 30, tzinfo=timezone.utc)
    cleaned = _clean_params(
        {
            "filterBy": BrowserSessionStatus.active,
            "category": SkillCategory.e_commerce,
            "fromDate": date(2026, 3, 1),
            "after": ts,
            "tags": (BrowserSessionStatus.stopped, True, None),
        }
    )
    assert cleaned == {
        "filterBy": "active",
        "category": "e_commerce",
        "fromDate": "2026-03-01",
        "after": "2026-03-15T12:30:00+00:00",
        "tags": ["stopped", "true"],
    }

    captured_url: httpx.URL | None = None

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal captured_url
        captured_url = request.url
        return httpx.Response(
            200, json={"items": [], "totalItems": 0, "pageNumber": 1, "pageSize": 10}
        )

    client = _mock_client(handler)
    try:
        Browsers(client).list(filter_by=BrowserSessionStatus.active)  # type: ignore[arg-type]
    finally:
        client.close()

    assert captured_url is not None
    assert captured_url.params["filterBy"] == "active"


def test_request_serializes_models_tuples_and_dates() -> None:
    profile_id = UUID("00000000-0000-0000-0000-000000000042")
    skill_id = "00000000-0000-0000-0000-000000000099"
    payloads: list[dict[str, object]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        payloads.append(json.loads(request.content))
        return httpx.Response(200, json={"success": True})

    sync_client = _mock_client(handler)
    try:
        sync_client.request(
            "POST",
            "/tasks",
            json={
                "task": "check",
                "sessionSettings": SessionSettings(profileId=profile_id),
                "ids": (profile_id, ProxyCountryCode.de),
                ProxyCountryCode.us: dt_time(9, 15),
            },
        )
    finally:
        sync_client.close()

    async def run_async() -> None:
        async_client = AsyncHttpClient("https://api.example.com", "test")
        await async_client.close()
        async_client._client = httpx.AsyncClient(
            base_url="https://api.example.com",
            transport=httpx.MockTransport(handler),
        )
        try:
            await AsyncSkills(async_client).execute_skill(
                skill_id=skill_id,
                parameters={
                    "start_date": date(2026, 4, 1),
                    "window": (dt_time(8, 0), dt_time(17, 0)),
                },
            )
        finally:
            await async_client.close()

    asyncio.run(run_async())

    assert payloads == [
        {
            "task": "check",
            "sessionSettings": {
                "profileId": str(profile_id),
                "proxyCountryCode": "us",
                "enableRecording": False,
            },
            "ids": [str(profile_id), "de"],
            "us": "09:15:00",
        },
        {
            "parameters": {
                "start_date": "2026-04-01",
                "window": ["08:00:00", "17:00:00"],
            }
        },
    ]


def test_request_forwards_headers_alongside_authentication() -> None:
    requested_headers = httpx.Headers()

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal requested_headers
        requested_headers = request.headers
        return httpx.Response(200, json={})

    client = SyncHttpClient("https://api.example.com", "test")
    client._client.close()
    client._client = httpx.Client(
        base_url="https://api.example.com",
        headers={"X-Browser-Use-API-Key": "test"},
        transport=httpx.MockTransport(handler),
    )
    try:
        client.request(
            "POST",
            "/sessions/id/queue",
            json={"text": "hello"},
            headers={"X-V4-Queue-Deduplicate": "exact-text-v1"},
        )
    finally:
        client.close()

    assert requested_headers["X-V4-Queue-Deduplicate"] == "exact-text-v1"
    assert requested_headers["X-Browser-Use-API-Key"] == "test"


@pytest.mark.parametrize("client", [SyncHttpClient, AsyncHttpClient])
@pytest.mark.parametrize("key", ["SECRET\n", "SECRET\r\n", "SECRET ", " SECRET", "SEC\nRET", "SECRET\0", "SECRET\u2019"])
def test_an_invalid_api_key_is_refused_and_not_printed(
    client: type[SyncHttpClient] | type[AsyncHttpClient], key: str
) -> None:
    with pytest.raises(ValueError, match="API key has a character that is not allowed") as raised:
        client("https://api.example.com", key)
    printed = repr(raised.value) + "".join(traceback.format_exception(raised.type, raised.value, raised.tb))
    assert "SEC" not in printed


def test_the_api_key_check_refuses_only_what_the_http_library_refuses() -> None:
    for code in range(128):
        for key in (f"{chr(code)}ab", f"a{chr(code)}b", f"ab{chr(code)}"):
            errors = []
            for send in (
                lambda: h11.Request(method="GET", target="/", headers=[("Host", "a"), ("X-Key", key)]),
                lambda: _check_api_key(key),
            ):
                try:
                    send()
                    errors.append(False)
                except (h11.LocalProtocolError, ValueError):
                    errors.append(True)
            assert errors[0] == errors[1], repr(key)


def _mock_client(handler: Callable[[httpx.Request], httpx.Response]) -> SyncHttpClient:
    client = SyncHttpClient("https://api.example.com", "test")
    client._client.close()
    client._client = httpx.Client(
        base_url="https://api.example.com", transport=httpx.MockTransport(handler)
    )
    return client


def test_purge_accepts_202_with_empty_body() -> None:
    client = _mock_client(lambda _: httpx.Response(202, headers={"Retry-After": "60"}))

    assert Sessions(client).purge("session-id") is None


@pytest.mark.parametrize("status", [503, 403, 409], ids=["Go surface", "Python surface", "v4 surface"])
def test_refused_restricted_credential_raises_typed_error(status: int) -> None:
    reply = {"detail": "This API surface does not support a restricted credential.", "code": "credential_not_supported"}
    requests: list[httpx.Request] = []
    client = _mock_client(lambda request: requests.append(request) or httpx.Response(status, json=reply))

    with pytest.raises(CredentialNotSupportedError) as raised:
        client.request("GET", "/tasks")

    assert len(requests) == 1, "the refusal is permanent, so the client must not retry it"
    assert raised.value.status_code == status
    assert raised.value.code == "credential_not_supported"
    assert raised.value.recovery["cause"] == "credential_not_supported"
    assert raised.value.recovery["fix"] == (
        "Use a v4 operation that accepts your credential. "
        "If the operation and project policy allow an ordinary API key, use one for the same project and region."
    )
    assert "Call API v4, or use an unrestricted API key" in raised.value.message
    assert reply["detail"] in raised.value.message
    assert pickle.loads(pickle.dumps(raised.value)).message == raised.value.message


def test_spend_limit_402_raises_typed_error() -> None:
    detail = {
        "code": "api_key_monthly_spend_limit_reached",
        "message": "Monthly spend limit of $5.00 reached",
        "cap": 5.0,
        "spent": 5.01,
    }
    client = _mock_client(lambda _: httpx.Response(402, json={"detail": detail}))

    with pytest.raises(APIKeySpendLimitError) as raised:
        client.request("POST", "/runs", json={"task": "x"})

    error = raised.value
    assert (error.status_code, error.message) == (402, detail["message"])
    assert (error.code, error.cap, error.spent) == (detail["code"], 5.0, 5.01)


@pytest.mark.parametrize("detail", [
    {"code": "api_key_monthly_spend_limit_reached", "message": "limit", "cap": 5.0, "spent": 5.01},
    {"message": "payment required"},
])
@pytest.mark.parametrize("clone", [lambda e: pickle.loads(pickle.dumps(e)), copy.copy, copy.deepcopy])
def test_errors_survive_pickle_and_copy(detail: dict, clone: Callable[[BrowserUseError], BrowserUseError]) -> None:
    client = _mock_client(lambda _: httpx.Response(402, json={"detail": detail}, headers={"Retry-After": "3"}))
    with pytest.raises(BrowserUseError) as raised:
        client.request("POST", "/runs", json={"task": "x"})

    restored = clone(raised.value)

    assert type(restored) is type(raised.value)
    assert (restored.__dict__, restored.args) == (raised.value.__dict__, raised.value.args)


def test_cancel_retries_busy_503_after_retry_after() -> None:
    replies = [
        httpx.Response(503, json={"detail": "busy"}, headers={"Retry-After": "2"}),
        httpx.Response(200, json=_RUN_SUMMARY),
    ]
    client = _mock_client(lambda _: replies.pop(0))

    with patch("browser_use_sdk._core.http.time.sleep") as sleep:
        run = Runs(client).cancel(_RUN_SUMMARY["id"])

    sleep.assert_called_once_with(2.0)
    assert run.status.value == "cancelled"
