# Check of sdk pull request 499 (head d7cdc31) against cloud main (f1b11d2)

One full pass. Review only, no fix. 0 high, 4 medium, 17 low, 1 text.

Docs paths are under `sdk/docs/cloud/`. Code paths are under `cloud/`; `api/` means `backend/go/internal/api/`, `fe/` means `frontend/src/components/settings/`.

## Medium

### M1. A key that you remove from the `jwks_uri` does not always end
- Docs: `guides/oauth-client-credentials.mdx:261` "Remove a key from your `jwks_uri`: we end the key at our next successful read".
- Code: `api/oauth_clients.go:117-118` refuses a document with 0 keys or more than 2 keys. `api/oauth_clients.go:547-550` handles that refusal as a failed read, which ends no key.
- Test: `api/oauth_test.go:989-991` "reload with an empty document ... want 502 and the old key live".
- Effect: a client with 1 key that publishes `{"keys":[]}` keeps the key live. A key ends only when the new document still holds 1 or 2 valid keys.
- Fix: say that the document must still hold 1 or 2 keys, and that the dashboard removes the last key.

### M2. The dashboard has no passkey approval
- Docs: `guides/restricted-api-keys.mdx:342-343` "Approve them with the key itself (`passkeys:update`) or in the dashboard."
- Code: no file under `frontend/src` contains "passkey". The routes exist only in the backend (`api/operations.go:110-111`).

### M3. `project` access can change a profile of another restricted credential
- Docs: `guides/credentials.mdx:50-53` "it can list, read, stop, cancel, and delete. It cannot take it over".
- Code: `api/http_profiles.go:121` uses `Reach: c.Reach(false)` for each profile operation, also `update_profile`. `api/credential_keys.go:102` gives `Mode: "all"` for `project` access. `api/http_profiles.go:219-226` then writes `name` and `userId`.
- The rule in `api/credential_runs.go:21` says each write except delete, cancel, and share change is a takeover. So the backend can be the wrong side. Fix one of the two.

### M4. Two unchanged pages still use "restricted API key" for a key with scopes
- Docs: `guides/troubleshooting.mdx:32-47` (section "Restricted API keys", Read and Write for each resource, wallet endpoints need Read on `runs`) and `guides/integrations.mdx:56-58`.
- Code: `fe/credentials/text.ts:22-25` "Limit this key ... The key becomes a restricted credential. It works on API v4 only." The key form now has one checkbox for each permission (`api/permissions.go:20-124`), and the wallet routes need `wallets:read` and `link:read` (`api/permissions.go:222-225`).
- The pull request fixed the same text in `browser/proxy-endpoint.mdx` but not in these 2 pages.

## Low

### OAuth page (`guides/oauth-client-credentials.mdx`)
- L1, line 142-143: "Any OAuth 2.0 library that supports both works". The code refuses `typ: JWT` (`api/oauth_token.go:401`) and an `aud` that is the token endpoint URL (`api/oauth_token.go:488`, test `api/oauth_test.go:441`).
- L2, line 252: `503` "We are busy". The load limit answers `429 slow_down` (`api/oauth_token.go:532,546`). `503` is an internal failure or a failed `jwks_uri` read (`:307-313`, `:470`).
- L3, line 261: "for an immediate read". A reload within 1 minute of the last read answers `429` (`api/oauth_clients.go:503-504`).
- L4, line 249: the list of `invalid_client` causes omits: `Authorization` header or `client_secret` present (`api/oauth_token.go:386-387`), wrong `client_assertion_type` (`:392-393`), `client_id` field that differs from `iss` (`:410`), `exp` or `iat` more than 60 s ahead (`:492-497`), `jti` above 255 characters (`:498`). PS256 keys under 2048 bits are refused (`api/oauth_clients.go:82`).
- L5, line 260: "within seconds". Normal is about 2 s, the bound is 32 s (`api/credential_state.go:26-28`).
- L6, line 269 and `guides/credentials.mdx:97`: the `401` check is on the key that signed the token (`api/http_api_schedules.go:375`), and a pause-only change and a delete skip it (`:309-310`).

### Restricted keys page (`guides/restricted-api-keys.mdx`)
- L7, line 249-250: `ttlSeconds` 60 to 3600, default 900, and `mode` are not in the code. `api/live_view.go:66-76` never reads the body.
- L8, line 220-221: "each request for a link answers `409`". An unknown browser answers `404 browser_not_found` (`api/live_view.go:72-73`).
- L9, line 80-81: "The time limit is only for connecting". A ticket with `closeConnectionsOnExpiry: true` closes at `ttlSeconds` (`api/browser_token_mint.go:91-108, 323`). "the policy of the key changes" is true only for permissions, access, and IP ranges (`backend/go/internal/migrationcontrol/shared_oauth_client.sql:97-100`), not for the 2 limits.
- L10, line 273-274: "No ready set of a restricted key holds it". True in the create form (`fe/CreateAPIKeyDialog.tsx:739`, `fullSet={false}`). The dialog "Edit restrictions" (`fe/credentials/dialogs.tsx:318`) and the OAuth client form (`fe/credentials/OAuthClients.tsx:584`) show the set **Full access**, which holds `shares:create`.

### Overview and API keys pages
- L11, `guides/credentials.mdx:100`: `credential_not_supported` also comes with `409` on `POST /browsers` while the derived token flag is off (`api/http_browsers_create.go:401-402`). It also comes with `403` on API v4 for `warmSessionId` (`api/permissions.go:455-456`) and for an `own` credential on the default Link connection (`api/http_link.go:93-94`), where "Use API v4" does not help.
- L12, `guides/credentials.mdx:46-47`: `DELETE /profiles/{id}` of a profile of another credential answers `204` and deletes nothing, not `404` (`api/http_profiles.go:189-191`).
- L13, `guides/credentials.mdx:99`: the token endpoint answers `403` with `error: access_denied`, not the code `ip_not_allowed` (`api/oauth_token.go:502`). The OAuth page is correct.
- L14, `guides/api-keys.mdx:32`: a key with a life of 14 days or less gets no 14-day email, and one of 3 days or less gets none (`api/accountkeydb/accountkeyquery/keys.sql.go:207`). The form offers 1 hour, 1 day, 7 days (`fe/CreateAPIKeyDialog.tsx:80-84`).
- L15, `guides/api-keys.mdx:41-55`: a CLI login key cannot rotate (`api/key_lifecycle.go:136-137`), and a credential rotates at most 5 times each hour (`:30, 195-196`).

### Audit page (`guides/audit-log.mdx`)
- L16, line 20: `access.denied` is also written for a refused start of a scheduled or queued run, which is no `404` (`backend/go/internal/stack/factory.go:353`), and with no row check above 100 answers each minute (`api/audit.go:463-465`).
- L17, lines 24 and 28: `share.read` is grouped by address and minute, and `share.read.summary` exists (`api/audit.go:657-674`, `fe/credentials/text.ts:247`). Line 39: the dashboard opens on the last 24 hours, and 30 days is the longest choice (`fe/credentials/AuditLog.tsx:31-36, 79-80`). Line 41: the order is commit order, not event time (`api/audit_read.go:79, 97`). Lines 17 and 30: only `GET /sessions/{id}`, `GET /browsers/{id}`, and `GET /runs/{id}/status` are grouped, per key and network (`api/request_rate.go:209-213`, `api/audit.go:725`).

## Text
- T1: the docs write "Settings → API keys". The label is "API Keys" (`frontend/src/components/settings/settings-navigation.tsx:17`).

## Checked and correct
- The corrections of d7cdc31: revoke labels and effects, schedule turn-off of an unrestricted key, the `422` Link row, the `401` schedule row, the token endpoint error table, the webhook limits and signature, `.summary` types, the **Sensitive** list, the label "Access from before the new permissions", network policy and extension rules.
- `guides/permissions.mdx`: each permission name and each endpoint against the route table of the backend (printed with a temporary Go test, then removed). The 4 ready sets, the 5 groups, the older version levels, the scope translations, the 2 routes with more permissions, and the `403` texts all match.
- SDK names of each sample against `browser-use-python/src/browser_use_sdk` and `browser-use-node/src` on the branch: `browsers.create/stop/connect/connect_over_cdp/live_link`, `idempotency_key`, `sessions.list`, `create_share`, `workspaces.list`, `OAuthClientCredentials`, `auth`, `base_url`, `issuer`, `CredentialNotSupportedError`, the model fields, the `oauth` extra, and the 60 second refresh.
- The raw HTTP OAuth example passes each check of the token endpoint code.
- `docs.json` parses, and each new link and anchor exists.

## Not provable from these 2 repositories
- The hosts `https://auth.browser-use.com` and `https://auth.eu.browser-use.com`: the issuer comes from `OAUTH_ISSUER` (`backend/go/internal/stack/factory.go:949`), set in the infra repository. The SDK default is `https://auth.browser-use.com`.
- The answers of the CDP edge, the proxy network (`407 key_not_allowed`), and the CLI login.
- The rollback section of `guides/credentials.mdx:108-119`.
- 400 days for the daily files (S3 lifecycle), and the iOS app.
