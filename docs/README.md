# Mintlify Docs

The public site is built from this directory on `main`.

## AI exports

Mintlify generates `/llms.txt` from the documentation and navigation. Site-wide AI guidance lives in `markdown.instructions` in `docs.json`. Put detailed guidance in navigable MDX pages so it appears in both human docs and AI exports.

`/llms-full.txt` is checked in: Mintlify's managed copy returned 404 on Dec 8 2026 (root and `.well-known`) while every page still advertised it in its `Link` header. `scripts/build_llms_full.py` writes `docs/llms-full.txt` from `docs.json` navigation order (Cloud first) and each page's title, description and body. CI (`docs-llms-full`) runs it with `--check`, so a docs change that is not regenerated fails the pull request. After changing any page or `docs.json`, run `python3 scripts/build_llms_full.py` from the repository root and commit the result.

Do not restore `/cloud/llms*.txt` or `/open-source/llms*.txt` as static files. This site uses Mintlify Pro, while static `.txt` asset publishing requires Enterprise. Preview assets can work even though production retains a legacy asset. Page redirects also bypass these static routes. Old scoped URLs still serving historical files require Mintlify-side cleanup; neither a normal deploy nor the manual rebuild on September 9 refreshed them. The supported managed exports avoid this limitation without a plan change.

Bux is retired; its old documentation routes redirect to the current product guide.

After publishing, check the normal public URLs (without relying only on a preview): `/llms.txt`, `/llms-full.txt`, the Bux redirects, and the changed `.md` pages. Mintlify or CDN caches can delay visibility.

## Validation

For each docs change, ask Gemini for a visual critique of the current pages before editing and of the rendered Mintlify preview before signoff. Include desktop and phone screenshots with no private data. Check the first screen, navigation, diagram accuracy and setup friction. Record the findings and fixes, and run the copyable examples from a clean setup. A passing build is not visual review.

If a required local service such as the Go credential stack is unavailable, name the unrun examples, the missing dependency and the checks actually performed in the PR. Do not report an integration pass for a fixture or a static check.

Run `npx mint validate` and `npx mint broken-links` from this directory. Run `python3 scripts/check_webhook_example.py` from the repository root for the webhook verifier's production-signer fixtures and malformed-input checks.
