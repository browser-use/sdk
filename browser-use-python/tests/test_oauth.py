"""The OAuth 2.0 client credentials provider against a mocked token endpoint."""

from __future__ import annotations

import asyncio
import base64
import json
import time
from typing import Any
from urllib.parse import parse_qs

import httpx
import pytest
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec, ed25519, padding, rsa
from cryptography.hazmat.primitives.asymmetric.utils import encode_dss_signature

from browser_use_sdk import BrowserUseError
from browser_use_sdk._core import oauth as oauth_module
from browser_use_sdk.v4 import AsyncBrowserUse, BrowserUse, OAuthClientCredentials

ISSUER = "https://auth.example.com"
CLIENT_ID = "boc_0123456789abcdef0123456789abcdef"
_PAGE = {"items": [], "totalItems": 0, "pageNumber": 1, "pageSize": 10}

_EC = ec.generate_private_key(ec.SECP256R1())
_ED = ed25519.Ed25519PrivateKey.generate()
_RSA = rsa.generate_private_key(public_exponent=65537, key_size=2048)


def _pem(key: Any) -> str:
    return key.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
    ).decode()


def _decode(part: str) -> Any:
    return base64.urlsafe_b64decode(part + "=" * (-len(part) % 4))


def _verify_es256(data: bytes, signature: bytes) -> None:
    r, s = int.from_bytes(signature[:32], "big"), int.from_bytes(signature[32:], "big")
    _EC.public_key().verify(encode_dss_signature(r, s), data, ec.ECDSA(hashes.SHA256()))


def _verify_ps256(data: bytes, signature: bytes) -> None:
    pss = padding.PSS(mgf=padding.MGF1(hashes.SHA256()), salt_length=32)
    _RSA.public_key().verify(signature, data, pss, hashes.SHA256())


class _Endpoint:
    """A token endpoint and an API behind one mock transport."""

    def __init__(self, expires_in: int = 900) -> None:
        self.forms: list[dict[str, str]] = []
        self.api_headers: list[httpx.Headers] = []
        self._expires_in = expires_in

    def __call__(self, request: httpx.Request) -> httpx.Response:
        if str(request.url) == f"{ISSUER}/oauth/token":
            assert request.headers["Content-Type"] == "application/x-www-form-urlencoded"
            self.forms.append({name: values[0] for name, values in parse_qs(request.content.decode()).items()})
            token = {"access_token": f"token-{len(self.forms)}", "token_type": "Bearer", "expires_in": self._expires_in}
            return httpx.Response(200, json=token)
        self.api_headers.append(request.headers)
        return httpx.Response(200, json=_PAGE)


def _client(auth: OAuthClientCredentials, endpoint: Any) -> httpx.Client:
    return httpx.Client(auth=auth, transport=httpx.MockTransport(endpoint))


@pytest.mark.parametrize(
    ("alg", "key", "verify"),
    [
        ("ES256", _EC, _verify_es256),
        ("EdDSA", _ED, lambda data, signature: _ED.public_key().verify(signature, data)),
        ("PS256", _RSA, _verify_ps256),
    ],
    ids=["ES256", "EdDSA", "PS256"],
)
def test_signs_a_client_assertion_that_the_token_endpoint_accepts(alg: str, key: Any, verify: Any) -> None:
    endpoint = _Endpoint()
    auth = OAuthClientCredentials(CLIENT_ID, _pem(key), issuer=f"{ISSUER}/", scope=["browsers:create", "browsers:stop"])
    before = int(time.time())

    with _client(auth, endpoint) as client:
        client.get("https://api.example.com/api/v4/browsers")

    form = endpoint.forms[0]
    assert form["grant_type"] == "client_credentials"
    assert form["client_assertion_type"] == "urn:ietf:params:oauth:client-assertion-type:jwt-bearer"
    assert form["scope"] == "browsers:create browsers:stop"
    header, claims, signature = form["client_assertion"].split(".")
    assert json.loads(_decode(header)) == {"alg": alg, "typ": "client-authentication+jwt"}
    body = json.loads(_decode(claims))
    assert (body["iss"], body["sub"], body["aud"]) == (CLIENT_ID, CLIENT_ID, ISSUER)
    assert body["iat"] >= before
    assert body["exp"] - body["iat"] == 30, "the token endpoint refuses an exp of more than 60 seconds after its own now"
    assert isinstance(body["jti"], str) and body["jti"]
    verify(f"{header}.{claims}".encode(), _decode(signature))
    assert endpoint.api_headers[0]["Authorization"] == "Bearer token-1"


def test_caches_the_token_and_gets_a_new_one_60_seconds_before_the_end(monkeypatch: pytest.MonkeyPatch) -> None:
    now = 1_000_000.0
    monkeypatch.setattr(oauth_module.time, "time", lambda: now)
    endpoint = _Endpoint(expires_in=900)
    auth = OAuthClientCredentials(CLIENT_ID, _pem(_EC), issuer=ISSUER)

    with _client(auth, endpoint) as client:
        client.get("https://api.example.com/a")
        now += 839
        client.get("https://api.example.com/b")
        now += 1
        client.get("https://api.example.com/c")

    assert [headers["Authorization"] for headers in endpoint.api_headers] == [
        "Bearer token-1",
        "Bearer token-1",
        "Bearer token-2",
    ]
    jti = [json.loads(_decode(form["client_assertion"].split(".")[1]))["jti"] for form in endpoint.forms]
    assert len(jti) == 2 and jti[0] != jti[1]


def test_concurrent_calls_share_one_token_request_in_each_event_loop(monkeypatch: pytest.MonkeyPatch) -> None:
    now = 1_000_000.0
    monkeypatch.setattr(oauth_module.time, "time", lambda: now)
    endpoint = _Endpoint()
    auth = OAuthClientCredentials(CLIENT_ID, _pem(_EC), issuer=ISSUER)

    async def slow(request: httpx.Request) -> httpx.Response:
        await asyncio.sleep(0)
        return endpoint(request)

    async def call_twice() -> None:
        async with httpx.AsyncClient(auth=auth, transport=httpx.MockTransport(slow)) as client:
            await asyncio.gather(client.get("https://api.example.com/a"), client.get("https://api.example.com/b"))

    asyncio.run(call_twice())
    now += 900
    asyncio.run(call_twice())

    assert len(endpoint.forms) == 2
    assert [headers["Authorization"] for headers in endpoint.api_headers] == ["Bearer token-1"] * 2 + ["Bearer token-2"] * 2


def test_reports_the_error_of_the_token_endpoint() -> None:
    refusal = {"error": "invalid_client", "error_description": "The client was revoked."}
    auth = OAuthClientCredentials(CLIENT_ID, _pem(_EC), issuer=ISSUER)

    with _client(auth, lambda _: httpx.Response(401, json=refusal)) as client:
        with pytest.raises(BrowserUseError) as raised:
            client.get("https://api.example.com/a")

    assert raised.value.status_code == 401
    assert raised.value.message == "OAuth token request failed: invalid_client: The client was revoked."
    assert "check the client and signing key" in raised.value.recovery["fix"]


def test_asks_for_a_new_token_after_the_api_refuses_the_cached_one() -> None:
    endpoint = _Endpoint()
    statuses = iter([401, 200])

    def handler(request: httpx.Request) -> httpx.Response:
        answer = endpoint(request)
        return answer if "oauth/token" in str(request.url) else httpx.Response(next(statuses), json=_PAGE)

    auth = OAuthClientCredentials(CLIENT_ID, _pem(_EC), issuer=ISSUER)
    with _client(auth, handler) as client:
        assert client.get("https://api.example.com/a").status_code == 401
        assert client.get("https://api.example.com/a").status_code == 200

    sent = [headers["Authorization"] for headers in endpoint.api_headers]
    assert sent == ["Bearer token-1", "Bearer token-2"]
    assert "token-2" not in repr(vars(auth))


def test_a_late_401_for_an_older_token_keeps_the_newer_one() -> None:
    endpoint = _Endpoint()
    auth = OAuthClientCredentials(CLIENT_ID, _pem(_EC), issuer=ISSUER)
    with _client(auth, endpoint) as client:
        client.get("https://api.example.com/a")
    late = auth.sync_auth_flow(httpx.Request("GET", "https://api.example.com/a"))
    request = next(late)
    with _client(auth, lambda _: httpx.Response(401)) as refused:
        refused.get("https://api.example.com/a")
    with _client(auth, endpoint) as client:
        client.get("https://api.example.com/a")

    with pytest.raises(StopIteration):
        late.send(httpx.Response(401, request=request))

    assert len(endpoint.forms) == 2
    assert not auth._stale()


def test_refuses_an_issuer_and_an_api_url_that_would_send_a_token_in_clear_text() -> None:
    with pytest.raises(ValueError, match="https"):
        OAuthClientCredentials(CLIENT_ID, _pem(_EC), issuer="http://auth.example.com")
    with pytest.raises(ValueError, match="https"):
        OAuthClientCredentials(CLIENT_ID, _pem(_EC), issuer="ftp://localhost")
    local = OAuthClientCredentials(CLIENT_ID, _pem(_EC), issuer="http://127.0.0.1:8080")
    with pytest.raises(ValueError, match="https"):
        BrowserUse(auth=local, base_url="http://api.example.com/api/v4")
    BrowserUse(auth=local, base_url="http://localhost:8000/api/v4").close()


def test_refuses_a_key_that_no_permitted_algorithm_can_use() -> None:
    with pytest.raises(ValueError, match="EC P-256"):
        OAuthClientCredentials(CLIENT_ID, _pem(ec.generate_private_key(ec.SECP384R1())))


@pytest.mark.parametrize("asynchronous", [False, True], ids=["sync", "async"])
def test_v4_client_sends_the_access_token_and_no_api_key(
    asynchronous: bool, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("BROWSER_USE_API_KEY", "bu_env_key")
    endpoint = _Endpoint()
    transport = httpx.MockTransport(endpoint)
    real_client, real_async_client = httpx.Client, httpx.AsyncClient
    monkeypatch.setattr(httpx, "Client", lambda **kwargs: real_client(transport=transport, **kwargs))
    monkeypatch.setattr(httpx, "AsyncClient", lambda **kwargs: real_async_client(transport=transport, **kwargs))
    auth = OAuthClientCredentials(CLIENT_ID, _pem(_EC), issuer=ISSUER)

    if asynchronous:

        async def run() -> None:
            async with AsyncBrowserUse(auth=auth, base_url="https://api.example.com/api/v4") as client:
                await client.browsers.list()

        asyncio.run(run())
    else:
        with BrowserUse(auth=auth, base_url="https://api.example.com/api/v4") as client:
            client.browsers.list()

    headers = endpoint.api_headers[0]
    assert headers["Authorization"] == "Bearer token-1"
    assert "X-Browser-Use-API-Key" not in headers
