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

## Search, readers and agents

Every change should help a person find the right product and help an agent finish the task correctly. Give each search intent one primary page. Link to it from related guides. When two products need a quickstart, name the product and outcome in the search title and description. Keep useful versioned references and old links working. Avoid extra pages for keyword variations or different facts for crawlers.

Before merging, run these checks from the repository root.

- Run `python3 scripts/test_docs_seo.py` and `python3 scripts/check_docs_seo.py`. The docs pull request job runs both offline. Fix missing routes, broken internal links, redirect loops and other technical errors.
- Review repeated metadata, similar prose and competing guide titles. Similarity compares five-word sequences outside code and shared imports. It flags identical prose or at least 40 shared sequences covering 75% of the shorter guide. Matching normalized titles or at least four shared topic words covering half the combined vocabulary suggest overlapping intent. These are review prompts. Check what each reader wants to accomplish before consolidating pages.
- Check the human layout on phone and desktop in both themes. Keep the first working example easy to find. For agent-facing changes compare matched cold tasks on the same model and environment. Record verified output, cleanup, retries, time to success, calls, total tokens and repeated context. Separate installation time, simulated runs and real hosted trials. Preserve edge cases, authentication guidance, feedback and full references.

After Mintlify publishes, run `python3 scripts/check_docs_seo.py --live` against the matching main checkout. The same check runs Mondays and on manual runs of `docs-llms-full` on main. It verifies the sitemap, robots, one self-canonical HTML page per public route, Markdown noindex headers, excluded HTML, internal links and redirects. Each wildcard gets one sample. External destinations are compared by URL only. Check fragment warnings in the rendered page.

A passing check establishes technical eligibility. For actual search outcomes, compare the same queries and landing pages over matched weekdays in Search Console when available. Keep impressions, clicks and CTR separate from referral sessions, code copies and dashboard visits. Record missing data explicitly.

## Phone layout

Mintlify switches to its phone layout below 1024px. `style.css` ("Phone layout") moves the menu button into the top row, sizes text and code, and wraps shell commands. `layout.js` adds what CSS cannot: the product switch, closed groups and links in the menu, a native select that drives the tabs of a `CodeGroup`, and better places to wrap long names in tables. Mintlify's own `dropdown` option lists languages, so four tabs in shell all read "shellscript". Both files rely on Mintlify's markup (`#mobile-nav`, `#navbar`, `.code-group`). If that changes, the menu and tabs still work without them. Check a phone after a Mintlify update.

Write a page for people in this order: numbered steps in `<div className="bu-steps">` with the shortest working code, then special cases in `<Accordion>` rows. Closed rows stay in the served HTML. Give a row the `id` of the heading it replaces, so old links still open it.

## Start page game

A click on the browser window on the start page opens a small game. The code is `scripts/captcha-run.js`, the same file as on the website. After a change, run `python3 scripts/build_game.py`. It writes `docs/game/captcha-run.json`, because Mintlify would load a `.js` file on every page. `layout.js` fetches it when the start page is idle. `mint dev` does not serve JSON files, so try the game on the preview.

## Validation

For each docs change, ask Gemini for a visual critique of the current pages before editing and of the rendered Mintlify preview before signoff. Include desktop and phone screenshots with no private data. Check the first screen, navigation, diagram accuracy and setup friction. Record the findings and fixes, and run the copyable examples from a clean setup. A passing build is not visual review.

If a required local service such as the Go credential stack is unavailable, name the unrun examples, the missing dependency and the checks actually performed in the PR. Do not report an integration pass for a fixture or a static check.

Run `npx mint validate` and `npx mint broken-links` from this directory. Run `python3 scripts/check_webhook_example.py` from the repository root for the webhook verifier's production-signer fixtures and malformed-input checks.
