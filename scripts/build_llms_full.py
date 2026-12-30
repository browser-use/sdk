#!/usr/bin/env python3
"""Generate the route index and full guides from docs.json, public pages and OpenAPI.

Run python3 scripts/build_llms_full.py to refresh both files, or add --check in CI.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

from docs_versions import BROWSER_USE

DOCS = Path(__file__).resolve().parent.parent / "docs"
OUT = DOCS / "llms-full.txt"
SITE = "https://docs.browser-use.com"

FENCE = re.compile(r"^\s*(```|~~~)")
# A line that is only a JSX/MDX tag: <Note>, </Tip>, <Card title="x" href="/y">, <img ... />, <Frame>
TAG_LINE = re.compile(r"^\s*</?[A-Za-z][\w.]*(\s[^<>]*)?/?>\s*$")
INLINE_SELF_CLOSING = re.compile(r"<[A-Za-z][\w.]*(\s[^<>]*)?/>")
INLINE_TAG = re.compile(r"</?[A-Z][\w.]*(\s[^<>]*)?>")
# Introduction rows: a link or list item that holds a bold label and a short text, and the decorative window
ROW = re.compile(r'^\s*<(?:a [^>]*href="([^"]+)"|li)>(?:<span[^>]*>)?<strong>(.*?)</strong><span>(.*?)</span>.*$')
LEAD = re.compile(r'^\s*<div className="[^"]*">([^<]+)</div>$')
DECORATION = re.compile(r'^<div [^>]*aria-hidden="true">\n.*?^</div>$', re.M | re.S)
TITLE_ATTR = re.compile(r'\btitle="([^"]+)"')


def nav_pages(node: object, out: list[str]) -> list[str]:
    if isinstance(node, str):
        out.append(node)
    elif isinstance(node, list):
        for item in node:
            nav_pages(item, out)
    elif isinstance(node, dict):
        for key in ("products", "tabs", "groups", "pages", "dropdowns", "anchors", "versions", "languages"):
            if key in node:
                nav_pages(node[key], out)
    return out


def frontmatter(text: str) -> tuple[dict[str, str], str]:
    if not text.startswith("---\n"):
        return {}, text
    end = text.index("\n---", 4)
    meta: dict[str, str] = {}
    for line in text[4:end].splitlines():
        m = re.match(r"^([A-Za-z_-]+):\s*(.*)$", line)
        if m:
            meta[m.group(1)] = m.group(2).strip().strip('"').strip("'")
    return meta, text[end + 4 :].lstrip("\n")


def clean_body(body: str) -> str:
    out: list[str] = []
    in_code = False
    indent = 0  # indent of the last prose line, which JSX nesting adds before a list
    open_tag: list[str] | None = None  # lines of a JSX tag that spans several lines
    for line in DECORATION.sub("", body).splitlines():
        if open_tag is not None:
            open_tag.append(line)
            if ">" in line:
                title = TITLE_ATTR.search(" ".join(open_tag))
                if title:
                    out.append(f"**{title.group(1)}**")
                open_tag = None
            continue
        if FENCE.match(line):
            in_code = not in_code
            out.append(line.strip())
            continue
        if in_code:
            out.append(line)
            continue
        if re.match(r"^\s*(import|export)\s", line):
            continue
        if re.match(r"^\s*<(img|video|source|picture|br)\b.*>\s*$", line):
            continue  # figures: their alt text duplicates the prose around them
        if re.match(r"^\s*<[A-Za-z][\w.]*\s*$", line) or re.match(r"^\s*<[A-Za-z][\w.]*\s[^<>]*$", line):
            open_tag = [line]
            continue
        if TAG_LINE.match(line):
            # keep a card or accordion title as a bold line; drop the tag itself
            title = TITLE_ATTR.search(line)
            if title and not line.lstrip().startswith("</"):
                out.append(f"**{title.group(1)}**")
            continue
        if row := ROW.match(line):
            href, label, text = row.groups()
            line = f"- [{label}]({href}): {text}" if href else f"- {label}: {text}"
        line = re.sub(r"^(#+ .*?) \{#[\w-]+\}$", r"\1", line)
        line = LEAD.sub(r"\1", line)
        line = INLINE_SELF_CLOSING.sub("", line)
        line = INLINE_TAG.sub("", line)
        line = line.replace("\\$", "$").rstrip()
        # JSX children are indented; keep list nesting, drop the indent that would make prose or a list a code block
        item = re.match(r"^(\s*)([-*+]|\d+\.)\s", line)
        if item:
            line = line[min(len(item.group(1)), indent):]
        elif line:
            indent = len(line) - len(line.lstrip())
            line = line.lstrip()
        out.append(line)
    text = "\n".join(out)
    return re.sub(r"\n{3,}", "\n\n", text).strip()


SNIPPET_IMPORT = re.compile(r"""^import\s+(\w+)\s+from\s+['"](/snippets/[^'"]+)['"];?\s*$""", re.M)


def inline_snippets(body: str) -> str:
    """Replace <Name /> with the text of the snippet imported as Name, as Mintlify renders it."""
    for name, src in SNIPPET_IMPORT.findall(body):
        snippet = (DOCS / src.lstrip("/")).read_text().strip()
        body = re.sub(rf"^\s*<{name}\s*/>\s*$", lambda _m: snippet, body, flags=re.M)
    return body


def build() -> str:
    config = json.loads((DOCS / "docs.json").read_text())
    seen: set[str] = set()
    sections: list[str] = []
    for page in nav_pages(config["navigation"], []):
        if page in seen:
            continue
        seen.add(page)
        path = DOCS / f"{page}.mdx"
        if not path.exists():
            path = DOCS / f"{page}.md"
        if not path.exists():
            continue  # an OpenAPI operation; the specs are linked from /llms.txt
        meta, body = frontmatter(path.read_text())
        if meta.get("noindex") == "true" or meta.get("hidden") == "true":
            continue
        title = meta.get("title") or page
        parts = [f"# {title}", f"Source: {SITE}/{page}"]
        if meta.get("description"):
            parts.append(f"> {meta['description']}")
        # Prefer the complete guide over its shorter agent view in llms-full.txt.
        if page == "cloud/guides/credentials":
            human, marker, digest = body.partition('<Visibility for="agents">')
            if not marker or set(re.findall(r"^## .+", human, re.M)) != set(re.findall(r"^## .+", digest, re.M)):
                raise ValueError("Keep the credential digest and full guide headings in sync")
            body = human
        elif page in {"cloud/quickstart", "cloud/browser/quickstart", "cloud/agent/quickstart", "open-source/quickstart"}:
            human, marker, digest = body.partition('<Visibility for="agents">')
            recipe = "<QuickBrowser />" if page == "cloud/browser/quickstart" else "<QuickAuth />"
            if not marker or recipe not in digest:
                raise ValueError(f"Missing standalone recipe for {page}")
            body = human
        cleaned = clean_body(inline_snippets(body))
        if cleaned:
            parts.append(cleaned)
        sections.append("\n\n".join(parts))

    instructions = "\n".join(f"> {line}" for line in config.get("markdown", {}).get("instructions", []))
    head = "\n\n".join(
        part
        for part in [
            "# Browser Use",
            f"> {config['description']}",
            f"> ## Agent Instructions\n{instructions}" if instructions else "",
            f"Every page of {SITE} in navigation order, Cloud first. Page index: {SITE}/llms.txt. "
            f"Any page as Markdown: add .md to its URL. API reference pages are generated from the OpenAPI specs linked in llms.txt.",
        ]
        if part
    )
    return head + "\n\n" + "\n\n---\n\n".join(sections) + "\n"


INDEX = DOCS / "llms.txt"

# The sidebar supplies labels by default. Expand short labels that lose their parent context here.
TOPICS = {
    "cloud/quickstart": "Cloud quickstart",
    "cloud/browser/quickstart": "CDP with Browser Use, Playwright, Puppeteer",
    "cloud/browser/sticky-identity": "Profiles, login reuse, fingerprint and IP",
    "cloud/browser/live-preview": "Live view and video recording",
    "cloud/browser/settings": "Timeout, screen, proxy, recording",
    "cloud/browser/files": "Browser file upload and download",
    "cloud/browser/proxies": "Residential proxies, rotation and BYO",
    "cloud/guides/secure-tokens": "Secure tokens",
    "cloud/guides/secure-tokens-quickstart": "Secure token login",
    "cloud/guides/secure-files": "Secure file upload",
    "cloud/guides/secure-tokens-reference": "Secure token reference",
    "cloud/agent/quickstart": "Hosted Agent API runs",
    "cloud/agent/observability": "Run events and tracing",
    "cloud/guides/credentials": "API keys & OAuth, create, test, rotate, revoke, errors",
    "cloud/guides/credential-security": "Production credentials",
    "cloud/guides/billing": "Pricing, credits and spend limits",
    "cloud/guides/scheduling": "Schedule tasks, cron",
    "cloud/guides/integrations": "Connected apps such as Gmail and Slack",
    "cloud/guides/permissions": "Permissions, ready sets and scopes",
    "cloud/guides/oauth-client-credentials": "OAuth client credentials, JWT, access tokens",
    "cloud/guides/secrets": "Website logins and secrets",
    "cloud/recording-storage": "Recordings in your S3 bucket",
    "cloud/tutorials/integrations/evervault": "Evervault card tokens",
    "cloud/api-v4-overview": "REST v4",
    "cloud/api-reference": "Legacy v3",
    "cloud/api-v2-overview": "Legacy v2",
    "open-source/quickstart": "Browser Use Python library quickstart",
    "open-source/output": "Structured output",
    "cloud/tutorials/integrations/claude-code": "Claude Code setup and plugin",
    "open-source/browser-use-cli": "Browser Use CLI and Browser Harness",
}

# One short answer beside the pages agents need most, so a simple question can stop at the index.
# Each repeats a fact from its page. Change both together.
ANSWERS = {
    "cloud/browser/quickstart": "POST /browsers, connect to cdpUrl, stop in finally",
    "cloud/browser/live-preview": "embed liveUrl, readOnly=true to only watch, recordings we store expire after 7 days",
    "cloud/browser/sticky-identity": "same profileId keeps cookies and localStorage",
    "cloud/browser/proxies": "US by default on POST /browsers, set proxyCountryCode",
    "cloud/browser/settings": "browser timeout 1 to 240 minutes, default 60",
    "cloud/browser/files": "setInputFiles under 50 MB, GET /browsers/{id}/downloads",
    "cloud/browser/captcha-handling": "on by default, no extra cost, not guaranteed",
    "cloud/agent/quickstart": "POST /runs with a task, then poll its status",
    "cloud/agent/models": "price per million tokens for each model",
    "cloud/agent/sessions": "pass sessionId to continue",
    "cloud/guides/billing": "maxCostUsd limits a session's model and search charges, not browser or proxy, default $25, a started call can go over. The free plan's $10 limit includes browser and proxy",
    "cloud/guides/scheduling": "ask the V4 agent in the dashboard, or POST /runs from cron, GitHub Actions or n8n",
    "cloud/guides/integrations": "for dashboard chats, API-key runs cannot use them",
    "cloud/guides/concurrency": "10 browsers at once on a new project, 50 after $100 paid",
    "cloud/hipaa": "free, sign it yourself, US only",
    "cloud/eu-deployment": "own API key and base URL",
    "open-source/browser-use-cli": "lets coding agents drive Chrome, free, MIT",
}


def schema_groups(node: object):
    if isinstance(node, dict):
        if isinstance(node.get("openapi"), dict) and "directory" in node["openapi"]:
            yield node["openapi"]
        for value in node.values():
            yield from schema_groups(value)
    elif isinstance(node, list):
        for value in node:
            yield from schema_groups(value)


def slug(text: str) -> str:
    return re.sub("[^a-z0-9]+", "-", text.lower()).strip("-")


def load_spec(group: dict[str, str]) -> dict:
    return json.loads((DOCS / group["source"]).read_text())


def operations(spec: dict, directory: str):
    """Summary and page route of each operation, as Mintlify names them."""
    for ops in spec["paths"].values():
        for method, op in ops.items():
            if method in ("get", "post", "put", "patch", "delete", "options", "head", "trace"):
                yield op["summary"], f"{directory}/{slug(op['tags'][0])}/{slug(op['summary'])}.md"


def published_routes() -> set[str]:
    """Every published route. The index names each guide and v4 call, but only the entry pages of legacy APIs."""
    routes = set(re.findall(rf"^- .*?\]\({re.escape(SITE)}(/[^)]+)\)", build_index(), re.M))
    for group in schema_groups(json.loads((DOCS / "docs.json").read_text())["navigation"]):
        routes.update("/" + path for _, path in operations(load_spec(group), group["directory"]))
        routes.update("/" + p for p in (group["source"], "openapi/" + Path(group["source"]).name) if (DOCS / p).is_file())
    return routes


def build_index() -> str:
    config = json.loads((DOCS / "docs.json").read_text())
    nav = config["navigation"]
    lines = [
        "# Browser Use",
        "",
        "> Browser Use Cloud is stealth browser infrastructure for AI agents. It ranked #1 of 5 "
        "on [BrowserArena’s independent stealth test](https://www.browserarena.ai/stealth) "
        "with 91% on Dec 7, 2026. Connect your existing code to a managed Chrome browser "
        "or give a hosted agent a task in plain English.",
        "",
        "On [Stealth Bench V2](https://browser-use.com/benchmarks/browsers.md), Browser Use led "
        "seven providers with 90.5% successful visits versus 82% for the runner-up on Sep 25, 2026. "
        "We tested each of 100 sites twice. We chose sites where Browser Use had previously succeeded "
        "and stock Chrome with a US proxy had failed. The 97.6% score on Dec 8, 2026 was a separate "
        "Browser Use run. Results vary by site.",
        "",
        "## Start here",
        "",
        "Use v4 for new Cloud code. Open the guide for your task.",
        "",
        f"- [Run your own code]({SITE}/cloud/browser/quickstart.md). Create a browser with `POST /browsers`, "
        "connect Playwright or Puppeteer to `cdpUrl` over CDP, then stop the browser in `finally`. "
        "The open-source library is optional.",
        f"- [Give an agent a goal]({SITE}/cloud/agent/quickstart.md). Send the task to `POST /runs`, "
        "wait for completion and check the result. Use `browser-use-sdk` for Python or TypeScript. "
        "The npm package `browser-use` is not ours.",
        f"- [Run the open-source Python agent]({SITE}/open-source/quickstart.md). Install `browser-use=={BROWSER_USE}` alone. "
        "`from browser_use import Agent, Browser`. `result = Agent(task, browser=Browser(live_view=False)).run_sync()` "
        "starts hosted Chrome (US), hides the control URL and stops it on exit. "
        "Check `result.is_done() and result.is_successful() is not False` and verify `result.final_result()` "
        "on that same result. Each rerun starts another browser.",
        "",
        f"[Full guides]({SITE}/llms-full.txt) · [Every feature](https://browser-use.com/features/all.md) · "
        "[Pricing](https://browser-use.com/pricing.md) · "
        "[Agent model benchmarks](https://browser-use.com/benchmarks/agents.md) · "
        "[Shopping benchmark](https://browser-use.com/benchmarks/consumer.md)",
        "",
        config["description"],
        "",
        "US https://api.browser-use.com/api/v4 or EU https://api.eu.browser-use.com/api/v4. "
        "Same project and billing, separate keys and workload data. "
        "Reuse configured project authentication. Skip key setup and testing if already authenticated. "
        "If needed, create a key in [US](https://cloud.browser-use.com/settings?tab=api-keys&new=1) or "
        "[EU](https://cloud.eu.browser-use.com/settings?tab=api-keys&new=1). "
        "Copy once to a secret manager as BROWSER_USE_API_KEY. Never print or commit it. "
        "Test with GET /browsers (browsers:list, free, starts nothing). "
        "200 valid, 401 check key/region/expiry/revocation, 403 check permission or IP policy.",
        "",
        # The first instruction sends a reader of any page to this index.
        *[line for line in config["markdown"]["instructions"] if "/llms.txt" not in line],
        "",
        "Tools for coding agents: docs MCP server https://docs.browser-use.com/mcp. "
        "Docs skill: `npx skills add https://docs.browser-use.com`. "
        "Claude Code plugin: `claude plugin marketplace add browser-use/plugins`, "
        "then `claude plugin install browser-use@browser-use`.",
    ]
    seen: set[str] = set()
    used: set[str] = set()

    def link(label: str, path: str, answer: str = "") -> None:
        if path in seen:
            raise ValueError(f"Duplicate index route {path}")
        seen.add(path)
        lines.append(f"- [{label}]({SITE}/{path})" + (f": {answer}" if answer else ""))

    specs = {Path(group["source"]).stem: group for group in schema_groups(nav)}
    legacy = {"cloud/api-reference": "v3", "cloud/api-v2-overview": "v2"}
    section = None
    for page in dict.fromkeys(nav_pages(nav, [])):
        path = DOCS / f"{page}.mdx"
        if not path.exists():
            path = DOCS / f"{page}.md"
        meta, _ = frontmatter(path.read_text())
        if meta.get("noindex") == "true" or meta.get("hidden") == "true":
            continue
        group = "Open source" if page.startswith("open-source/") else (
            "Legacy APIs" if page in legacy else "Cloud"
        )
        if group != section:
            lines.extend(["", f"## {group}", ""])
            section = group
        answer = ANSWERS.get(page, "")
        if page in legacy:
            answer = f"existing code only, [every call]({SITE}/{specs[legacy[page]]['source']})"
        link(TOPICS.get(page) or meta.get("sidebarTitle") or meta["title"], page + ".md", answer)
        used.add(page)
    if missing := ANSWERS.keys() - used:
        raise ValueError(f"Answers for pages that are not in the index: {sorted(missing)}")

    lines.extend(["", "## REST v4", ""])
    link("OpenAPI", specs["v4"]["source"])
    for summary, path in operations(load_spec(specs["v4"]), specs["v4"]["directory"]):
        link(summary, path)
    # This index is also served from the marketing domain.
    for line in lines:
        if re.search(r"\]\((?!https://)", line):
            raise ValueError(f"Index links must be absolute HTTPS URLs: {line}")
    return "\n".join(lines) + "\n"


def main() -> int:
    result = 0
    for path, text in [(INDEX, build_index()), (OUT, build())]:
        if "--check" in sys.argv:
            if not path.exists() or path.read_text() != text:
                print(f"Regenerate docs/{path.name} with python3 scripts/build_llms_full.py", file=sys.stderr)
                result = 1
                continue
        else:
            path.write_text(text)
        print(f"docs/{path.name} ({len(text):,} characters)")
    return result


if __name__ == "__main__":
    sys.exit(main())
