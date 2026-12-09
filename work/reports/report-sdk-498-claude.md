# Check of sdk pull request 498 (head 8270197), claude check agent

One full pass. Result: 0 high, 2 medium, 13 low.

Checks that ran:
- Node: build, `tsc --noEmit`, 300 tests pass, 4 skipped.
- Python: 310 tests pass, 26 skipped. `pyright` gives 11 errors on the branch and 6 on main.
- TypeScript compatibility: a generated file assigns each exported type, each method argument list, each method result, and each property of each `V2Types`, `V3Types`, `V4Types` schema of npm 3.12.1 to the branch build, in both directions.
- Python compatibility: a dump of each module, class, model field, enum member, and method signature of PyPI 3.12.1 against the branch.
- Backend: `oauth_token.go`, `browser_token_mint.go`, `http_browser_tokens.go`, `http_browsers_create.go`, `live_view.go`, `credential_keys.go`, `http_server.go` of cloud at 6591ec1.

## Medium

M1. TypeScript: the exported `RunCreateRequest` still has the 3 known breaks.
- File: `browser-use-node/src/v4.ts:64` (`export type RunCreateRequest = S["RunCreateRequest"]`).
- Commit 8270197 fixed `RunCreateBody`, `RunModel`, `RunBrowserSettings`, `RunJudgeSettings`, but not this name.
- Failing case, each line compiles with 3.12.1 and fails on the branch for a value of type `RunCreateRequest`:
  - `model: "deepseek-v4-flash-vision"` (TS2322).
  - `judge: { context: "x" }` (`model` and `modelParams` are required).
  - `browserSettings` with no `solveCaptchas`.
- The same 3 breaks, and `SessionShareInfo.shareUrl` / `shareToken` optional, stay in `V4Types["schemas"][...]`.

M2. Python: `QueueMessageRequest(text="hi", interrupt=True)` runs, but a type checker refuses it.
- File: `browser-use-python/src/browser_use_sdk/v4/resources/sessions.py:23`.
- The class is a `RootModel` subclass with `__getattr__`, so pyright knows only the parameter `root`.
- Evidence: `pyright` reports 5 new errors at `tests/test_v4.py:671` and `:673` ("Argument missing for parameter root", "No parameter named text"). Main has 6 errors, the branch has 11, so `task check` is worse.
- A user with pyright or mypy in CI gets the same errors for 3.12.1 code. Reads such as `message.text` also fail the type check.

## Low: compatibility with 3.12.1

L1. Python `QueueMessageRequest` runtime differences (same file, line 23).
- `m.text = "new"` raised nothing in 3.12.1; the branch raises `ValueError: "QueueMessageRequest" object has no field "text"`.
- `m.model_dump()` has the new key `confirm_input_id`. `model_fields` is `['root']`. `dict(m)` is `{'root': ...}`.
- `browser_use_sdk.generated.v4.models.QueueMessageRequest` has no `text` attribute.

L2. TypeScript response types got required fields, so a typed mock of 3.12.1 fails to compile.
- `QueuedMessage.needsConfirmation` (`src/v4.ts:109`). The Go backend always sends it (`http_session_inputs.go:54`), so runtime is safe. Python `QueuedMessage.needs_confirmation` is also required.
- `V4Types["schemas"]["APIKeySpendLimitError"].reason` and `InsufficientCreditsError.reason`.

L3. Removed names.
- TypeScript: `V4Types["schemas"]["AgentCardWalletListResponse"]` and `["AgentCardWalletSummary"]`.
- Python: `AgentCardWalletListResponse`, `AgentCardWalletSummary`, `AttachedFileIds1` in `browser_use_sdk.generated.v4.models`. An import of them raises `ImportError`. No name left `browser_use_sdk.v4`.

L4. Changed error text of the v4 client with no key.
- `browser-use-node/src/v4/client.ts:39`, `browser-use-python/.../v4/client.py:39` and `:88`.
- 3.12.1: "No API key provided. Pass apiKey or set BROWSER_USE_API_KEY." Branch: "No credentials provided. Pass apiKey or auth, or set BROWSER_USE_API_KEY."

L5. Dependencies.
- npm: `zod` floor moved from `^4.4.3` to `^4.6.6` (`browser-use-node/package.json:106`). A project that pins zod 4.4 or 4.5 gets a second zod copy.
- PyPI: new hard dependency floor `certifi>=2026.10.18` (`pyproject.toml:17`), and extras `aiohttp==3.14.4`, `urllib3==2.8.0`.
- The new `cryptography` dependency is only in the extras `oauth` and `dev`.

L6. Python `SessionShareInfo.share_url` and `share_token` are now `str | None`. Runtime is the same for an unrestricted key; a type checker reports `info.share_url.startswith(...)`.

L7. A GET that gets a 503 now reads the JSON body before the retry (`src/core/http.ts:190`, `_core/http.py:46`). Retries stay the same unless the body has `credential_not_supported`. No break found.

## Low: OAuth, tickets, live links

L8. The token request has no retry, and its error has no `retryAfter`.
- `src/core/oauth.ts:65`, `_core/oauth.py:120`.
- The token endpoint answers 429 `slow_down` and 503 `temporarily_unavailable` with `Retry-After` (`oauth_token.go:273`, `:295`, `:312`).
- Verified: a 503 with `Retry-After: 1` fails the API call after 1 token request, with `retryAfter` undefined.

L9. A malformed 200 token answer puts the access token in the error detail.
- Same lines. Verified: the answer `{access_token: "SECRET-TOKEN"}` with no `expires_in` gives `BrowserUseError.detail = {"access_token":"SECRET-TOKEN",...}`.
- The Go endpoint always sends `expires_in`, so only a proxy or another issuer triggers it.

L10. `CredentialNotSupportedError` gives wrong advice for a v4 refusal.
- `src/core/errors.ts:43`, `_core/errors.py:62`.
- The backend uses the code also on v4 with 403 and 409 (`credential_keys.go:147`, `permissions.go:456`, `http_link.go:94`, `http_browsers_create.go:402`).
- Verified: `browsers.create` on v4 with 409 gives "This API surface does not accept ... Call API v4, or use an unrestricted API key. (Browsers of a restricted credential are not available yet)".

L11. `browsers.liveLink` / `live_link` cannot succeed today.
- `src/v4/resources/browsers.ts:104`, `browsers.py:220` and `:387`.
- `live_view.go:67` (`liveLinkRoute`) answers 409 `live_view_not_available` for each call. The answer shape `liveUrl` has no backend source, and the route is not in `snapshots/v4.json`.

L12. The two SDKs differ: TypeScript `privateKey` takes PEM or a JWK object, Python `private_key` takes only PEM. Python `auth` takes only `OAuthClientCredentials`; TypeScript takes each `TokenProvider`.

L13. POST 503 answers that ask for a repeat get no retry: `credential_policy_changed` on browser create and "token service is not available" on `access-tokens`, both with `Retry-After: 1`. This follows the CLAUDE.md retry rule, so it is a note.

L14. `snapshots/v4.json:3082` has the new operation `create_browser_session_file` (`POST /browsers/{session_id}/files`) with no SDK method. CLAUDE.md says each endpoint maps to an SDK method.

L15. Test gaps: no test covers a failed token request followed by a good one, or a token answer with a life below 60 seconds.

## Confirmed correct

- Assertion: `typ`, `iss`, `sub`, `aud` = issuer, `exp` = 30 s, `jti`, ES256 / EdDSA / PS256 all match `oauth_token.go:395-515`.
- Ticket: `ttlSeconds`, `allowedCidrs`, `token`, `cdpBaseUrl`, `expiresAt`, status 201, and no `Idempotency-Key` on the mint match `browser_token_mint.go`.
- `Idempotency-Key` on browser create: the backend reads it only for a restricted credential (`http_browsers_create.go:404`).
- `code` is at the top level of the error body (`http_server.go:88`), as both SDKs read it.
- With `auth`, no SDK sends `X-Browser-Use-API-Key`, and redirects are not followed.
- No export of `browser-use-sdk`, `/v3`, or `/v4` was removed; each 3.12.1 method call still type-checks; v2 and v3 have no change.
- npm and PyPI have no 3.12.2 or 3.13.0; both packages say 3.13.0.
