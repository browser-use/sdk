"""Offline docs checks on PRs. Add --live to verify the published Mintlify site."""

from __future__ import annotations

import argparse
import itertools
import json
import re
import time
import xml.etree.ElementTree as ET
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from html.parser import HTMLParser
from urllib.error import HTTPError
from urllib.parse import unquote, urljoin, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener
from urllib.robotparser import RobotFileParser

from build_llms_full import DOCS, SITE, clean_body, frontmatter, inline_snippets, published_routes, schema_groups


class Audit:
    def __init__(self):
        self.errors = []
        self.warnings = []
        self.counts = Counter()

    def check(self, ok, message):
        if not ok:
            self.errors.append(message)


def words(text):
    return re.findall(r"\w+", re.sub(r"\bquick[\s-]+start\b", "quickstart", text.casefold()))


def duplicates(audit, pages):
    """Compare guide prose separately from titles and descriptions of all pages."""
    for field in ("title", "description"):
        groups = defaultdict(list)
        for path, page in pages.items():
            key = " ".join(words(page[field]))
            if not key:
                audit.warnings.append(f"Missing {field} on {path}")
            else:
                groups[key].append(path)
        for paths in groups.values():
            if len(paths) > 1:
                audit.counts[f"repeated {field} groups"] += 1
                audit.warnings.append(f"Repeated {field} on {' '.join(sorted(paths))}")

    guides = {}
    stop = set("the a an in for with of and to on or use browser how your using".split())
    for path, page in pages.items():
        if "body" not in page:
            continue
        tokens = words(page["body"])
        shingles = {tuple(tokens[i:i + 5]) for i in range(len(tokens) - 4)}
        intent = set(words(page["title"] + " " + page["description"])) - stop
        guides[path] = (shingles, intent, words(page["title"]), tokens)
    for left, right in itertools.combinations(sorted(guides), 2):
        a, x, title, first = guides[left]
        b, y, other, second = guides[right]
        common = len(a & b)
        if first and first == second:
            audit.warnings.append(f"Identical guide prose {left} {right}")
            audit.counts["identical guide pairs"] += 1
        elif common >= 40 and common >= .75 * min(len(a), len(b)):
            audit.warnings.append(f"Shared prose {common / min(len(a), len(b)):.0%} {left} {right}")
            audit.counts["similar guide pairs"] += 1
        if (title and title == other) or (len(x & y) >= 4 and len(x & y) >= .5 * len(x | y)):
            audit.warnings.append(f"Overlapping search intent {left} {right} ({' '.join(sorted(x & y))})")
            audit.counts["intent pairs"] += 1


def redirects(audit, rules, pages, known):
    result = {}
    for rule in rules:
        src, dst = rule["source"], rule["destination"]
        audit.check(src not in result, f"Duplicate redirect {src}")
        audit.check(src not in pages and src.removesuffix(".md") not in pages, f"Redirect shadows page {src}")
        result[src] = dst
    for src, dst in result.items():
        seen = {src}
        while True:
            dest = urlsplit(urljoin(SITE + src, dst))
            if dest.netloc != urlsplit(SITE).netloc:
                break
            path = dest.path
            if path in seen:
                audit.errors.append(f"Redirect loop from {src} through {path}")
                break
            if path not in result:
                audit.check(path in known, f"Missing redirect target {src} -> {path}")
                break
            audit.warnings.append(f"Redirect chain {src} via {path}")
            seen.add(path)
            dst = result[path]
    return result


def check_link(audit, path, href, known, rules, anchors=None):
    target = urlsplit(urljoin(SITE + path, href))
    if target.netloc != urlsplit(SITE).netloc:
        return
    route = target.path.rstrip("/") or "/"
    audit.counts["internal link checks"] += 1
    if route in rules:
        audit.warnings.append(f"Internal redirect {path} -> {route}")
    elif route not in known:
        audit.errors.append(f"Broken internal link {path} -> {href}")
    elif anchors is not None and target.fragment and route in anchors:
        if unquote(target.fragment) not in anchors[route]:
            audit.warnings.append(f"Check rendered fragment {path} -> {href}")


def source(audit):
    config = json.loads((DOCS / "docs.json").read_text())
    routes = published_routes()
    public = {p[:-3] for p in routes if p.endswith(".md")}
    audit.check(bool(public), "Empty page inventory")
    known = routes | public | {"/llms.txt", "/llms-full.txt"}
    guides = {}
    links = set()
    excluded = set()
    # Mintlify also publishes each OpenAPI group directory as a redirect to its first operation.
    directories = {"/" + group["directory"] for group in schema_groups(config["navigation"])}
    known.update(directories)
    for file in sorted(DOCS.rglob("*")):
        if not file.is_file() or "snippets" in file.relative_to(DOCS).parts:
            continue
        path = "/" + file.relative_to(DOCS).as_posix()
        if file.suffix not in {".mdx", ".md"} or file.name == "README.md":
            known.add(path)
            continue
        path = path.removesuffix(file.suffix)
        known.update((path, path + ".md"))
        meta, body = frontmatter(file.read_text())
        if path == "/skill":  # The docs skill, served at /skill.md. It is not a page, but its links must work.
            links.update((path, match) for match in re.findall(r"https://docs\.browser-use\.com[^\s)`]*[^\s)`.]", body))
            continue
        if meta.get("noindex") == "true" or meta.get("hidden") == "true":
            audit.check(path not in public, f"Excluded page in index {path}")
            if meta.get("noindex") == "true":
                excluded.add(path)
            continue
        audit.check(path in public, f"Unlisted guide {path}")
        audit.check(bool(meta.get("title", "").strip()), f"Missing title {path}")
        # Compare only human prose, excluding reusable components and code.
        human = body.split('<Visibility for="agents">')[0]
        prose = clean_body(strip_code(human))
        guides[path] = dict(title=meta.get("seoTitle") or meta.get("title", ""),
                            description=meta.get("description", ""), body=prose)
        for match in re.finditer(r"""(?:\]\(|\bhref=["'])([^\s"')]+)""", strip_code(inline_snippets(body))):
            links.add((path, match[1]))
    rules = redirects(audit, config["redirects"], public, known)
    for path, href in sorted(links):
        check_link(audit, path, href, known, rules)
    audit.counts.update({"public pages": len(public), "guides": len(guides),
                         "redirect rules": len(rules), "noindex guides": len(excluded)})
    return public, known, guides, rules, excluded, directories - rules.keys()


def strip_code(text):
    return re.sub(r"(?ms)^ *(```+|~{3,}).*?^ *\1 *$|`[^`\n]*`|<!--.*?-->", "", text)


class Head(HTMLParser):
    def __init__(self, html):
        super().__init__()
        self.canonical = []
        self.robots = []
        self.links = set()
        self.ids = set()
        self.title = self.description = ""
        self.in_title = False
        self.feed(html)
        self.close()

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if a.get("id"):
            self.ids.add(a["id"])
        if tag == "title":
            self.in_title = True
        if tag == "link" and "canonical" in (a.get("rel") or "").lower().split():
            self.canonical.append(a.get("href"))
        if tag == "meta":
            name = (a.get("name") or "").lower()
            if name in {"robots", "googlebot"}:
                self.robots.append(a.get("content") or "")
            if name == "description":
                self.description = a.get("content") or ""
        if tag == "a" and a.get("href"):
            self.links.add(a["href"])

    def handle_endtag(self, tag):
        if tag == "title":
            self.in_title = False

    def handle_data(self, text):
        if self.in_title:
            self.title += text


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def fetch(path):
    """GET the first response only. Never request an external destination."""
    if not path.startswith("/") or path.startswith("//"):
        raise ValueError(path)
    request = Request(SITE + path, headers={"User-Agent": "BrowserUseDocsQA/1.0"})
    for delay in (1, 2, 4):
        time.sleep(0.15)
        try:
            try:
                response = build_opener(NoRedirect).open(request, timeout=15)
            except HTTPError as err:
                response = err
            with response:
                if response.status not in (429, 500, 502, 503, 504):
                    body = response.read().decode("utf-8", "replace") if response.status == 200 else ""
                    return path, response.status, response.headers, body
        except OSError:
            pass
        time.sleep(delay)
    return path, 0, {}, ""


def sitemap(audit, xml, pages):
    urls = [e.text for e in ET.fromstring(xml).findall("{*}url/{*}loc")]
    audit.check(len(set(urls)) == len(urls), "Duplicate sitemap URLs")
    expected = {SITE + p for p in pages}
    for url in sorted(expected - set(urls)):
        audit.errors.append(f"Missing from sitemap {url}")
    for url in sorted(set(urls) - expected):
        audit.errors.append(f"Unexpected sitemap URL {url}")
    audit.counts["sitemap entries"] = len(urls)


def live(audit, public, known, guides, rules, excluded, directories, get=fetch):
    targets = {p.replace("*", "docs-route-check"): dst for p, dst in rules.items()}
    urls = public | {p + ".md" for p in public} | excluded | targets.keys() | directories
    rendered = {}
    anchors = {}
    links = set()
    robots = RobotFileParser()
    with ThreadPoolExecutor(4) as pool:
        for path, status, headers, body in pool.map(get, ["/robots.txt", "/sitemap.xml", *sorted(urls)]):
            if path in directories:
                destination = urljoin(SITE + path, headers.get("Location", ""))
                audit.check(status in (301, 302, 307, 308) and destination.startswith(SITE + path + "/")
                            and urlsplit(destination).path in public, f"Invalid API directory redirect {path}")
                audit.warnings.append(f"Redirect chain via generated directory {path}")
                audit.counts["API directories"] += 1
                continue
            if path in targets:
                location = urljoin(SITE + path, headers.get("Location", ""))
                expected = urljoin(SITE + path, targets[path])
                audit.check(status in (301, 308) and location == expected,
                            f"Redirect {path} got {status} {location}, expected {expected}")
                audit.counts["redirect checks"] += 1
                continue
            if status != 200:
                audit.errors.append(f"{path} returned {status or 'no response'}")
                continue
            if path == "/robots.txt":
                robots.parse(body.splitlines())
                audit.check(SITE + "/sitemap.xml" in (robots.site_maps() or []), "Sitemap missing from robots.txt")
                continue
            if path == "/sitemap.xml":
                sitemap(audit, body, public)
                continue
            tags = headers.get("X-Robots-Tag", "")
            mime = headers.get("Content-Type", "").split(";")[0]
            if path.endswith(".md"):
                audit.check(mime == "text/markdown" and bool(body.strip()), f"Bad Markdown {path}")
                audit.check(bool(re.search(r"\bnoindex\b", tags, re.I)), f"Markdown missing noindex {path}")
                audit.counts["Markdown checks"] += 1
                continue
            head = Head(body)
            blocked = bool(re.search(r"\b(noindex|none)\b", " ".join([tags, *head.robots]), re.I))
            if path in excluded:
                audit.counts["noindex HTML checks"] += 1
                audit.check(blocked, f"Legacy page lost noindex {path}")
                continue
            audit.check(mime == "text/html" and bool(head.title.strip()), f"Missing HTML or title {path}")
            audit.check(head.canonical == [SITE + path], f"Canonical {path} got {head.canonical}")
            audit.check(not blocked and robots.can_fetch("Googlebot", SITE + path), f"Indexing blocked {path}")
            anchors[path] = head.ids
            links.update((path, href) for href in head.links)
            rendered[path] = dict(guides.get(path, {}), title=head.title, description=head.description)
            audit.counts["HTML checks"] += 1
    audit.counts["rendered links"] = len(links)
    for path, href in sorted(links):
        check_link(audit, path, href, known, rules, anchors)
    for src, dst in rules.items():
        if "#" in dst:
            check_link(audit, src, dst, known, rules, anchors)
    return rendered


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true")
    args = parser.parse_args()
    audit = Audit()
    inventory = source(audit)
    pages = live(audit, *inventory) if args.live else inventory[2]
    duplicates(audit, pages)
    for line in sorted(set(audit.warnings)):
        print("Review", line)
    for line in sorted(set(audit.errors)):
        print("Error", line)
    print(dict(audit.counts))
    print(len(set(audit.errors)), "errors,", len(set(audit.warnings)), "review items")
    return int(bool(audit.errors))


if __name__ == "__main__":
    raise SystemExit(main())
