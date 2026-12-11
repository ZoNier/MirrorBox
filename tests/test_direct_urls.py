from __future__ import annotations

import unittest

from app.models.entries import Entry, Listing
from app.routes.browser import build_router
from app.services.templating import build_index_context


class DirectDownloadUrlTests(unittest.TestCase):
    def context(self, rel: str, entries: list[Entry], prefix: str = ""):
        return build_index_context(
            prefix=prefix,
            listing=Listing(rel=rel, entries=entries),
            sort="name",
            order="asc",
            theme="dark",
            default_language="uk",
        )

    def test_root_file_has_clean_url(self):
        context = self.context("", [Entry("123.txt", False, 4, 0)])
        self.assertEqual(context["entries"][0]["href"], "/123.txt")

    def test_nested_file_has_clean_url(self):
        context = self.context("test", [Entry("123.txt", False, 4, 0)])
        self.assertEqual(context["entries"][0]["href"], "/test/123.txt")

    def test_url_prefix_is_preserved_and_name_encoded(self):
        context = self.context("test", [Entry("a b.txt", False, 4, 0)], prefix="/files")
        self.assertEqual(context["entries"][0]["href"], "/files/test/a%20b.txt")

    def test_health_and_legacy_download_routes_precede_catchall(self):
        paths = [route.path for route in build_router().routes]
        catchall = paths.index("/{file_path:path}")
        self.assertLess(paths.index("/healthz"), catchall)
        self.assertLess(paths.index("/download"), catchall)


if __name__ == "__main__":
    unittest.main()
