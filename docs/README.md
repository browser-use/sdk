# Mintlify Docs

The public site is built from this directory on `main`.

## AI exports

Generate both exports after editing navigation, pages or OpenAPI specs. Run `python3 scripts/build_llms_full.py` from the repository root and commit both outputs. CI checks for drift with `--check`.

- `/llms.txt` maps public guides and every operation to Markdown using site-relative paths. Keep labels short and unambiguous in context. New pages inherit their sidebar title or page title. Use `TOPICS` for exceptions. When a tag or summary changes, verify the generated slug against Mintlify.
- `/llms-full.txt` keeps the complete guides in navigation order, Cloud first, including the full human credential reference. The individual credentials Markdown uses a condensed `Visibility` block. Keep its headings, links, examples and constraints in sync with the full version.
- Mintlify adds `markdown.instructions` from `docs.json` to every Markdown response. Put detailed instructions in the guides to keep repeat reads small.

Do not restore `/cloud/llms*.txt` or `/open-source/llms*.txt` as static files. This site uses Mintlify Pro, while static `.txt` asset publishing requires Enterprise. Preview assets can work even though production retains a legacy asset. Page redirects also bypass these static routes. Old scoped URLs still serving historical files require Mintlify-side cleanup; neither a normal deploy nor the manual rebuild on September 9 refreshed them. The supported managed exports avoid this limitation without a plan change.

Bux is retired; its old documentation routes redirect to the current product guide.

After publishing, check the normal public URLs (without relying only on a preview): `/llms.txt`, `/llms-full.txt`, the Bux redirects, and the changed `.md` pages. Mintlify or CDN caches can delay visibility.

## Validation

For each docs change, ask Gemini for a visual critique of the current pages before editing and of the rendered Mintlify preview before signoff. Include desktop and phone screenshots with no private data. Check the first screen, navigation, diagram accuracy and setup friction. Record the findings and fixes, and run the copyable examples from a clean setup. A passing build is not visual review.

If a required local service such as the Go credential stack is unavailable, name the unrun examples, the missing dependency and the checks actually performed in the PR. Do not report an integration pass for a fixture or a static check.

Run `npx mint validate` and `npx mint broken-links` from this directory. Run `python3 scripts/check_webhook_example.py` from the repository root for the webhook verifier's production-signer fixtures and malformed-input checks.
