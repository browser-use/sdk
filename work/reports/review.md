# Review of https://github.com/browser-use/sdk/pull/498

Head: 8270197d0218b7b5a526bc684b4bcc39fca93469.

I found 5 medium issues and 2 low issues.
I found no high issue.
I completed 1 pass against main and published version 3.12.1.
The pass found issues, so this review does not give a clean result.
I made no source change, push, merge, or publication.

## Medium: Public raw request types still break TypeScript compatibility

Locations: `browser-use-node/src/v4.ts:65` and `browser-use-node/src/v4.ts:60`.

`RunCreateRequest` exports the generated schema directly.
The compatibility fixes repair separate helper types but leave this public type unchanged.
Each example below compiles with published version 3.12.1.
Each example fails with this branch.

```ts
import type { RunCreateRequest, V4Types } from 'browser-use-sdk/v4';
const model: RunCreateRequest = {
  task: 'hello', agentmail: false, model: 'deepseek-v4-flash-vision',
};
const judge: RunCreateRequest = {
  task: 'hello', agentmail: false, model: 'gpt-6-luna',
  judge: { context: 'USD' },
};
const browser: RunCreateRequest = {
  task: 'hello', agentmail: false, model: 'gpt-6-luna',
  browserSettings: { proxyCountryCode: 'us' },
};
const wallet: RunCreateRequest = {
  task: 'hello', agentmail: false, model: 'gpt-6-luna',
  agentcardWalletId: null,
};
type WalletSummary = V4Types['schemas']['AgentCardWalletSummary'];
```

The compiler rejects the model, missing judge fields, missing `solveCaptchas`, removed wallet field, and removed wallet schema.
`AgentCardWalletListResponse` also disappears from public `V4Types['schemas']`.
The brief accepts the Python wallet-field removal only.
Public `V4Types` also adds required `reason` fields to both payment-error schemas.
For example, `{detail: 'x'}` no longer satisfies `V4Types['schemas']['APIKeySpendLimitError']`.
Preserve published public shapes through compatibility types.

## Medium: QueuedMessage adds a required field

Locations:

- `browser-use-node/src/generated/v4/types.ts:1828`
- `browser-use-python/src/browser_use_sdk/generated/v4/models.py:834`

This old response succeeds with version 3.12.1:

```python
from browser_use_sdk.v4 import QueuedMessage
QueuedMessage(
    id=1,
    sessionId='00000000-0000-0000-0000-000000000000',
    runId=None,
    mode='queue',
    status='pending',
    text='hello',
    createdAt='2026-12-09T00:00:00Z',
)
```

The branch raises `ValidationError` because `needsConfirmation` has no default.
The equivalent TypeScript `QueuedMessage` object fails with TS2741.
This breaks saved responses, local adapters, and test fixtures.
The brief accepts enum growth but not a new required constructor field.

## Medium: OnePasswordSecretSource property reads no longer compile

Location: `browser-use-node/src/generated/v4/types.ts:1632`.
The public export uses this schema in `browser-use-node/src/v4.ts`.

```ts
import type { OnePasswordSecretSource } from 'browser-use-sdk/v4';
function integration(source: OnePasswordSecretSource): string {
  return source.integrationId;
}
```

Version 3.12.1 compiles this function.
The branch reports TS2322 because `integrationId` now permits `undefined`.
Relax the request input separately from the published exported type.

## Medium: Python QueueMessageRequest rejects existing field assignments

Location: `browser-use-python/src/browser_use_sdk/v4/resources/sessions.py:26`.

```python
from browser_use_sdk.v4 import QueueMessageRequest
message = QueueMessageRequest(text='hello')
message.text = 'updated'
```

Version 3.12.1 accepts the assignment.
The branch raises `ValueError: "QueueMessageRequest" object has no field "text"`.
The wrapper restores reads through `__getattr__`, but it does not restore writes.
Assignments to `interrupt` and `attached_file_ids` fail for the same reason.
The wrapper also changes `model_fields` and `model_fields_set` to describe `root`.
Preserve field mutation and its serialization behavior.

## Medium: Share methods promise strings that the backend omits

Location: `browser-use-node/src/v4/resources/sessions.ts:16`.

The intersection forces `shareUrl` and `shareToken` to be strings for every response.
The backend removes both fields for restricted project access to another credential's share.
Evidence: browser-use/cloud, `backend/go/internal/api/http_session_control.go:148`.

```ts
const share = await restrictedClient.sessions.getShare(sessionId);
if (share) console.log(share.shareUrl.length);
```

TypeScript accepts the code without an undefined check.
The backend omits `shareUrl`, and the property access throws `TypeError`.
The current bot review reports the same issue.
Preserve unrestricted compatibility through an explicit type design that also describes restricted responses correctly.

## Low: Missing-credential error messages change

Locations:

- `browser-use-node/src/v4/client.ts:39`
- `browser-use-python/src/browser_use_sdk/v4/client.py:40`
- `browser-use-python/src/browser_use_sdk/v4/client.py:89`

Without an environment API key, `new BrowserUse()` previously reports:

```text
No API key provided. Pass apiKey or set BROWSER_USE_API_KEY.
```

The branch reports:

```text
No credentials provided. Pass apiKey or auth, or set BROWSER_USE_API_KEY.
```

Python makes the equivalent change with snake_case parameter names.
Existing exact-message checks change behavior.
The exception classes remain `Error` and `ValueError`.
The brief explicitly requests error-message compatibility.

## Low: Python browser-settings serialization adds a default

Location: `browser-use-python/src/browser_use_sdk/generated/v4/models.py:887`.

```python
from browser_use_sdk.v4 import RunBrowserSettings
RunBrowserSettings().model_dump(by_alias=True, exclude_none=True, mode='json')
```

Version 3.12.1 returns `{'proxyCountryCode': 'us'}`.
The branch returns `{'solveCaptchas': True, 'proxyCountryCode': 'us'}`.
Existing model serialization observes a new default field.
The `runs.create` helper excludes an unset `solve_captchas`, so that helper avoids this change.
Direct model serialization still observes it.

## Evidence and limits

- TypeScript build succeeds.
- TypeScript tests: 300 pass, 4 skip; type tests report no errors.
- Python tests: 310 pass, 26 deselect.
- Separate examples reproduce the compatibility failures against downloaded version 3.12.1 and this branch.
- Published Python public import lists retain their names.
- I checked OAuth signatures, audience, form fields, token caching, concurrency, redirects, and error paths.
- I checked ticket names, lifetime bounds, and connection headers against the Go backend.
- I found no verified token disclosure or signature defect.
- This run does not execute live tests; those tests need the local credential stack.
- The current Go live-link route returns 409 `live_view_not_available` after authorization.
- The pull request already documents mock-only live-link coverage.
- The live-link success shape needs verification after the backend implements it.
- Existing review replies accept separate Python sync/async refresh locks and their limited extra token request.
- Existing review replies also accept the browser-upload exclusion and unavailable live-link backend.
- I do not count those accepted limits again.

Dependency changes from published version 3.12.1:

- TypeScript raises the `zod` floor from `^4.4.3` to `^4.6.6`.
- Python adds `certifi>=2026.10.18` and optional OAuth dependency `cryptography>=44.0.1`.
- Python raises x402 pins: `urllib3` from 2.7.0 to 2.8.0, and `aiohttp` from 3.14.3 to 3.14.4.
- Python retains the `httpx` and `pydantic` ranges.
- I found no concrete dependency failure beyond these visible resolution changes.

Both manifests currently show version 3.13.0.
The pull request delegates the next release bump to `task release`.

The last pass checks the full diff, public exports, schema changes, defaults, errors, dependencies, and tests.
Its low issues concern error text and model serialization.
The author must address the verified issues before a clean review pass.
