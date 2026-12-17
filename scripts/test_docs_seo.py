"""Synthetic pages only. No live traffic or credentials in the pull request job."""
import unittest

from check_docs_seo import Audit, SITE, check_link, duplicates, live, redirects, sitemap, strip_code


class DocsSEO(unittest.TestCase):
    def test_loop_shadow_and_dangling_destination(self):
        audit = Audit()
        rules = [{"source": a, "destination": b} for a, b in
                 [("/guide.md", "/guide"), ("/a", "/b"), ("/b", "/a"), ("/c", "/missing")]]
        redirects(audit, rules, {"/guide"}, {"/guide"})
        for issue in ("shadows", "loop", "Missing redirect target"):
            self.assertTrue(any(issue in e for e in audit.errors))

    def test_links(self):
        audit = Audit()
        for href in ("#run", "../guide#run", SITE + "/guide#run", "https://example.org/page"):
            check_link(audit, "/cloud/start", href, {"/guide", "/cloud/start"}, {},
                       {"/guide": {"run"}, "/cloud/start": {"run"}})
        self.assertEqual(audit.errors + audit.warnings, [])
        check_link(audit, "/guide", "/old", set(), {"/old": "/guide"})
        check_link(audit, "/guide", "#lost", {"/guide"}, {}, {"/guide": set()})
        check_link(audit, "/guide", "/lost", set(), {})
        self.assertEqual((len(audit.errors), len(audit.warnings)), (1, 2))

    def test_shared_examples_do_not_count_as_shared_prose(self):
        ticks = chr(96) * 3
        self.assertEqual(strip_code(f"Guide\n{ticks}python\nprint(123)\n{ticks}\n").strip(), "Guide")

    def test_duplicates_are_editorial(self):
        audit = Audit()
        body = " ".join(f"word{i}" for i in range(60))
        a = dict(title="Quick start", description="Start a browser", body=body)
        duplicates(audit, {"/a": a, "/b": dict(a, title="Quickstart"), "/c": dict(a, title="Quick-start", body=body + " more")})
        self.assertEqual(audit.errors, [])
        self.assertEqual(audit.counts["identical guide pairs"], 1)
        self.assertEqual(audit.counts["similar guide pairs"], 2)
        self.assertEqual(audit.counts["intent pairs"], 3)
        self.assertEqual(audit.counts["repeated title groups"], 1)

    def test_sitemap(self):
        audit = Audit()
        item = f"<url><loc>{SITE}/guide.md</loc></url>"
        sitemap(audit, f"<urlset>{item}{item}</urlset>", {"/guide"})
        self.assertEqual(len(audit.errors), 3)

    def test_http_contract(self):
        html = f'<title>Guide</title><link rel="canonical" href="{SITE}/guide">'
        fixture = {
            "/robots.txt": (200, {}, f"User-agent: *\nAllow: /\nSitemap: {SITE}/sitemap.xml"),
            "/sitemap.xml": (200, {}, f"<urlset><url><loc>{SITE}/guide</loc></url><url><loc>{SITE}/api/get</loc></url></urlset>"),
            "/guide": (200, {"Content-Type": "text/html"}, html),
            "/legacy": (200, {"Content-Type": "text/html"}, '<meta name="robots" content="noindex">'),
            "/guide.md": (200, {"Content-Type": "text/markdown", "X-Robots-Tag": "noindex"}, "# Guide"),
            "/old": (308, {"Location": "/guide"}, ""),
            "/x/docs-route-check": (301, {"Location": "/guide"}, ""),
            "/api": (307, {"Location": "/api/get"}, ""),
            "/api/get": (200, {"Content-Type": "text/html"}, html.replace("/guide", "/api/get")),
            "/api/get.md": (200, {"Content-Type": "text/markdown", "X-Robots-Tag": "noindex"}, "# Get"),
        }

        def run(overrides):
            audit = Audit()
            data = fixture | overrides
            pages = {"/guide", "/api/get"}
            live(audit, pages, pages, {}, {"/old": "/guide", "/x/*": "/guide"},
                 {"/legacy"}, {"/api"}, lambda p: (p, *data[p]))
            self.assertEqual(audit.counts["redirect checks"], 2)
            self.assertEqual(audit.counts["API directories"], 1)
            return audit.errors

        self.assertEqual(run({}), [])
        for path, response in [
            ("/guide", (200, {"Content-Type": "text/html"}, html + html)),
            ("/guide", (200, {"Content-Type": "text/html"}, html.replace("/guide", "/other"))),
            ("/guide", (200, {"Content-Type": "text/html", "X-Robots-Tag": "noindex"}, html)),
            ("/guide", (200, {"Content-Type": "text/html"}, html + '<meta name="googlebot" content="none">')),
            ("/guide.md", (200, {"Content-Type": "text/markdown"}, "# Guide")),
            ("/guide.md", (200, {"Content-Type": "text/html", "X-Robots-Tag": "noindex"}, html)),
            ("/guide.md", (503, {}, "")),
            ("/legacy", (200, {"Content-Type": "text/html"}, html)),
            ("/x/docs-route-check", (302, {"Location": "/guide"}, "")),
            ("/api", (307, {"Location": "/guide"}, "")),
            ("/api", (307, {"Location": "/api/missing"}, "")),
            ("/old", (308, {"Location": "/wrong"}, "")),
            ("/robots.txt", (200, {}, f"User-agent: *\nDisallow: /\nSitemap: {SITE}/sitemap.xml")),
        ]:
            with self.subTest(path=path, response=response):
                self.assertTrue(run({path: response}))


if __name__ == "__main__":
    unittest.main()
