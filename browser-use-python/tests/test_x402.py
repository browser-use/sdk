"""Unit tests for the optional x402 payment ceiling."""

from __future__ import annotations

import asyncio
import base64
import importlib
import json
import re
import threading
import time
from collections import Counter
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from types import SimpleNamespace
from typing import Any

import pytest

from browser_use_sdk._core import x402 as x402_helpers
from browser_use_sdk._core.errors import BrowserUseError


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


HEADER = x402_helpers.WALLET_TOKEN_HEADER
KEY = "0x" + "11" * 32
PRICE = {
    "x402Version": 2,
    "resource": {"url": "http://x402.test", "description": "", "mimeType": "application/json"},
    "accepts": [
        {
            "scheme": "exact",
            "network": "eip155:8453",
            "asset": "0x833589fCD6eDb6E08f4c7C32D4f71b54bdA02913",
            "amount": "1000000",
            "payTo": "0x" + "11" * 20,
            "maxTimeoutSeconds": 300,
            "extra": {"name": "USD Coin", "version": "2"},
        }
    ],
}
FREE = re.compile(
    r"GET /api/v[23]/(sessions/[^/]+(/messages)?|tasks/[^/]+(/status|/logs)?)"
    r"|POST /api/v[23]/sessions/[^/]+/stop|PATCH /api/v[23]/(sessions|tasks)/[^/]+|DELETE /api/v[23]/sessions/[^/]+"
)


class Cloud:
    """A local API with the payment and token rules of the x402 host. A signed payment moves no money here."""

    def __init__(self) -> None:
        self.sign_in = "ok"  # or "down", "hang", "refused", "no route", "no secret", "unknown wallet"
        self.delay = 0.0
        self.busy = 0  # How many sign-ins get a 429 first.
        self.retry_after = 1
        self.required = False
        self.valid: set[str] = set()
        self.calls: list[tuple[str, str, str | None]] = []
        self.payments: list[str] = []
        self.sign_ins = 0
        self.logins: set[str | None] = set()
        self.lock = threading.Lock()
        self.stopped = threading.Event()
        cloud = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def answer(self) -> None:
                body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
                status, headers = cloud.answer(self.command, self.path, self.headers, body)
                content = b"" if status == 204 else b'{"detail": "test"}'
                self.send_response(status)
                for name, value in {**headers, "Content-Length": str(len(content))}.items():
                    self.send_header(name, value)
                self.end_headers()
                self.wfile.write(content)

            do_GET = do_POST = do_PATCH = do_DELETE = answer

            def log_message(self, *args: Any) -> None:
                pass

            def handle(self) -> None:
                try:
                    super().handle()
                except ConnectionError:
                    pass  # The client gave up on a hanging answer.

        class LocalServer(ThreadingHTTPServer):
            daemon_threads = True
            request_queue_size = 128

        self.server = LocalServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_port}"
        threading.Thread(target=self.server.serve_forever, args=(0.01,), daemon=True).start()

    def new_token(self) -> dict[str, str]:
        with self.lock:
            token = f"bux402_{len(self.valid)}_{time.monotonic_ns()}"
            self.valid.add(token)
        return {HEADER: token}

    def answer(self, method: str, path: str, headers: Any, body: bytes) -> tuple[int, dict[str, str]]:
        price = {"PAYMENT-REQUIRED": base64.b64encode(json.dumps(PRICE).encode()).decode()}
        if path == "/api/v3/x402/token":
            signed = bool(json.loads(body)["signature"])
            with self.lock:
                self.sign_ins += signed
                self.busy -= 1
                if self.busy >= 0:
                    return 429, {"Retry-After": str(self.retry_after)}
            if self.sign_in == "hang":
                self.stopped.wait(20)
            time.sleep(self.delay)
            if self.sign_in == "no route":
                return 402, price
            if self.sign_in == "no secret" or (self.sign_in == "unknown wallet" and signed):
                return 404, {}
            if self.sign_in == "down":
                return 503, {}
            return (204, self.new_token()) if signed and self.sign_in != "refused" else (401, {})
        token = headers.get(HEADER)
        paid = "PAYMENT-SIGNATURE" in headers
        gives_tokens = self.sign_in not in ("no route", "no secret")
        with self.lock:
            self.calls.append((method, path, token))
            self.logins.add(headers.get("Authorization"))
            if paid:
                self.payments.append(f"{method} {path}")
        if paid:
            return 200, self.new_token() if gives_tokens else {}
        if FREE.fullmatch(f"{method} {path}"):
            if gives_tokens and token in self.valid:
                return 200, {}
            v3 = "/v3/" in path
            if gives_tokens and ((token and not v3) or (v3 and self.required)):
                return 401, {}
            if v3:
                return 200, {}
        return 402, price

    def client(self, version: int = 2, signer: bool = False, timeout: float = 5.0) -> Any:
        module = importlib.import_module(f"browser_use_sdk.v{version}")
        wallet = {"x402": x402_helpers.x402_client_from_private_key(KEY)} if signer else {"x402_private_key": KEY}
        return module.AsyncBrowserUse(base_url=f"{self.url}/api/v{version}", timeout=timeout, **wallet)


@pytest.fixture
def cloud(monkeypatch: pytest.MonkeyPatch) -> Any:
    pytest.importorskip("x402")
    monkeypatch.delenv("BROWSER_USE_API_KEY", raising=False)
    api = Cloud()
    yield api
    api.stopped.set()
    api.server.shutdown()
    api.server.server_close()


def run_path(client: Any) -> str:
    return "/tasks/run-1/status" if "/v2" in str(client._http._client.base_url) else "/sessions/run-1"


async def pay(client: Any) -> None:
    """Start a run, which is always a paid call."""
    await client._http.request("POST", "/sessions", json={"task": "title"})


async def poll(client: Any, count: int = 10) -> Counter[Any]:
    """Poll a run in parallel and count the outcomes: ok, the status of an API error, or the error class."""
    path = run_path(client)
    answers = await asyncio.gather(
        *(client._http.request("GET", path) for _ in range(count)), return_exceptions=True
    )
    return Counter(
        a.status_code if isinstance(a, BrowserUseError) else type(a).__name__ if isinstance(a, BaseException) else "ok"
        for a in answers
    )


@pytest.mark.parametrize(
    ("version", "required", "signer", "start", "sign_in", "outcome"),
    [
        (2, False, False, "new process", "ok", "ok"),
        (2, False, False, "new process", "down", 503),
        (2, False, False, "new process", "hang", "ReadTimeout"),
        (2, False, False, "new process", "refused", 401),
        (2, False, False, "new process", "unknown wallet", 402),
        (2, False, False, "dead token", "ok", "ok"),
        (2, False, False, "dead token", "down", 401),
        (2, False, False, "dead token", "hang", 401),
        (2, False, True, "new process", "ok", 402),
        (2, False, True, "new process", "down", 503),
        (2, False, True, "new process", "hang", "ReadTimeout"),
        (2, False, True, "dead token", "ok", 401),
        (2, False, True, "dead token", "down", 401),
        (3, False, False, "new process", "ok", "ok"),
        (3, False, False, "new process", "down", "ok"),
        (3, False, False, "new process", "hang", "ok"),
        (3, False, True, "dead token", "ok", "ok"),
        (3, True, False, "new process", "ok", "ok"),
        (3, True, False, "new process", "down", 401),
        (3, True, False, "dead token", "ok", "ok"),
        (3, True, True, "new process", "ok", 401),
        (3, True, True, "dead token", "ok", 401),
    ],
)
def test_a_call_on_an_existing_run_never_pays_when_the_server_gives_tokens(
    cloud: Cloud, version: int, required: bool, signer: bool, start: str, sign_in: str, outcome: Any
) -> None:
    async def main() -> Counter[Any]:
        client = cloud.client(version, signer, timeout=0.6 if sign_in == "hang" else 5.0)
        if start == "dead token":
            await pay(client)
            cloud.valid.clear()
        cloud.sign_in, cloud.delay, cloud.required = sign_in, 0.05, required
        cloud.payments.clear()
        first = await poll(client)
        # Also not on the next poll, when the SDK has dropped the dead token.
        await poll(client, 1)
        return first

    assert asyncio.run(main()) == {outcome: 10}
    assert cloud.payments == []


@pytest.mark.parametrize("sign_in", ["ok", "down"])
def test_calls_at_the_same_time_share_one_sign_in_also_when_it_fails(cloud: Cloud, sign_in: str) -> None:
    cloud.sign_in, cloud.delay = sign_in, 0.3
    asyncio.run(poll(cloud.client()))
    assert cloud.sign_ins == 1


@pytest.mark.parametrize("signer", [False, True], ids=["private key", "own signer"])
@pytest.mark.parametrize("sign_in", ["no route", "no secret"])
def test_a_server_without_tokens_works_as_before(cloud: Cloud, sign_in: str, signer: bool) -> None:
    async def main() -> None:
        cloud.sign_in = sign_in
        v2, v3 = cloud.client(2, signer), cloud.client(3, signer)
        assert await poll(v2, 2) == {"ok": 2}
        assert await poll(v3, 2) == {"ok": 2}

    asyncio.run(main())
    # V2 asks for a payment for each poll there, and V3 never does.
    assert cloud.payments == ["GET /api/v2/tasks/run-1/status"] * 2


def test_the_token_goes_with_the_free_calls_on_a_run_only(cloud: Cloud) -> None:
    free = [
        ("GET", "/api/v2/tasks/a"),
        ("GET", "/api/v2/tasks/a/status"),
        ("GET", "/api/v2/tasks/a/logs"),
        ("PATCH", "/api/v2/tasks/a"),
        ("GET", "/api/v2/sessions/a"),
        ("PATCH", "/api/v2/sessions/a"),
        ("DELETE", "/api/v2/sessions/a"),
        ("GET", "/api/v3/sessions/a"),
        ("GET", "/api/v3/sessions/a/messages"),
        ("POST", "/api/v3/sessions/a/stop"),
        ("DELETE", "/api/v3/sessions/a"),
    ]
    # The server asks for a payment for these with a token too.
    paid = [
        ("GET", "/api/v2/tasks"),
        ("POST", "/api/v2/tasks"),
        ("GET", "/api/v2/files/tasks/a/output-files/b"),
        ("POST", "/api/v2/files/sessions/a/presigned-url"),
        ("GET", "/api/v3/sessions/a/files"),
    ]

    async def main() -> None:
        client = cloud.client()
        await pay(client)
        cloud.payments.clear()
        for method, path in [*free, *paid]:
            await client._http.request(method, cloud.url + path)

    asyncio.run(main())
    assert cloud.payments == [f"{method} {path}" for method, path in paid]
    assert {(method, path) for method, path, token in cloud.calls if token} == set(free)
    assert cloud.sign_ins == 0


def test_a_failed_renewal_keeps_the_token_of_a_payment_in_the_meantime(cloud: Cloud) -> None:
    async def main() -> None:
        client = cloud.client()
        await pay(client)
        cloud.valid.clear()
        cloud.sign_in, cloud.delay = "down", 0.4
        waiting = asyncio.create_task(poll(client, 1))
        await asyncio.sleep(0.15)
        await pay(client)
        cloud.payments.clear()
        assert await waiting == {"ok": 1}
        assert await poll(client, 1) == {"ok": 1}

    asyncio.run(main())
    assert (cloud.payments, cloud.sign_ins) == ([], 1)


def test_an_old_token_is_renewed_early_and_a_failure_keeps_it(cloud: Cloud, monkeypatch: pytest.MonkeyPatch) -> None:
    async def main() -> None:
        client, now = cloud.client(), time.monotonic()
        clock = SimpleNamespace(monotonic=lambda: now + 0.0)
        monkeypatch.setattr(x402_helpers, "time", clock)
        await pay(client)
        cloud.payments.clear()
        for hours, sign_in, sign_ins in [(22, "ok", 0), (23, "down", 1), (23, "down", 1), (23.1, "ok", 2)]:
            clock.monotonic = lambda hours=hours: now + hours * 3600
            cloud.sign_in = sign_in
            assert await poll(client, 3) == {"ok": 3}
            assert cloud.sign_ins == sign_ins, hours

    asyncio.run(main())
    assert cloud.payments == []
    assert len({token for _, _, token in cloud.calls if token}) == 2


def test_a_cancelled_call_does_not_end_the_sign_in_of_the_others(cloud: Cloud) -> None:
    async def main() -> list[Any]:
        client = cloud.client()
        cloud.delay = 0.3
        path = run_path(client)
        calls = [asyncio.create_task(client._http.request("GET", path)) for _ in range(4)]
        await asyncio.sleep(0.1)
        calls[0].cancel()
        return await asyncio.gather(*calls, return_exceptions=True)

    first, *others = asyncio.run(main())
    assert isinstance(first, asyncio.CancelledError)
    assert others == [{"detail": "test"}] * 3
    # The cancelled one, and one more for all the others.
    assert (cloud.payments, cloud.sign_ins) == ([], 2)


@pytest.mark.parametrize("signer", [False, True], ids=["private key", "own signer"])
@pytest.mark.parametrize("start", ["live token", "new process"])
@pytest.mark.parametrize("old", ["no route", "no secret"])
def test_an_old_instance_gets_no_payment_after_the_server_showed_tokens(
    cloud: Cloud, old: str, start: str, signer: bool
) -> None:
    async def main() -> None:
        client = cloud.client(2, signer)
        await (pay(client) if start == "live token" else poll(client, 1))
        cloud.payments.clear()
        cloud.sign_in = old
        assert await poll(client, 3) == {402: 3}
        assert await poll(client, 1) == {402: 1}
        cloud.sign_in = "ok"
        # An own signer has no token in a new process.
        assert await poll(client, 3) == ({402: 3} if signer and start == "new process" else {"ok": 3})

    asyncio.run(main())
    assert cloud.payments == []


@pytest.mark.parametrize(
    ("busy", "retry_after", "timeout", "outcome", "sign_ins"),
    [(1, 1, 5.0, "ok", 2), (1, 60, 5.0, "ok", 2), (2, 0, 5.0, 429, 2), (1, 1, 0.9, 429, 1)],
    ids=["once", "long wait is cut", "twice", "longer than the timeout"],
)
def test_a_busy_sign_in_is_tried_once_more(
    cloud: Cloud,
    monkeypatch: pytest.MonkeyPatch,
    busy: int,
    retry_after: int,
    timeout: float,
    outcome: Any,
    sign_ins: int,
) -> None:
    cloud.busy, cloud.retry_after = busy, retry_after
    if retry_after == 60:
        monkeypatch.setattr(x402_helpers, "_MAX_SIGN_IN_WAIT", 0.3)
    started = time.monotonic()
    assert asyncio.run(poll(cloud.client(timeout=timeout), 5)) == {outcome: 5}
    waited = time.monotonic() - started
    assert (cloud.payments, cloud.sign_ins) == ([], sign_ins)
    assert (waited >= min(retry_after, 0.3)) == (sign_ins == 2)


@pytest.mark.parametrize("proxy", ["socks5://127.0.0.1:9", "http://127.0.0.1:9"])
@pytest.mark.parametrize("version", [2, 3])
def test_the_sign_in_ignores_the_proxy_of_the_environment_as_the_calls_do(
    cloud: Cloud, monkeypatch: pytest.MonkeyPatch, version: int, proxy: str
) -> None:
    for name in ("NO_PROXY", "no_proxy"):
        monkeypatch.delenv(name, raising=False)
    for name in ("ALL_PROXY", "HTTP_PROXY", "HTTPS_PROXY", "http_proxy"):
        monkeypatch.setenv(name, proxy)
    assert asyncio.run(poll(cloud.client(version), 2)) == {"ok": 2}
    assert (cloud.payments, cloud.sign_ins) == ([], 1)


def test_a_login_in_the_base_url_still_goes_with_the_calls(cloud: Cloud) -> None:
    cloud.url = cloud.url.replace("//", "//user:pass@")

    async def main() -> None:
        client = cloud.client()
        await pay(client)
        assert await poll(client, 2) == {"ok": 2}

    asyncio.run(main())
    assert cloud.logins == {"Basic " + base64.b64encode(b"user:pass").decode()}


@pytest.mark.parametrize("version", [2, 3])
def test_one_client_works_under_trio(cloud: Cloud, version: int) -> None:
    trio = pytest.importorskip("trio")
    client, outcomes = cloud.client(version), []

    async def one() -> None:
        await client._http.request("GET", run_path(client))
        outcomes.append("ok")

    async def main() -> None:
        async with trio.open_nursery() as nursery:
            for _ in range(5):
                nursery.start_soon(one)

    for _ in range(2):
        trio.run(main)
        cloud.valid.clear()
        cloud.required = True
    trio.run(client.close)
    assert outcomes == ["ok"] * 10
    assert (cloud.payments, cloud.sign_ins) == ([], 2)


@pytest.mark.parametrize("sign_in", ["ok", "down", "no route"])
def test_one_client_works_in_several_threads_and_event_loops(cloud: Cloud, sign_in: str) -> None:
    cloud.sign_in, cloud.delay = sign_in, 0.2
    client, outcomes = cloud.client(3), []
    threads = [
        threading.Thread(target=lambda: outcomes.append(asyncio.run(poll(client, 5))), daemon=True) for _ in range(3)
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(10)
    assert outcomes == [{"ok": 5}] * 3
    assert cloud.payments == []


def test_one_client_renews_a_dead_token_in_a_second_event_loop(cloud: Cloud) -> None:
    client = cloud.client()

    assert asyncio.run(poll(client, 5)) == {"ok": 5}
    cloud.valid.clear()
    assert asyncio.run(poll(client, 5)) == {"ok": 5}
    assert (cloud.payments, cloud.sign_ins) == ([], 2)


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
    client = importlib.import_module(f"browser_use_sdk.{module}").AsyncBrowserUse(api_key, x402_private_key=KEY)
    auth = client._http._client.auth
    assert isinstance(auth, x402_helpers.WalletTokenAuth) == (api_key is None)
