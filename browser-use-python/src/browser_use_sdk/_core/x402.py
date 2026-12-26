"""Helpers for the optional x402 (pay-per-request) integration.

x402 is an HTTP payment protocol: instead of an API key, requests are
authenticated by signing a small USDC payment. See
``cloud/guides/x402`` in the docs and
https://www.x402.org for details.

The ``x402`` extra (``pip install "browser-use-sdk[x402]"``) pulls in the
real ``x402`` and ``eth-account`` packages. Until the user actually opts in
to x402 mode (by passing ``x402=`` or ``x402_private_key=`` to a client),
nothing in this file is imported.
"""

from __future__ import annotations

import asyncio
import importlib
import re
import sys
import threading
import time
from collections.abc import AsyncGenerator, Callable
from decimal import Decimal, InvalidOperation, ROUND_FLOOR, localcontext
from typing import Any, Generic, NamedTuple, TypeVar
from urllib.parse import urlsplit

import httpx

from .errors import BrowserUseError

# Public alias for optional x402.x402Client type
# Real class is only available when the x402 extra installed (Python 3.10+)
X402Client = Any


X402_BASE_URL_DEFAULT = "https://x402.api.browser-use.com/api/v3"
X402_BASE_URL_DEFAULT_V2 = "https://x402.api.browser-use.com/api/v2"

# Balance check is served on the regular (non-x402) host
X402_BALANCE_BASE_URL_DEFAULT = "https://api.browser-use.com/api/v3"

# Each paid response carries it; sent back, it makes polls, stop and delete free for that wallet.
WALLET_TOKEN_HEADER = "X-Browser-Use-Wallet-Token"

_USDC_ATOMIC_UNITS_PER_DOLLAR = Decimal("1000000")
_BALANCE_ACTION = "read credit balance"
_TOKEN_ACTION = "manage sessions for 24 hours"
# One hour before the token ends.
_TOKEN_REFRESH_SECONDS = 23 * 3600
_TOKEN_RETRY_SECONDS = 60
_MAX_SIGN_IN_WAIT = 5.0
# The calls that the server makes free with a token. All others on a run, such as files, stay paid calls.
_FREE_WITH_TOKEN = re.compile(
    r"GET .*/(sessions/[^/]+(/messages)?|tasks/[^/]+(/status|/logs)?)"
    r"|POST .*/sessions/[^/]+/stop|PATCH .*/(sessions|tasks)/[^/]+|DELETE .*/sessions/[^/]+"
)
_NO_PAYMENT = "browser_use_no_payment"
_TOKEN_NEEDED = (
    "This call needs the token of the wallet that paid for the run, and the SDK has none that the server takes. "
    "Nothing was charged. With your own x402 client, make a paid request first, such as a new run."
)


def _build_wallet_auth_message(
    address: str, issued_at: str, nonce: str, action: str = _BALANCE_ACTION
) -> str:
    # MUST match the backend's build_wallet_auth_message exactly.
    return (
        "Browser Use x402 wallet authentication\n"
        f"Action: {action}\n"
        f"Wallet: {address}\n"
        f"Issued At: {issued_at}\n"
        f"Nonce: {nonce}"
    )


def _signed_wallet_auth(private_key: str, action: str) -> dict[str, str]:
    """Sign the wallet message for one action; no funds move."""
    import secrets
    from datetime import datetime, timezone

    try:
        from eth_account import Account
        from eth_account.messages import encode_defunct
    except ImportError as e:
        raise _missing_x402() from e

    account = Account.from_key(private_key)
    address = account.address
    issued_at = datetime.now(timezone.utc).isoformat()
    nonce = secrets.token_hex(16)
    message = _build_wallet_auth_message(address, issued_at, nonce, action)
    signature = account.sign_message(encode_defunct(text=message)).signature.hex()
    if not signature.startswith("0x"):
        signature = "0x" + signature
    return {"address": address, "issued_at": issued_at, "nonce": nonce, "signature": signature}


class _SignIn(NamedTuple):
    """How one sign-in ended; without a token, either the server gives none or it failed."""

    token: str | None = None
    # False when the server has no token route: only then may a call on an existing run pay.
    offered: bool = True
    error: Exception | None = None
    ended_at: float = 0.0


async def fetch_wallet_token(
    private_key: str | None, base_url: str, timeout: float, transport: httpx.AsyncBaseTransport
) -> _SignIn:
    """Get a wallet token for a signature, or without a key only ask if the server gives tokens. Never pays."""
    url = urlsplit(base_url)
    bodies = [_signed_wallet_auth(private_key, _TOKEN_ACTION)] if private_key else []
    # A 404 is a wallet without a payment or a server without tokens; an unsigned call tells which one.
    bodies.append({"address": "", "issued_at": "", "nonce": "", "signature": ""})
    # Not closed, because that would close the transport of the calls.
    http = httpx.AsyncClient(transport=transport, timeout=timeout)
    try:
        for body in bodies:
            resp = await _post_again_after_429(http, f"{url.scheme}://{url.netloc}/api/v3/x402/token", body)
            if resp.status_code != 404:
                break
    except httpx.TransportError as e:
        message = f"The wallet sign-in failed, so the call did not run and nothing was charged. {e}".strip()
        error = type(e)(message)
        error.__cause__ = e
        return _SignIn(error=error)
    token = resp.headers.get(WALLET_TOKEN_HEADER)
    if resp.is_success and token:
        return _SignIn(token)
    if resp.status_code in (402, 404):
        return _SignIn(offered=False)
    if body is bodies[-1] and resp.status_code in (401, 422):
        return _SignIn()
    try:
        detail = resp.json()
    except ValueError:
        detail = None
    reason = detail.get("detail") if isinstance(detail, dict) else None
    message = f"The wallet sign-in failed, so the call did not run and nothing was charged. {reason or ''}".strip()
    return _SignIn(error=BrowserUseError(resp.status_code, message, detail, _retry_after(resp)))


def _retry_after(resp: httpx.Response) -> int | None:
    raw = resp.headers.get("Retry-After", "").strip()
    return int(raw) if raw.isascii() and raw.isdigit() else None


async def _post_again_after_429(http: httpx.AsyncClient, url: str, body: dict[str, str]) -> httpx.Response:
    resp = await http.post(url, json=body)
    if resp.status_code == 429:
        asked = _retry_after(resp)
        wait = min(1.0 if asked is None else asked, _MAX_SIGN_IN_WAIT)
        limit = http.timeout.read
        if limit is None or wait < limit:
            await _async_library().sleep(wait)
            resp = await http.post(url, json=body)
    return resp


def _async_library() -> Any:
    """The module asyncio or trio, chosen as httpcore does it: trio always loads sniffio."""
    sniffio = sys.modules.get("sniffio")
    return importlib.import_module("trio") if sniffio and sniffio.current_async_library() == "trio" else asyncio


def _event_loop() -> Any:
    library = _async_library()
    return asyncio.get_running_loop() if library is asyncio else library.lowlevel.current_trio_token()


def _has_ended(loop: Any) -> bool:
    if isinstance(loop, asyncio.AbstractEventLoop):
        return loop.is_closed()
    try:
        # A trio token has no other public sign of its end.
        loop.run_sync_soon(int)
    except RuntimeError:
        return True
    return False


_T = TypeVar("_T")


class _PerLoop(Generic[_T]):
    """One value for each event loop, because a connection or a lock works only in the loop that made it."""

    def __init__(self, make: Callable[[], _T]) -> None:
        self._make = make
        # One client can serve several threads, each with its own event loop.
        self._guard = threading.Lock()
        self._values: dict[Any, _T] = {}

    def get(self) -> _T:
        loop = _event_loop()
        with self._guard:
            if loop not in self._values:
                self._values = {known: value for known, value in self._values.items() if not _has_ended(known)}
                self._values[loop] = self._make()
            return self._values[loop]

    def pop(self) -> _T | None:
        with self._guard:
            return self._values.pop(_event_loop(), None)


class LoopTransport(httpx.AsyncBaseTransport):
    """One connection pool for each event loop."""

    def __init__(self) -> None:
        verify = httpx.create_ssl_context()
        self._pools = _PerLoop(lambda: httpx.AsyncHTTPTransport(verify=verify))

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        return await self._pools.get().handle_async_request(request)

    async def aclose(self) -> None:
        pool = self._pools.pop()
        if pool:
            await pool.aclose()


class WalletTokenTransport(httpx.AsyncBaseTransport):
    """Send a call through the paying transport only when WalletTokenAuth lets it pay."""

    def __init__(self, paying: httpx.AsyncBaseTransport, plain: httpx.AsyncBaseTransport) -> None:
        self._paying = paying
        self._plain = plain

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        transport = self._plain if request.extensions.get(_NO_PAYMENT) else self._paying
        return await transport.handle_async_request(request)

    async def aclose(self) -> None:
        # The paying transport sends through the plain one and closes it.
        await self._paying.aclose()


class WalletTokenAuth(httpx.Auth):
    """Keep the wallet token of paid responses and send it with calls on an existing run.

    Such a call never pays when the server gives tokens: it goes out without a payment, and may
    pay only after the server showed that it has no token route and never showed the opposite.
    """

    def __init__(
        self, private_key: str | None, base_url: str, timeout: float, transport: httpx.AsyncBaseTransport
    ) -> None:
        self._private_key = private_key
        self._base_url = base_url
        self._timeout = timeout
        self._transport = transport
        self._token: str | None = None
        self._refresh_at = 0.0
        self._last = _SignIn()
        # During a deploy an old instance can still say that there is no token route.
        self._gives_tokens = False
        self._guard = threading.Lock()
        self._locks = _PerLoop(lambda: _async_library().Lock())

    def _keep(self, token: str | None) -> None:
        if token:
            with self._guard:
                self._token = token
                self._refresh_at = time.monotonic() + _TOKEN_REFRESH_SECONDS
                self._gives_tokens = True

    def _drop(self, refused: str | None) -> None:
        with self._guard:
            # A paid call can have brought a newer token in the meantime.
            if self._token == refused:
                self._token = None

    def _newer(self, refused: str | None) -> _SignIn | None:
        token = self._token
        return _SignIn(token) if token and token != refused else None

    async def _fetch(self) -> _SignIn:
        result = await fetch_wallet_token(self._private_key, self._base_url, self._timeout, self._transport)
        self._keep(result.token)
        now = time.monotonic()
        with self._guard:
            if not result.token and self._refresh_at <= now:
                self._refresh_at = now + _TOKEN_RETRY_SECONDS
            if result.offered and not result.error:
                self._gives_tokens = True
            self._last = result._replace(ended_at=now)
        return self._last

    async def _sign_in(self, refused: str | None, started: float) -> _SignIn:
        """Get another token than the refused one. Calls that wait together share one sign-in, also a failed one."""
        found = self._newer(refused)
        if found:
            return found
        async with self._locks.get():
            last = self._last
            if not self._newer(refused) and (last.token or last.ended_at < started):
                last = await self._fetch()
        # A paid call can have brought a token while the sign-in failed.
        return self._newer(refused) or last

    async def async_auth_flow(
        self, request: httpx.Request
    ) -> AsyncGenerator[httpx.Request, httpx.Response]:
        if request.url.userinfo:
            # httpx takes the login of a base URL only for a client without auth.
            next(httpx.BasicAuth(request.url.username, request.url.password).auth_flow(request))
        if not _FREE_WITH_TOKEN.fullmatch(f"{request.method} {request.url.path}"):
            response = yield request
            self._keep(response.headers.get(WALLET_TOKEN_HEADER))
            return
        started = time.monotonic()
        # A new process has no token of the run that it polls, and an old token ends after 24 hours.
        # A failure does not matter yet: the server may take the old token, or none on V3.
        if self._private_key and started >= self._refresh_at:
            await self._sign_in(self._token, started)
        request.extensions[_NO_PAYMENT] = True
        sent = self._token
        if sent:
            request.headers[WALLET_TOKEN_HEADER] = sent
        response = yield request
        if response.status_code == 401:
            # An own signer cannot sign in, but another call can have brought a new token.
            result = await self._sign_in(sent, started) if self._private_key else self._newer(sent) or _SignIn()
            if not result.token:
                self._drop(sent)
                return
        elif response.status_code == 402:
            result = await self._sign_in(sent, started)
            if result.error:
                raise result.error
        else:
            self._keep(response.headers.get(WALLET_TOKEN_HEADER))
            return
        # A 401 or 402 comes before the call runs, so a repeat is safe for stop and delete too.
        may_pay = not result.offered and not self._gives_tokens
        if result.token:
            request.headers[WALLET_TOKEN_HEADER] = result.token
            response = yield request
        elif may_pay:
            del request.extensions[_NO_PAYMENT]
            request.headers.pop(WALLET_TOKEN_HEADER, None)
            response = yield request
        if response.status_code == 402 and not may_pay:
            raise BrowserUseError(402, _TOKEN_NEEDED)
        self._keep(response.headers.get(WALLET_TOKEN_HEADER))


async def get_wallet_balance(
    private_key: str,
    *,
    base_url: str = X402_BALANCE_BASE_URL_DEFAULT,
    timeout: float = 30.0,
    **extra: Any,
) -> dict[str, Any]:
    """Read a wallet-derived project's credit balance

    Authenticates with an off-chain wallet signature (EIP-191): signs a
    canonical message proving control of the address; the server resolves the
    wallet to its project and returns the balance.

    Returns the parsed JSON: ``wallet``, ``project_id``, ``total_credits_usd``,
    ``additional_credits_usd``.
    """
    body = _signed_wallet_auth(private_key, _BALANCE_ACTION)
    async with httpx.AsyncClient(timeout=timeout) as http:
        resp = await http.post(f"{base_url.rstrip('/')}/x402/balance", json={**body, **extra})
        resp.raise_for_status()
        return resp.json()


def _missing_x402() -> ImportError:
    return ImportError(
        "x402 mode requires the optional 'x402' extra. "
        'Install with: pip install "browser-use-sdk[x402]"  '
        "(needs Python 3.10+)."
    )


def _max_payment_atomic_units(max_payment_usd: float | str) -> int:
    try:
        amount = Decimal(str(max_payment_usd))
    except (InvalidOperation, ValueError) as e:
        raise ValueError("x402_max_payment_usd must be a positive finite number") from e
    if not amount.is_finite() or amount <= 0:
        raise ValueError("x402_max_payment_usd must be a positive finite number")
    # Exact scaling: the default 28-digit context could round long caps upward before flooring.
    with localcontext() as ctx:
        ctx.prec = len(amount.as_tuple().digits) + 7
        atomic_units = int(
            (amount * _USDC_ATOMIC_UNITS_PER_DOLLAR).to_integral_value(
                rounding=ROUND_FLOOR
            )
        )
    if atomic_units < 1:
        raise ValueError(
            "x402_max_payment_usd must resolve to at least one USDC atomic unit"
        )
    return atomic_units


def apply_x402_max_payment_usd(
    client: X402Client, max_payment_usd: float | str
) -> X402Client:
    """Add a hard USD ceiling to an x402 client."""
    try:
        x402_pkg = importlib.import_module("x402")
    except ImportError as e:
        raise _missing_x402() from e
    register_policy = getattr(client, "register_policy", None)
    if not callable(register_policy):
        raise TypeError("The supplied x402 client does not support payment policies")
    register_policy(x402_pkg.max_amount(_max_payment_atomic_units(max_payment_usd)))
    return client


def x402_client_from_private_key(
    private_key: str, *, max_payment_usd: float | str = 1.0
) -> X402Client:
    """Build a ready-to-use ``x402Client`` from an EVM private key.

    Equivalent to::

        from x402 import x402Client
        from x402.mechanisms.evm import EthAccountSigner
        from x402.mechanisms.evm.exact.register import register_exact_evm_client
        from eth_account import Account

        client = x402Client()
        register_exact_evm_client(client, EthAccountSigner(Account.from_key(key)))
    """
    try:
        eth_account = importlib.import_module("eth_account")
        x402_pkg = importlib.import_module("x402")
        evm_pkg = importlib.import_module("x402.mechanisms.evm")
        register_pkg = importlib.import_module("x402.mechanisms.evm.exact.register")
    except ImportError as e:
        raise _missing_x402() from e

    account = eth_account.Account.from_key(private_key)
    client = x402_pkg.x402Client()
    register_pkg.register_exact_evm_client(client, evm_pkg.EthAccountSigner(account))
    return apply_x402_max_payment_usd(client, max_payment_usd)


def x402_async_httpx_client(
    x402_client: X402Client,
    *,
    base_url: str,
    timeout: float,
    api_key: str = "",
    private_key: str | None = None,
) -> Any:
    """Return an ``httpx.AsyncClient``-compatible client wired for x402.

    If ``api_key`` is non-empty, the ``X-Browser-Use-API-Key`` header is sent
    on every request (top-up mode — backend credits the API key's project
    instead of auto-creating one keyed to the wallet). Without it, the client
    keeps the wallet token of the paid responses for later calls on a run.
    """
    try:
        clients_pkg = importlib.import_module("x402.http.clients")
    except ImportError as e:
        raise _missing_x402() from e

    if api_key:
        # The runs belong to the project of the key, so no wallet token applies.
        return clients_pkg.x402HttpxClient(
            x402_client,
            base_url=base_url,
            timeout=timeout,
            headers={"X-Browser-Use-API-Key": api_key},
        )
    plain = LoopTransport()
    return httpx.AsyncClient(
        transport=WalletTokenTransport(clients_pkg.x402_httpx_transport(x402_client, plain), plain),
        base_url=base_url,
        timeout=timeout,
        auth=WalletTokenAuth(private_key, base_url, timeout, plain),
    )
