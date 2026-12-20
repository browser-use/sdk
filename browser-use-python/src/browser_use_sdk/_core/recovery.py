from __future__ import annotations

# Examples only inspect public documentation. No request body or credential is interpolated.
_GUIDES = {
    "401": (
        "authentication_failed",
        "Check the credential region, expiration and API version. Test with a read-only list request.",
        "https://docs.browser-use.com/cloud/guides/credentials",
        "curl -fsSL https://docs.browser-use.com/cloud/guides/credentials.md | sed -n '/^## Check that it works/,+14p'",
    ),
    "403": (
        "access_denied",
        "Review the required scope, project and IP policy. Preserve access restrictions.",
        "https://docs.browser-use.com/cloud/guides/credentials",
        "curl -fsSL https://docs.browser-use.com/cloud/guides/credentials.md | sed -n '/^## Own and project access/,+14p'",
    ),
    "credential_not_supported": (
        "credential_not_supported",
        "Use the v4 endpoint with the same credential and region.",
        "https://docs.browser-use.com/cloud/guides/credentials",
        "curl -fsSL https://docs.browser-use.com/cloud/guides/credentials.md | sed -n '/^## Where a restricted credential does not work/,+14p'",
    ),
    "402": (
        "payment_required",
        "Inspect the payment reason and check available credits and spend limits before submitting new work.",
        "https://docs.browser-use.com/cloud/guides/billing",
        "curl -fsSL https://docs.browser-use.com/cloud/guides/billing.md | sed -n '/^## Out of credits/,+14p'",
    ),
    "api_key_monthly_spend_limit_reached": (
        "api_key_monthly_spend_limit_reached",
        "Pause new work until the cap resets or the project owner revises it.",
        "https://docs.browser-use.com/cloud/guides/billing",
        "curl -fsSL https://docs.browser-use.com/cloud/guides/billing.md | sed -n '/^## API key monthly spending caps/,+14p'",
    ),
    "429": (
        "rate_or_concurrency_limit",
        "Reduce parallel requests and honor Retry-After. Check whether a write succeeded before replaying it.",
        "https://docs.browser-use.com/cloud/guides/concurrency",
        "curl -fsSL https://docs.browser-use.com/cloud/guides/concurrency.md | sed -n '/^## Batch pattern/,+14p'",
    ),
    "404": (
        "resource_not_found",
        "Verify the resource ID, region and project before creating a replacement.",
        "https://docs.browser-use.com/cloud/guides/credentials",
        "curl -fsSL https://docs.browser-use.com/cloud/guides/credentials.md | sed -n '/^## Check that it works/,+14p'",
    ),
    "409": (
        "state_conflict",
        "Read the current resource state and reconcile it before attempting another write.",
        "https://docs.browser-use.com/cloud/quickstart",
        "curl -fsSL https://docs.browser-use.com/cloud/quickstart.md | sed -n '/^## Next steps/,+14p'",
    ),
    "400": (
        "bad_request",
        "Compare the request with the schema for the target API version.",
        "https://docs.browser-use.com/cloud/openapi/v4.json",
        "curl -fsSL https://docs.browser-use.com/cloud/openapi/v4.json | python3 -c 'import json, sys; print(*json.load(sys.stdin)[\"paths\"], sep=chr(10))'",
    ),
    "422": (
        "validation_failed",
        "Correct the fields named in detail using the schema for the target API version.",
        "https://docs.browser-use.com/cloud/openapi/v4.json",
        "curl -fsSL https://docs.browser-use.com/cloud/openapi/v4.json | python3 -c 'import json, sys; print(*json.load(sys.stdin)[\"paths\"], sep=chr(10))'",
    ),
    "5xx": (
        "server_error",
        "Check whether the operation completed. Back off safe reads and avoid blind write retries.",
        "https://docs.browser-use.com/cloud/guides/concurrency",
        "curl -fsSL https://docs.browser-use.com/cloud/guides/concurrency.md | sed -n '/^## Request rate limits/,+14p'",
    ),
    "other": (
        "http_error",
        "Check the status, endpoint version and request parameters before retrying.",
        "https://docs.browser-use.com/cloud/quickstart",
        "curl -fsSL https://docs.browser-use.com/cloud/quickstart.md | sed -n '/^## Next steps/,+14p'",
    ),
}


def recovery(status: int, code: str | None) -> dict[str, str]:
    key = code if code in ("credential_not_supported", "api_key_monthly_spend_limit_reached") else str(status)
    cause, fix, docs, example = _GUIDES.get(key, _GUIDES["5xx" if 500 <= status < 600 else "other"])
    return {"cause": cause, "fix": fix, "docs": docs, "example": example}
