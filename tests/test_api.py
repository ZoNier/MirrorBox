"""HTTP-тести через FastAPI TestClient (pip install -r requirements-dev.txt)."""

import os
import tempfile
import unittest
from pathlib import Path
from urllib.parse import quote

try:
    from fastapi.testclient import TestClient

    from app.config import Settings
    from app.main import create_app
    HAVE_DEPS = True
except ImportError:  # pragma: no cover
    HAVE_DEPS = False


@unittest.skipUnless(HAVE_DEPS, "fastapi/httpx не встановлено (pip install -r requirements-dev.txt)")
class ApiTests(unittest.TestCase):
    follow_symlinks = False

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        base = Path(self._tmp.name).resolve()
        self.root, self.outside = base / "root", base / "outside"
        self.root.mkdir()
        self.outside.mkdir()
        (self.outside / "secret.txt").write_text("TOP-SECRET")
        (self.root / "hello.txt").write_bytes(bytes(range(256)) * 4)  # 1024 байти
        (self.root / "Папка з пробілом").mkdir()
        (self.root / "Папка з пробілом" / "файл №1.txt").write_text("unicode ok")
        (self.root / "empty").mkdir()
        (self.root / "<img src=x onerror=alert(1)>.txt").write_text("x")
        (self.root / "zero.bin").write_bytes(b"")
        os.symlink(self.outside, self.root / "link_out")
        os.symlink(self.outside / "secret.txt", self.root / "link_file")
        settings = Settings.model_validate({"filesystem": {"root_directory": str(self.root), "follow_symlinks": self.follow_symlinks}})
        self.client = TestClient(create_app(settings))
        self.addCleanup(self.client.close)

    # --- навігація та відображення
    def test_root_listing(self):
        r = self.client.get("/")
        self.assertEqual(r.status_code, 200)
        self.assertIn("hello.txt", r.text)
        self.assertIn("Папка з пробілом", r.text)
        self.assertNotIn("link_out", r.text)
        self.assertNotIn("secret", r.text)

    def test_unicode_and_space_navigation(self):
        r = self.client.get("/", params={"path": "Папка з пробілом"})
        self.assertEqual(r.status_code, 200)
        self.assertIn("файл №1.txt", r.text)
        r = self.client.get("/?path=" + quote("Папка з пробілом"))
        self.assertEqual(r.status_code, 200)
        r = self.client.get("/download", params={"path": "Папка з пробілом/файл №1.txt"})
        self.assertEqual(r.content, b"unicode ok")

    def test_empty_directory(self):
        r = self.client.get("/", params={"path": "empty"})
        self.assertEqual(r.status_code, 200)
        self.assertIn('class="empty"', r.text)

    def test_xss_filename_escaped(self):
        r = self.client.get("/")
        self.assertNotIn("<img src=x", r.text)
        self.assertIn("&lt;img src=x onerror=alert(1)&gt;.txt", r.text)

    def test_sorting_and_invalid_params(self):
        for sort in ("name", "size", "date", "bogus"):
            for order in ("asc", "desc", "sideways"):
                self.assertEqual(self.client.get("/", params={"sort": sort, "order": order}).status_code, 200)

    def test_security_headers(self):
        r = self.client.get("/")
        self.assertIn("default-src 'none'", r.headers["content-security-policy"])
        self.assertEqual(r.headers["x-content-type-options"], "nosniff")
        self.assertEqual(r.headers["x-frame-options"], "DENY")

    def test_static_and_healthz(self):
        self.assertEqual(self.client.get("/static/css/style.css").status_code, 200)
        self.assertEqual(self.client.get("/static/js/app.js").status_code, 200)
        self.assertEqual(self.client.get("/healthz").json()["status"], "ok")
        self.assertEqual(self.client.get("/openapi.json").status_code, 404)
        self.assertEqual(self.client.get("/docs").status_code, 404)

    # --- безпека
    def test_traversal_blocked(self):
        attempts = ["..", "../outside", "../outside/secret.txt", "%2e%2e/outside/secret.txt",
                    "..%2foutside%2fsecret.txt", "/etc/passwd", "//etc/passwd", "hello.txt/../../outside/secret.txt"]
        for path in attempts:
            for route in ("/", "/download"):
                with self.subTest(route=route, path=path):
                    r = self.client.get(route + "?path=" + path)
                    self.assertIn(r.status_code, (403, 404))
                    self.assertNotIn("TOP-SECRET", r.text)

    def test_raw_encoded_traversal_in_url(self):
        for raw in ["/download?path=%2e%2e%2foutside%2fsecret.txt", "/download?path=..%2F..%2Fetc%2Fpasswd",
                    "/download?path=%2Fetc%2Fpasswd", "/?path=%2e%2e"]:
            with self.subTest(url=raw):
                r = self.client.get(raw)
                self.assertIn(r.status_code, (403, 404))
                self.assertNotIn("root:", r.text)
                self.assertNotIn("TOP-SECRET", r.text)

    def test_symlink_escape_blocked(self):
        for path in ("link_out", "link_out/secret.txt", "link_file"):
            for route in ("/", "/download"):
                with self.subTest(route=route, path=path):
                    r = self.client.get(route, params={"path": path})
                    self.assertEqual(r.status_code, 403)
                    self.assertNotIn("TOP-SECRET", r.text)

    def test_nul_byte_and_long_path(self):
        self.assertEqual(self.client.get("/download", params={"path": "hello.txt%00"}).status_code, 404)
        self.assertEqual(self.client.get("/download?path=hello.txt%00.png").status_code, 400)
        self.assertEqual(self.client.get("/", params={"path": "a/" * 3000}).status_code, 400)

    def test_errors_are_html_without_traceback(self):
        r = self.client.get("/", params={"path": "missing"})
        self.assertEqual(r.status_code, 404)
        self.assertNotIn("Traceback", r.text)
        self.assertEqual(self.client.get("/", params={"path": "hello.txt"}).status_code, 400)
        self.assertEqual(self.client.get("/download", params={"path": "empty"}).status_code, 400)
        self.assertEqual(self.client.get("/no-such-route").status_code, 404)

    def test_write_methods_rejected(self):
        for method in ("post", "put", "delete", "patch"):
            for url in ("/", "/download?path=hello.txt"):
                with self.subTest(method=method, url=url):
                    self.assertEqual(getattr(self.client, method)(url).status_code, 405)
        self.assertTrue((self.root / "hello.txt").exists())

    # --- чисті URL у стилі звичайного файлового сервера
    def test_direct_file_urls_root_and_nested(self):
        root_file = self.client.get("/hello.txt")
        self.assertEqual(root_file.status_code, 200)
        self.assertEqual(root_file.content, bytes(range(256)) * 4)
        self.assertTrue(root_file.headers["content-disposition"].startswith("attachment;"))

        nested = self.client.get("/Папка з пробілом/файл №1.txt")
        self.assertEqual((nested.status_code, nested.content), (200, b"unicode ok"))

    def test_direct_directory_url_lists_contents(self):
        response = self.client.get("/Папка з пробілом/")
        self.assertEqual(response.status_code, 200)
        self.assertIn("файл №1.txt", response.text)
        self.assertIn("%D0%9F%D0%B0%D0%BF%D0%BA%D0%B0", response.text)

    # --- завантаження
    def test_download_full(self):
        r = self.client.get("/download", params={"path": "hello.txt"})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.content, bytes(range(256)) * 4)
        self.assertEqual(r.headers["content-length"], "1024")
        self.assertEqual(r.headers["content-type"], "application/octet-stream")
        self.assertEqual(r.headers["accept-ranges"], "bytes")
        self.assertTrue(r.headers["content-disposition"].startswith("attachment;"))

    def test_download_unicode_filename_header(self):
        r = self.client.get("/download", params={"path": "Папка з пробілом/файл №1.txt"})
        cd = r.headers["content-disposition"]
        self.assertIn("filename*=UTF-8''" + quote("файл №1.txt", safe=""), cd)
        self.assertNotIn("\n", cd)

    def test_download_html_is_not_rendered(self):
        (self.root / "page.html").write_text("<script>alert(1)</script>")
        r = self.client.get("/download", params={"path": "page.html"})
        self.assertEqual(r.headers["content-type"], "application/octet-stream")
        self.assertTrue(r.headers["content-disposition"].startswith("attachment"))

    def test_zero_byte_file(self):
        r = self.client.get("/download", params={"path": "zero.bin"})
        self.assertEqual((r.status_code, r.content), (200, b""))

    def test_head(self):
        r = self.client.head("/download", params={"path": "hello.txt"})
        self.assertEqual((r.status_code, r.content), (200, b""))
        self.assertEqual(r.headers["content-length"], "1024")

    # --- Range
    def test_range_partial(self):
        data = bytes(range(256)) * 4
        r = self.client.get("/download", params={"path": "hello.txt"}, headers={"Range": "bytes=10-19"})
        self.assertEqual(r.status_code, 206)
        self.assertEqual(r.content, data[10:20])
        self.assertEqual(r.headers["content-range"], "bytes 10-19/1024")
        self.assertEqual(r.headers["content-length"], "10")

    def test_range_open_ended_and_suffix(self):
        data = bytes(range(256)) * 4
        r = self.client.get("/download", params={"path": "hello.txt"}, headers={"Range": "bytes=1000-"})
        self.assertEqual((r.status_code, r.content), (206, data[1000:]))
        r = self.client.get("/download", params={"path": "hello.txt"}, headers={"Range": "bytes=-24"})
        self.assertEqual((r.status_code, r.content), (206, data[-24:]))
        r = self.client.get("/download", params={"path": "hello.txt"}, headers={"Range": "bytes=1000-99999"})
        self.assertEqual(r.headers["content-range"], "bytes 1000-1023/1024")

    def test_range_invalid_gives_416(self):
        for header in ("bytes=2000-3000", "bytes=20-10", "bytes=abc", "bytes=0-1,5-6", "bytes=-0", "bytes=1024-"):
            with self.subTest(header=header):
                r = self.client.get("/download", params={"path": "hello.txt"}, headers={"Range": header})
                self.assertEqual(r.status_code, 416)
                self.assertEqual(r.headers["content-range"], "bytes */1024")

    def test_range_unknown_unit_ignored(self):
        r = self.client.get("/download", params={"path": "hello.txt"}, headers={"Range": "pages=1-2"})
        self.assertEqual((r.status_code, len(r.content)), (200, 1024))

    def test_range_on_empty_file(self):
        r = self.client.get("/download", params={"path": "zero.bin"}, headers={"Range": "bytes=0-0"})
        self.assertEqual(r.status_code, 416)

    # --- 500
    def test_unhandled_error_hides_traceback(self):
        client = TestClient(self.client.app, raise_server_exceptions=False)

        def boom(*a, **k):
            raise RuntimeError("SECRET-INTERNAL-DETAIL")

        self.client.app.state.fs.list_dir = boom
        with self.assertLogs("mirrorbox.http", level="ERROR"):
            r = client.get("/")
        self.assertEqual(r.status_code, 500)
        self.assertNotIn("SECRET-INTERNAL-DETAIL", r.text)
        self.assertNotIn("Traceback", r.text)

    def test_missing_root_gives_500_page(self):
        settings = Settings.model_validate({"filesystem": {"root_directory": str(self.root / "gone")}})
        client = TestClient(create_app(settings))
        r = client.get("/")
        self.assertEqual(r.status_code, 500)
        self.assertNotIn(str(self.root), r.text)


class ApiFollowSymlinksTests(ApiTests):
    """Той самий набір, але з follow_symlinks=true: вихід за корінь усе одно заборонений."""

    follow_symlinks = True


@unittest.skipUnless(HAVE_DEPS, "fastapi/httpx не встановлено")
class UrlPrefixTests(unittest.TestCase):
    def test_links_use_prefix(self):
        with tempfile.TemporaryDirectory() as tmp:
            Path(tmp, "a.txt").write_text("x")
            settings = Settings.model_validate({"filesystem": {"root_directory": tmp}, "app": {"url_prefix": "/files"}})
            html = TestClient(create_app(settings)).get("/").text
            self.assertIn('href="/files/static/css/style.css"', html)
            self.assertIn("/files/a.txt", html)


if __name__ == "__main__":
    unittest.main()
