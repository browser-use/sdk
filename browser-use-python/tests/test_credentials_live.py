"""The browser flow with each credential kind against a local Go stack: CREDENTIAL_HARNESS_ENV=<env.json> uv run --with websockets pytest tests/test_credentials_live.py -m live."""

from __future__ import annotations

import hashlib
import json
import os
import ssl
import uuid
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import httpx
import pytest

from browser_use_sdk.v4 import BrowserConnection, BrowserUse, BrowserUseError, OAuthClientCredentials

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


def test_upload_form_accepts_the_file(client: BrowserUse) -> None:
    content = b"hello"
    browser = client.browsers.create()
    try:
        form = client.browsers.upload_url(
            browser.id, file_name="hello.txt", content_type="text/plain", size_bytes=len(content)
        )
        assert form.file_name.endswith("_hello.txt"), f"got {form.file_name}, expected a name that ends in _hello.txt"

        upload = httpx.request(form.method, form.url, data=form.fields, files={"file": ("hello.txt", content)})
        assert upload.is_success, f"the form refused the file with {upload.status_code}: {upload.text}"
    finally:
        client.browsers.stop(browser.id)


def test_audit_log_refuses_a_key_with_no_restriction(client: BrowserUse, kind: str) -> None:
    if kind in RESTRICTED:
        pytest.skip("a restricted credential can read the audit log")
    # No wildcard gives the permission audit:read, so a key with no restriction cannot read the audit log.
    with pytest.raises(BrowserUseError) as refused:
        client.audit_events.list()
    assert refused.value.status_code == 403


def test_audit_log_by_cursor_and_the_file_of_a_day(env: dict[str, Any], client: BrowserUse, kind: str) -> None:
    if kind not in RESTRICTED:
        pytest.skip("a key with no restriction cannot read the audit log")
    credential_id = env[f"{kind}CredentialId"]
    # Each of these 2 operations writes its own request event, so a second page exists.
    client.browsers.list()
    client.profiles.list()

    def page(cursor: str | None) -> Any:
        found = client.audit_events.list(credential_id=credential_id, type=["api.request"], limit=1, cursor=cursor)
        assert [(e.credential_id, e.type) for e in found.items] == [(credential_id, "api.request")]
        return found

    first = page(None)
    assert first.has_more
    assert page(first.next_cursor).items[0].id != first.items[0].id, "the cursor continues after the first page"

    file = client.audit_events.export(env["auditExportDay"])
    assert hashlib.sha256(httpx.get(file.url).content).hexdigest() == file.sha256
    with pytest.raises(BrowserUseError) as missing:
        client.audit_events.export("2000-01-01")
    assert missing.value.status_code == 404, "a day with no file answers 404"
