from __future__ import annotations

import asyncio
import base64
import json
import threading
import time
import uuid
from collections.abc import AsyncGenerator, Generator
from typing import Any
from urllib.parse import urlsplit

import httpx
from pydantic import SecretStr

from .errors import BrowserUseError

_DEFAULT_ISSUER = "https://auth.browser-use.com"
_ASSERTION_TYPE = "urn:ietf:params:oauth:client-assertion-type:jwt-bearer"
# The token endpoint refuses an exp above 60 s, so 30 s leaves room for clock skew in both directions.
_ASSERTION_LIFE_SECONDS = 30
_REFRESH_BEFORE_END_SECONDS = 60
_TOKEN_REQUEST_TIMEOUT = httpx.Timeout(30.0).as_dict()


def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def _load_key(private_key: str | bytes) -> tuple[str, Any]:
    try:
        from cryptography.hazmat.primitives.asymmetric import ec, ed25519, rsa
        from cryptography.hazmat.primitives.serialization import load_pem_private_key
    except ImportError as error:
        raise ImportError(
            'OAuthClientCredentials needs the "cryptography" package. Install it with: pip install "browser-use-sdk[oauth]"'
        ) from error
    key = load_pem_private_key(private_key.encode() if isinstance(private_key, str) else private_key, None)
    if isinstance(key, ec.EllipticCurvePrivateKey) and isinstance(key.curve, ec.SECP256R1):
        return "ES256", key
    if isinstance(key, ed25519.Ed25519PrivateKey):
        return "EdDSA", key
    if isinstance(key, rsa.RSAPrivateKey):
        return "PS256", key
    raise ValueError("The private key must be an EC P-256 key (ES256), an Ed25519 key (EdDSA), or an RSA key (PS256).")


def _sign(alg: str, key: Any, data: bytes) -> bytes:
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import ec, padding
    from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature

    if alg == "ES256":
        r, s = decode_dss_signature(key.sign(data, ec.ECDSA(hashes.SHA256())))
        return r.to_bytes(32, "big") + s.to_bytes(32, "big")
    if alg == "EdDSA":
        return key.sign(data)
    return key.sign(data, padding.PSS(mgf=padding.MGF1(hashes.SHA256()), salt_length=32), hashes.SHA256())


def require_https(url: str, name: str) -> None:
    """Refuse a URL that would send a token in clear text; a loopback host is for local tests."""
    parts = urlsplit(url)
    loopback = parts.scheme == "http" and parts.hostname in ("localhost", "127.0.0.1", "::1")
    if not (parts.scheme == "https" and parts.hostname) and not loopback:
        raise ValueError(f"The {name} must be an https URL.")


class OAuthClientCredentials(httpx.Auth):
    """OAuth 2.0 client credentials with ``private_key_jwt``: signs the assertion, caches the token, and renews it 60 seconds before its end."""

    def __init__(
        self,
        client_id: str,
        private_key: str | bytes,
        *,
        issuer: str = _DEFAULT_ISSUER,
        scope: list[str] | None = None,
    ) -> None:
        self._client_id = client_id
        self._alg, self._key = _load_key(private_key)
        self._issuer = issuer.rstrip("/")
        require_https(self._issuer, "issuer")
        self._scope = scope
        # A SecretStr keeps the token out of a print of the fields, and an empty one means no token.
        self._token = SecretStr("")
        self._refresh_at = 0.0
        # Concurrent calls share one token request, as in the TypeScript SDK.
        self._thread_lock = threading.Lock()
        self._task_lock: tuple[asyncio.AbstractEventLoop, asyncio.Lock] | None = None

    def _assertion(self) -> str:
        now = int(time.time())
        header = {"alg": self._alg, "typ": "client-authentication+jwt"}
        claims = {
            "iss": self._client_id,
            "sub": self._client_id,
            "aud": self._issuer,
            "iat": now,
            "exp": now + _ASSERTION_LIFE_SECONDS,
            "jti": str(uuid.uuid4()),
        }
        signing_input = f"{_b64url(json.dumps(header).encode())}.{_b64url(json.dumps(claims).encode())}"
        return f"{signing_input}.{_b64url(_sign(self._alg, self._key, signing_input.encode()))}"

    def _stale(self) -> bool:
        return not self._token.get_secret_value() or time.time() >= self._refresh_at

    def _token_request(self) -> httpx.Request:
        form = {
            "grant_type": "client_credentials",
            "client_assertion_type": _ASSERTION_TYPE,
            "client_assertion": self._assertion(),
        }
        if self._scope:
            form["scope"] = " ".join(self._scope)
        # A request built outside the client has no timeout, so it gets one here.
        return httpx.Request(
            "POST", f"{self._issuer}/oauth/token", data=form, extensions={"timeout": _TOKEN_REQUEST_TIMEOUT}
        )

    def _store(self, response: httpx.Response) -> None:
        try:
            body = response.json()
        except ValueError:
            body = None
        fields: dict[str, Any] = body if isinstance(body, dict) else {}
        token, life = fields.get("access_token"), fields.get("expires_in")
        if not response.is_success or not isinstance(token, str) or not isinstance(life, (int, float)):
            parts = [fields.get("error"), fields.get("error_description")]
            reason = ": ".join(part for part in parts if isinstance(part, str)) or f"HTTP {response.status_code}"
            # A 200 answer with a missing field can hold a token, so the error keeps only the body of a refusal.
            detail = None if response.is_success else body
            wait = response.headers.get("Retry-After", "").strip()
            retry_after = int(wait) if wait.isascii() and wait.isdigit() else None
            raise BrowserUseError(response.status_code, f"OAuth token request failed: {reason}", detail, retry_after)
        self._token = SecretStr(token)
        self._refresh_at = time.time() + life - _REFRESH_BEFORE_END_SECONDS

    def sync_auth_flow(self, request: httpx.Request) -> Generator[httpx.Request, httpx.Response, None]:
        """Add a valid access token to the request, from the cache when it has more than 60 seconds left."""
        with self._thread_lock:
            if self._stale():
                response = yield self._token_request()
                response.read()
                self._store(response)
            sent = self._token
        request.headers["Authorization"] = f"Bearer {sent.get_secret_value()}"
        response = yield request
        # A refused token leaves the cache, and a late 401 for an older token keeps the newer one.
        if response.status_code == 401:
            # The lock keeps a token that another thread stores between the check and the reset.
            with self._thread_lock:
                if self._token is sent:
                    self._token = SecretStr("")

    async def async_auth_flow(self, request: httpx.Request) -> AsyncGenerator[httpx.Request, httpx.Response]:
        """Add a valid access token to the request, from the cache when it has more than 60 seconds left."""
        # An asyncio lock belongs to one event loop, so a new loop gets a new lock.
        loop = asyncio.get_running_loop()
        held = self._task_lock
        if held is None or held[0] is not loop:
            held = self._task_lock = (loop, asyncio.Lock())
        async with held[1]:
            if self._stale():
                response = yield self._token_request()
                await response.aread()
                self._store(response)
            sent = self._token
        request.headers["Authorization"] = f"Bearer {sent.get_secret_value()}"
        response = yield request
        # A refused token leaves the cache, and a late 401 for an older token keeps the newer one.
        if response.status_code == 401 and self._token is sent:
            self._token = SecretStr("")
