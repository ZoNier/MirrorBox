"""Тести шаблонів і побудови URL (потрібен лише Jinja2)."""

import unittest
from urllib.parse import parse_qs, urlsplit

from app.models.entries import Entry, Listing
from app.services.formatting import format_mtime, human_size
from app.services.templating import build_environment, build_index_context, make_url, normalize_sort


class TemplateTests(unittest.TestCase):
    def render(self, listing, prefix="", sort="name", order="asc"):
        ctx = build_index_context(prefix=prefix, listing=listing, sort=sort, order=order, theme="dark", default_language="auto")
        return build_environment().get_template("index.html").render(**ctx), ctx

    def test_xss_in_names_is_escaped(self):
        evil = '<img src=x onerror=alert(1)>"\'.txt'
        html, _ = self.render(Listing("<script>alert(1)</script>", [Entry(evil, False, 1, 0.0)]))
        self.assertNotIn("<img src=x", html)
        self.assertNotIn("<script>alert(1)</script>", html)
        self.assertIn("&lt;img src=x", html)

    def test_urls_round_trip_unicode_spaces_and_specials(self):
        rel = "Тека з пробілом/a&b=c#d?/ємність.txt"
        _, ctx = self.render(Listing("Тека з пробілом/a&b=c#d?", [Entry("ємність.txt", False, 5, 1.0)]))
        href = ctx["entries"][0]["href"]
        parts = urlsplit(href)
        from urllib.parse import unquote
        self.assertEqual(unquote(parts.path), "/" + rel)
        self.assertEqual(parts.query, "")
        self.assertEqual(parts.fragment, "")
        for crumb in ctx["breadcrumbs"]:
            self.assertNotIn(" ", crumb["href"])
            self.assertNotIn("#", crumb["href"])

    def test_navigation_links_and_parent(self):
        _, ctx = self.render(Listing("a/b", [Entry("c", True, 0, 1.0)]), prefix="/files")
        self.assertEqual(ctx["root_href"], "/files/")
        self.assertEqual(parse_qs(urlsplit(ctx["parent_href"]).query)["path"], ["a"])
        self.assertEqual(parse_qs(urlsplit(ctx["entries"][0]["href"]).query)["path"], ["a/b/c"])
        _, root_ctx = self.render(Listing("", []))
        self.assertIsNone(root_ctx["parent_href"])
        _, top = self.render(Listing("a", []))
        self.assertEqual(top["parent_href"], "/")

    def test_empty_dir_message(self):
        html, _ = self.render(Listing("", []))
        self.assertIn('class="empty"', html)
        html, _ = self.render(Listing("", [Entry("x", False, 1, 1.0)]))
        self.assertNotIn('class="empty"', html)

    def test_sort_links_toggle(self):
        _, ctx = self.render(Listing("", []), sort="size", order="asc")
        self.assertIn("order=desc", ctx["sort_links"]["size"]["href"])
        self.assertIn("order=asc", ctx["sort_links"]["name"]["href"])
        self.assertEqual(ctx["sort_links"]["size"]["state"], "asc")

    def test_helpers(self):
        self.assertEqual(normalize_sort("evil", "sideways"), ("name", "asc"))
        self.assertEqual(normalize_sort("date", "desc"), ("date", "desc"))
        self.assertEqual(make_url("", "/"), "/")
        self.assertEqual(human_size(0), "0 B")
        self.assertEqual(human_size(1536), "1.5 KiB")
        self.assertEqual(human_size(5 * 1024**3), "5.0 GiB")
        self.assertEqual(format_mtime(0)[1], "1970-01-01 00:00")
        self.assertEqual(format_mtime(1e30), ("", "—"))


if __name__ == "__main__":
    unittest.main()
