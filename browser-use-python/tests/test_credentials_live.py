"""The browser flow with each credential kind against a local Go stack: CREDENTIAL_HARNESS_ENV=<env.json> uv run --with websockets pytest tests/test_credentials_live.py -m live."""

from __future__ import annotations

import json
import os
import ssl
import uuid
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from browser_use_sdk.v4 import BrowserConnection, BrowserUse, OAuthClientCredentials

_ENV_PATH = os.environ.get("CREDENTIAL_HARNESS_ENV", "")

pytestmark = [
    pytest.mark.live,
    pytest.mark.skipif(not _ENV_PATH, reason="CREDENTIAL_HARNESS_ENV is not set"),
]

KINDS = ["keyOfToday", "unrestrictedKey", "restrictedKey", "oauthClient"]
RESTRICTED = {"restrictedKey", "oauthClient"}


@pytest.fixture(scope="module")
def env() -> dict[str, Any]:
    return json.loads(Path(_ENV_PATH).read_text())


@pytest.fixture(params=KINDS)
def kind(request: pytest.FixtureRequest) -> str:
    return request.param


@pytest.fixture
def client(env: dict[str, Any], kind: str) -> Iterator[BrowserUse]:
    if kind == "oauthClient":
        auth = OAuthClientCredentials(
            env["oauthClientId"], Path(env["oauthClientPrivateKeyPem"]).read_text(), issuer=env["issuer"]
        )
        sdk = BrowserUse(auth=auth, base_url=env["apiBaseUrl"])
    else:
        sdk = BrowserUse(env[kind], base_url=env["apiBaseUrl"])
    with sdk:
        yield sdk


def _browser_version(env: dict[str, Any], connection: BrowserConnection) -> str:
    """Open one CDP connection with the URL and the headers of the SDK, and ask for the browser version."""
    from websockets.sync.client import connect

    context = ssl.create_default_context(cafile=env["caCertPem"])
    with connect(connection.url, additional_headers=connection.headers, ssl=context) as socket:
        socket.send(json.dumps({"id": 1, "method": "Browser.getVersion"}))
        return json.loads(socket.recv())["result"]["product"]


def test_create_connect_with_a_ticket_and_stop(env: dict[str, Any], client: BrowserUse, kind: str) -> None:
    pytest.importorskip("websockets")
    from websockets.exceptions import InvalidStatus

    key = str(uuid.uuid4())
    browser = client.browsers.create(idempotency_key=key)
    try:
        if kind in RESTRICTED:
            assert browser.cdp_url is None and browser.live_url is None, "a restricted credential gets no bearer URL"
            assert browser.cdp_base_url
            assert client.browsers.create(idempotency_key=key).id == browser.id, "a repeat returns the first browser"
        else:
            assert browser.cdp_url, "a key of today keeps its cdpUrl"

        connection = client.browsers.connect(browser.id)
        assert connection.url.startswith("wss://") and "token" not in connection.url
        assert _browser_version(env, connection)

        if kind in RESTRICTED:
            with pytest.raises(InvalidStatus) as refused:
                _browser_version(env, connection)
            # The Glut edge answers 403 upgrade_limit, and the edge of the local stack can answer 401.
            assert refused.value.response.status_code in (401, 403), "a ticket opens exactly 1 connection"
    finally:
        stopped = client.browsers.stop(browser.id)
    assert stopped.status.value == "stopped"
