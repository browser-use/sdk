import json
import pytest

from browser_use_sdk import APIKeySpendLimitError, BrowserUseError, CredentialNotSupportedError


@pytest.mark.parametrize("status,cause", [
    (401, "authentication_failed"), (402, "payment_required"), (403, "access_denied"),
    (404, "resource_not_found"), (409, "state_conflict"), (429, "rate_or_concurrency_limit"),
    (422, "validation_failed"), (400, "bad_request"), (503, "server_error"), (418, "http_error"),
])
def test_recovery(status: int, cause: str) -> None:
    err = BrowserUseError(status, "private", {"detail": "private"}, 10)
    assert err.recovery["cause"] == cause
    assert err.recovery["docs"].startswith("https://docs.browser-use.com/")
    assert err.recovery["example"].startswith("curl -fsSL https://docs.browser-use.com/")
    assert err.retry_after == 10
    assert err.detail == {"detail": "private"}
    assert "private" not in json.dumps(err.recovery)


def test_special_codes() -> None:
    code = "api_key_monthly_spend_limit_reached"
    err = APIKeySpendLimitError(402, "private", code=code, cap=1, spent=1)
    assert err.recovery["cause"] == code
    assert CredentialNotSupportedError(403, "private").recovery["cause"] == "credential_not_supported"


@pytest.mark.parametrize("status", [400, 422])
def test_request_guide_lists_all_api_versions(status: int) -> None:
    guide = BrowserUseError(status, "bad request").recovery
    assert guide["docs"] == "https://docs.browser-use.com/llms.txt"
    assert guide["docs"] in guide["example"]


@pytest.mark.parametrize("status,path", [
    (404, "faq"), (409, "faq"), (418, "faq"), (503, "guides/concurrency"),
])
def test_recovery_links_to_the_error_guide(status: int, path: str) -> None:
    guide = BrowserUseError(status, "request failed").recovery
    assert guide["docs"] == f"https://docs.browser-use.com/cloud/{path}#errors"
    assert f"/cloud/{path}.md" in guide["example"]
    assert "/^## Errors/" in guide["example"]
