# Round 3: https://github.com/browser-use/sdk/pull/498

I found 2 medium issues and no high issue at cbb051e.
I checked only 5eca499..cbb051e and the requested security cases.
The accepted list from round 2 remains outside these findings.

## Medium: A delayed 401 clears a newer valid token

Locations:

- `browser-use-node/src/core/http.ts:243`
- `browser-use-node/src/core/oauth.ts:48`
- `browser-use-python/src/browser_use_sdk/_core/oauth.py:148`
- `browser-use-python/src/browser_use_sdk/_core/oauth.py:166`

The new reset clears the current cache without identifying the token that the failed request used.

Concrete failing sequence:

1. Requests A and B send cached token 1.
2. Request A returns 401 and clears token 1.
3. Request C gets token 2 and succeeds with it.
4. Request B then returns a delayed 401 for token 1.
5. The reset clears valid token 2.
6. Request D mints token 3 instead of using token 2.

Local mock tests reproduce this sequence in both SDKs.
They coordinate responses through events and promises, without fixed sleeps.
Each test sends exactly 4 API requests, so neither SDK replays the failed request.
Each test records 3 token requests instead of 2.

A larger group of old requests can repeatedly clear each new token.
This increases token requests during concurrent traffic and can reach the issuer's token limits.
The Go backend enforces client and project token limits in `backend/go/internal/api/oauth_token.go:537`.

Pass the rejected token or its generation into invalidation.
Clear the cache only when it still contains that token.
Apply the same comparison in both Python auth flows.

## Medium: Python auth state exposes its cached access token through vars

Location: `browser-use-python/src/browser_use_sdk/_core/oauth.py:134`.

The new TypeScript private fields hide secrets during inspection.
Python still stores its access token as a plain string in the public auth object's instance dictionary.

Concrete failing case after a successful authenticated request:

```python
print(vars(auth))
```

The output contains `'_token': '<the cached access token>'`.
A debug logger that formats this dictionary therefore writes a bearer token to the log.
The local mock test confirms this with a synthetic token marker.
This finding addresses the explicit `vars` case in the round 3 brief.
It does not concern a caller deliberately exporting the signing key.

Use a secret value with a redacted representation for cached Python token storage.
Extract the string only when constructing the authorization header.

## Verification

- TypeScript build succeeds.
- TypeScript tests: 303 pass, 4 skip; type checks report no errors.
- Python tests: 312 pass, 26 deselect.
- Deep TypeScript inspection, including `showHidden`, exposes no tested key or cached token.
- TypeScript JSON serialization exposes no tested key or cached token.
- Python auth repr and BrowserConnection repr omit the tested secrets.
- Default httpx/httpcore debug logs omit the tested token.
- Python auth pickling fails rather than serializing the signing key.
- Explicit BrowserConnection model dumps and pickle retain the ticket values, as credential exports do.
- Both SDKs preserve API-key client construction with an external HTTP base URL.
- Both SDKs permit HTTP OAuth URLs for localhost, 127.0.0.1, and ::1.
- Both SDKs reject tested external HTTP OAuth URLs.
- Both token errors preserve integer Retry-After as 17 in the local test.
- The local proof scripts use synthetic credentials and mock transports only.

This is review pass 3 overall and the first pass over this new change.
The pass finds no additional low issue.
The new concurrency and inspection cases still need fixes.
I made no source change, push, merge, or publication.
