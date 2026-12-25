"""Unit tests for the optional x402 payment ceiling."""

from __future__ import annotations

import asyncio
import functools
import importlib
from types import SimpleNamespace
from typing import Any

import httpx
import pytest

from browser_use_sdk._core import x402 as x402_helpers


class FakeRequirement:
    def __init__(self, amount: int) -> None:
        self.amount = amount

    def get_amount(self) -> int:
        return self.amount


class FakeClient:
    def __init__(self) -> None:
        self.policy: Any = None

    def register_policy(self, policy: Any) -> FakeClient:
        self.policy = policy
        return self


def test_x402_payment_cap_filters_requirements(monkeypatch: pytest.MonkeyPatch) -> None:
    def max_amount(limit: int) -> Any:
        return lambda _version, requirements: [
            item for item in requirements if item.get_amount() <= limit
        ]

    real_import = x402_helpers.importlib.import_module

    def fake_import(name: str) -> Any:
        if name == "x402":
            return SimpleNamespace(max_amount=max_amount)
        return real_import(name)

    monkeypatch.setattr(x402_helpers.importlib, "import_module", fake_import)
    client = FakeClient()

    returned = x402_helpers.apply_x402_max_payment_usd(client, "0.75")

    assert returned is client
    filtered = client.policy(2, [FakeRequirement(750_000), FakeRequirement(750_001)])
    assert [item.amount for item in filtered] == [750_000]


@pytest.mark.parametrize("cap", [0, -1, "nan", "inf", "bad"])
def test_x402_payment_cap_rejects_invalid_values(cap: float | str) -> None:
    with pytest.raises(ValueError, match="positive finite number"):
        x402_helpers._max_payment_atomic_units(cap)


def test_x402_payment_cap_requires_atomic_unit() -> None:
    with pytest.raises(ValueError, match="at least one USDC atomic unit"):
        x402_helpers._max_payment_atomic_units("0.0000001")


def test_x402_payment_cap_never_rounds_up() -> None:
    assert x402_helpers._max_payment_atomic_units("0." + "9" * 31) == 999_999


def run_async(test: Any) -> Any:
    return functools.wraps(test)(lambda *args, **kwargs: asyncio.run(test(*args, **kwargs)))


RUN = "https://x402.example/api/v3/sessions/run-1"
HEADER = x402_helpers.WALLET_TOKEN_HEADER


class Server:
    """Answers with the given status and token per call and records what each call sent."""

    def __init__(self, *answers: tuple[int, str | None]) -> None:
        self.answers = list(answers)
        self.sent: list[tuple[str, str | None]] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.sent.append((request.url.path, request.headers.get(HEADER)))
        status, token = self.answers.pop(0)
        return httpx.Response(status, headers={HEADER: token} if token else {})

    def client(self, private_key: str | None = None) -> httpx.AsyncClient:
        auth = x402_helpers.WalletTokenAuth(private_key, "https://x402.example/api/v3", 5)
        return httpx.AsyncClient(transport=httpx.MockTransport(self), auth=auth)


def sign_in(monkeypatch: pytest.MonkeyPatch, *tokens: str | None) -> list[str]:
    calls, left = [], list(tokens)

    async def fetch(private_key: str, base_url: str, timeout: float) -> str | None:
        calls.append(base_url)
        return left.pop(0)

    monkeypatch.setattr(x402_helpers, "fetch_wallet_token", fetch)
    return calls


@run_async
async def test_the_token_of_a_paid_response_goes_with_calls_on_a_run_only() -> None:
    server = Server((201, "t1"), (200, None), (200, None), (201, "t2"), (200, None))
    async with server.client() as http:
        await http.post("https://x402.example/api/v3/sessions")
        await http.get(RUN)
        await http.get("https://x402.example/api/v3/sessions?page=1")
        await http.post("https://x402.example/api/v3/sessions")
        await http.post(f"{RUN}/stop")
    assert [token for _, token in server.sent] == [None, "t1", None, None, "t2"]


@run_async
async def test_a_new_process_signs_in_once_before_it_polls(monkeypatch: pytest.MonkeyPatch) -> None:
    calls = sign_in(monkeypatch, "t1")
    server = Server((200, None), (200, None))
    async with server.client("key") as http:
        await http.get(RUN)
        await http.get(RUN)
    assert ([token for _, token in server.sent], len(calls)) == (["t1", "t1"], 1)


@run_async
async def test_a_server_without_tokens_works_as_before(monkeypatch: pytest.MonkeyPatch) -> None:
    calls = sign_in(monkeypatch, None)
    server = Server((200, None), (200, None))
    async with server.client("key") as http:
        assert (await http.get(RUN)).status_code == 200
        assert (await http.get(RUN)).status_code == 200
    assert ([token for _, token in server.sent], len(calls)) == ([None, None], 1)


@pytest.mark.parametrize("last", [200, 401])
@run_async
async def test_a_refused_token_is_renewed_and_the_call_repeated_once(
    monkeypatch: pytest.MonkeyPatch, last: int
) -> None:
    sign_in(monkeypatch, "t1", "t2")
    server = Server((401, None), (last, None))
    async with server.client("key") as http:
        assert (await http.delete(RUN)).status_code == last
    assert [token for _, token in server.sent] == ["t1", "t2"]


@run_async
async def test_an_old_token_is_renewed_before_the_call(monkeypatch: pytest.MonkeyPatch) -> None:
    sign_in(monkeypatch, "t2")
    server = Server((201, "t1"), (200, None))
    async with server.client("key") as http:
        await http.post("https://x402.example/api/v3/sessions")
        now = x402_helpers.time.monotonic()
        monkeypatch.setattr(x402_helpers.time, "monotonic", lambda: now + 23 * 3600)
        await http.get(RUN)
    assert [token for _, token in server.sent] == [None, "t2"]


@run_async
async def test_without_a_private_key_a_401_reaches_the_caller() -> None:
    server = Server((401, None))
    async with server.client() as http:
        assert (await http.get(RUN)).status_code == 401
    assert len(server.sent) == 1


@run_async
async def test_without_a_private_key_a_refused_token_is_dropped() -> None:
    server = Server((201, "t1"), (401, None), (200, "t2"), (200, None))
    async with server.client() as http:
        await http.post("https://x402.example/api/v3/sessions")
        assert (await http.get(RUN)).status_code == 200
        await http.get(RUN)
    assert [token for _, token in server.sent] == [None, "t1", None, "t2"]


class V2Server(Server):
    """Asks for a payment without a token and refuses a dead one, as the V2 routes do."""

    def __init__(self, dead: str = "") -> None:
        super().__init__()
        self.dead = dead

    def __call__(self, request: httpx.Request) -> httpx.Response:
        token = request.headers.get(HEADER)
        self.sent.append((request.url.path, token))
        return httpx.Response(402 if token is None else 401 if token == self.dead else 200)


@pytest.mark.parametrize("start", ["no token", "due token", "dead token"])
@run_async
async def test_calls_at_the_same_time_share_one_sign_in_and_none_pays(
    monkeypatch: pytest.MonkeyPatch, start: str
) -> None:
    calls = []

    async def fetch(*args: Any) -> str:
        calls.append(args)
        await asyncio.sleep(0.01)
        return "new"

    monkeypatch.setattr(x402_helpers, "fetch_wallet_token", fetch)
    server = V2Server(dead="old" if start == "dead token" else "")
    async with server.client("key") as http:
        if start != "no token":
            http.auth._keep("old")
        if start == "due token":
            http.auth._refresh_at = 0.0
        answers = await asyncio.gather(*(http.get(RUN) for _ in range(5)))
    assert ([answer.status_code for answer in answers], len(calls)) == ([200] * 5, 1)


@run_async
async def test_a_failed_early_renewal_keeps_the_old_token(monkeypatch: pytest.MonkeyPatch) -> None:
    calls = sign_in(monkeypatch, None, "new")
    server = V2Server()
    async with server.client("key") as http:
        http.auth._keep("old")
        http.auth._refresh_at = 0.0
        await http.get(RUN)
        await http.get(RUN)
        http.auth._refresh_at = 0.0
        await http.get(RUN)
    assert ([token for _, token in server.sent], len(calls)) == (["old", "old", "new"], 2)


def test_the_signed_messages_are_the_ones_of_the_server() -> None:
    build = x402_helpers._build_wallet_auth_message
    head, tail = "Browser Use x402 wallet authentication\nAction: ", "\nWallet: 0xA\nIssued At: T\nNonce: N"
    assert build("0xA", "T", "N") == f"{head}read credit balance{tail}"
    assert build("0xA", "T", "N", x402_helpers._TOKEN_ACTION) == f"{head}manage sessions for 24 hours{tail}"


@pytest.mark.parametrize("module", ["v2", "v3"])
@pytest.mark.parametrize("api_key", [None, "bu_test"])
def test_a_client_uses_the_token_only_without_an_api_key(
    monkeypatch: pytest.MonkeyPatch, module: str, api_key: str | None
) -> None:
    pytest.importorskip("x402")
    monkeypatch.delenv("BROWSER_USE_API_KEY", raising=False)
    client = importlib.import_module(f"browser_use_sdk.{module}").AsyncBrowserUse(
        api_key, x402_private_key="0x" + "11" * 32
    )
    auth = client._http._client.auth
    assert isinstance(auth, x402_helpers.WalletTokenAuth) == (api_key is None)
