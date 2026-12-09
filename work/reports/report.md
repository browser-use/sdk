# Credential docs: report

## Public now
- Guide: https://docs.browser-use.com/cloud/guides/oauth-setup (sdk pull requests 521 and 522, merged on 2026-12-08).
- The page says at the top that OAuth clients are in early access for selected projects. It uses no Browser Use SDK.
- My run of its script in US production, 2026-12-08 22:21 UTC, client of our project: token 200, list 200, missing permission 403 `insufficient_scope`, browser 201, ticket 201, connect with ticket, no ticket 401, ticket of another address range 403, stop 200, audit log 200.
- Acceptance test: helper task-01a257c7-d468-7164-8740-73fe9e01f1da got only the public link and no connection. Set-up and test passed: all 11 lines, then 403 `access_denied` for an address outside the list, then 401 `invalid_client` after the revoke. It asked 3 times, only for the owner steps. It guessed at 1 place (`$PROOF` in step 4); pull request 522 adds that command.
- The end to end test thread did the dashboard steps with real clicks. Each label of the page is exact.
- Both test clients are revoked.

## Not public: the other guides (sdk pull request 499)
- 499 now holds the commits of 504 (GitHub shows 504 as merged into the branch of 499) and my corrections. Head c077ebf.
- Preview: https://browseruse-0aece648-credentials-docs-preview.mintlify.site/cloud/guides/credentials (draft pull request 519, only for the preview, never merge it).
- Pages: credentials, api-keys, restricted-api-keys, oauth-client-credentials, oauth-setup, permissions, audit-log; small changes in api-v4-overview, proxy-endpoint, proxies, network-policies, troubleshooting, integrations, stripe-link.
- Fact check against cloud main f1b11d2: the permission table has 0 differences to the backend route table (99 rows). 4 read-only checks found no wrong name, host, or limit, and about 15 gaps, which are fixed.
- Samples in US production (run of the end to end test thread, head d7cdc31, 2026-12-08 22:11 to 22:14 UTC): 25 samples, 22 pass, 2 live link samples not run (the route answers 409 until the live view release, and the page says so), 1 fail: the audit export sample, 404, because our project has no daily file yet. The test thread runs it again after 2026-12-09 02:10 UTC.
- The 6 failed samples of the first table: 5 were old text in 499 that 504 corrected; the sixth is the export sample above.
- Check agents (claude and codex): 499 round 1 had 0 high and 4 medium issues, all fixed; the round on d7cdc31..d94bbcc had 0 high and 0 medium. 521 had 0 high and 0 medium. Low issues are fixed, except 8 details below the level of the guides.
- 18 old review threads of cubic on 499 had answers and are resolved. cubic did not review the last commit yet.

## Release order
1. sdk 498 (SDK v4: tickets, OAuth client credentials). It has 10 open review threads and no version change. Merge it first.
2. Release the SDK packages to npm and PyPI. The samples of 499 need `browsers.connect`, `OAuthClientCredentials`, and the extra `browser-use-sdk[oauth]`.
3. sdk 499 (the guides), at the open for all customers. In the same change, remove the early access note of the page oauth-setup. Then close 519.
4. sdk 501 (upload form and audit log methods of the SDK) can follow later. No guide uses its methods.
- sdk 510 does not depend on this release. Its 409 for an extension delete is already live for each project.

## Findings for the backend, not changed
- A credential with `project` access can change a profile of another restricted credential (`http_profiles.go:121`). The guide now says so. Decide whether this is wanted.
- `DELETE /profiles/{id}` for a profile of another credential answers 204 and deletes nothing (`http_profiles.go:189-191`).
- The EU API serves no audit route. The audit page says so.
- The plain dashboard link opens the default project of a person. The guide names `&region_project_id=<project ID>`.
