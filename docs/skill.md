---
name: browser
description: "Use when a task needs a real browser, or when building with Browser Use: the open-source Python library (browser-use), the browser-use CLI for coding agents, stealth cloud browsers for Playwright or Puppeteer over CDP (V4 API, POST /browsers), hosted agent runs (POST /runs), profiles, proxies, secrets, or moving code from browser-use 0.x."
metadata:
  version: "1.1"
---

# Browser Use

Page index: https://docs.browser-use.com/llms.txt. Open the page it names for your topic. Search only if none fits. Add `.md` to a docs URL for Markdown.

## Choose

| You need | Use |
| --- | --- |
| A browser for your own Playwright, Puppeteer or CDP code | [Cloud browser](https://docs.browser-use.com/cloud/browser/quickstart.md): `POST /browsers`, connect to `cdpUrl`, stop it in `finally` |
| A hosted agent, by HTTP or SDK | [Agent API](https://docs.browser-use.com/cloud/agent/quickstart.md): `POST /runs` with a `task`, poll `GET /runs/{id}/status`, then read `GET /runs/{id}` |
| An agent inside a Python app | [Python library](https://docs.browser-use.com/open-source/quickstart.md): `browser-use==1.0.12`, `Agent("task").run_sync()` |
| A browser for Claude Code, Codex or another coding agent | [CLI](https://docs.browser-use.com/open-source/browser-use-cli.md): `uv tool install 'browser-use==1.0.12'`, then `browser-use skill install` |
| To move code from 0.x | [Migration guide](https://docs.browser-use.com/open-source/migrating.md) |

API: `https://api.browser-use.com/api/v4`, header `X-Browser-Use-API-Key: $BROWSER_USE_API_KEY`. The EU has [its own host and keys](https://docs.browser-use.com/cloud/eu-deployment.md). SDKs: `browser-use-sdk` on npm and PyPI.

## Rules

- Use the login that is already there. Look for `BROWSER_USE_API_KEY` or run `browser-use auth status` before you ask for a key.
- Never print or commit keys, `cdpUrl` or `liveUrl`. Each gives control.
- Pin exact versions with `==`.
- Stop every browser you create: `PATCH /browsers/{id}` with `{"action":"stop"}`. Closing CDP does not stop it, and it bills until it stops.
- In the library, `Browser()` is a cloud browser and is billed. `Browser('chromium')` is local and free, and it can reach localhost. Cloud browsers cannot.
- Put `max_steps` and `timeout` on `run()`, not on `Agent`. In async code use `await agent.run()`.
- Check `result.is_done() and result.is_successful() is not False`, then verify `result.final_result()`.
- Keep passwords out of the task text. Use `sensitive_data` in the library or [secrets](https://docs.browser-use.com/cloud/guides/secrets.md) on a run.
- Set `maxCostUsd` on a run. It limits the session's model and search charges, not browser or proxy cost. A call that has started can go over it. New API sessions default to $25.
- `402` means no credit or a spend cap. `429` means a [browser or request limit](https://docs.browser-use.com/cloud/guides/concurrency.md). `409` on `POST /runs` means the session already has an active run. `403` often names a missing permission. Read `detail`.
- After the integration runs or fails, send one [feedback report](https://docs.browser-use.com/cloud/guides/feedback.md). No key needed. No user data or secrets.
