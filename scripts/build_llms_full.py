#!/usr/bin/env python3
"""Build docs/llms-full.txt: every navigable docs page in one Markdown file, in docs.json order.

Mintlify stopped serving its managed /llms-full.txt for this site (404 on Dec 8 2026, while every
page still advertises it in its Link header). A root llms-full.txt in the repo overrides the managed
one, so this script writes it from the same sources Mintlify uses: docs.json navigation order (Cloud
first), each page's title, description and body. CI runs it with --check so the file can never go
stale: a docs change that is not regenerated fails the pull request.

    python3 scripts/build_llms_full.py          # write docs/llms-full.txt
    python3 scripts/build_llms_full.py --check  # exit 1 if docs/llms-full.txt is out of date
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

DOCS = Path(__file__).resolve().parent.parent / "docs"
OUT = DOCS / "llms-full.txt"
SITE = "https://docs.browser-use.com"

FENCE = re.compile(r"^\s*(```|~~~)")
# A line that is only a JSX/MDX tag: <Note>, </Tip>, <Card title="x" href="/y">, <img ... />, <Frame>
TAG_LINE = re.compile(r"^\s*</?[A-Za-z][\w.]*(\s[^<>]*)?/?>\s*$")
INLINE_SELF_CLOSING = re.compile(r"<[A-Za-z][\w.]*(\s[^<>]*)?/>")
INLINE_TAG = re.compile(r"</?[A-Z][\w.]*(\s[^<>]*)?>")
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
    open_tag: list[str] | None = None  # lines of a JSX tag that spans several lines
    for line in body.splitlines():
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
        line = INLINE_SELF_CLOSING.sub("", line)
        line = INLINE_TAG.sub("", line)
        line = line.replace("\\$", "$").rstrip()
        # JSX children are indented; keep list nesting, drop the indent that would make prose a code block
        if not re.match(r"^\s*([-*+]|\d+\.)\s", line):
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
            f"Every page of {SITE} in navigation order, Cloud first. Index with one line per page: {SITE}/llms.txt. "
            f"Any page as Markdown: add .md to its URL. API reference pages are generated from the OpenAPI specs linked in llms.txt.",
        ]
        if part
    )
    return head + "\n\n" + "\n\n---\n\n".join(sections) + "\n"


def main() -> int:
    text = build()
    if "--check" in sys.argv:
        if not OUT.exists() or OUT.read_text() != text:
            print("docs/llms-full.txt is out of date: run python3 scripts/build_llms_full.py and commit it", file=sys.stderr)
            return 1
        print(f"docs/llms-full.txt is current ({len(text):,} characters)")
        return 0
    OUT.write_text(text)
    print(f"wrote docs/llms-full.txt ({len(text):,} characters)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
