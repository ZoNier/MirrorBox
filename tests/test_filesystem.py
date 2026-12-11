"""Тести filesystem-сервісу: безпека шляхів, symlink, сортування, файли."""

from __future__ import annotations

import os
import stat
import tempfile
import unittest
from pathlib import Path

from app.services.filesystem import (
    FileSystemService,
    ForbiddenError,
    InvalidPathError,
    IsDirectoryError,
    NotDirectoryError,
    NotFoundError,
    RootUnavailableError,
)


class FsTestCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        base = Path(self._tmp.name).resolve()
        self.root = base / "root"
        self.outside = base / "outside"
        self.root.mkdir()
        self.outside.mkdir()
        (self.outside / "secret.txt").write_text("secret")
        (self.root / "hello.txt").write_text("hello")
        (self.root / "docs").mkdir()
        (self.root / "docs" / "a.txt").write_text("a")
        (self.root / "empty").mkdir()
        (self.root / ".hidden").write_text("h")

    def fs(self, **kw):
        return FileSystemService(str(self.root), **kw)


class PathSafetyTests(FsTestCase):
    def test_traversal_variants_forbidden(self):
        fs = self.fs()
        for bad in ["..", "../outside", "docs/../../outside/secret.txt", "a/../b", "./../x", "docs/.."]:
            with self.subTest(path=bad), self.assertRaises(ForbiddenError):
                fs.resolve(bad)

    def test_absolute_paths_forbidden(self):
        fs = self.fs()
        for bad in ["/etc/passwd", f"/{self.outside}", "//etc/passwd", "/"]:
            with self.subTest(path=bad), self.assertRaises(ForbiddenError):
                fs.resolve(bad)

    def test_url_encoded_traversal_is_just_a_name(self):
        # Starlette декодує %2e%2e один раз; подвійне кодування лишається літералом
        fs = self.fs()
        for bad in ["%2e%2e", "%2e%2e/%2e%2e", "..%2f..%2foutside", "%252e%252e"]:
            with self.subTest(path=bad), self.assertRaises(NotFoundError):
                fs.resolve(bad)

    def test_nul_and_too_long(self):
        fs = self.fs()
        with self.assertRaises(InvalidPathError):
            fs.resolve("hello.txt\x00.png")
        with self.assertRaises(InvalidPathError):
            fs.resolve("a/" * 3000)
        with self.assertRaises(NotFoundError):
            fs.resolve("x" * 300)  # ім'я довше за NAME_MAX

    def test_dot_and_empty_segments_normalised(self):
        res = self.fs().resolve("./docs//./a.txt")
        self.assertEqual(res.rel, "docs/a.txt")
        self.assertEqual(self.fs().resolve("").rel, "")
        self.assertEqual(self.fs().resolve(None).rel, "")

    def test_missing_and_file_as_dir(self):
        fs = self.fs()
        with self.assertRaises(NotFoundError):
            fs.resolve("nope")
        with self.assertRaises(NotFoundError):
            fs.resolve("hello.txt/child")  # ENOTDIR
        with self.assertRaises(NotDirectoryError):
            fs.list_dir("hello.txt")
        with self.assertRaises(IsDirectoryError):
            fs.open_file("docs")

    def test_root_unavailable(self):
        fs = FileSystemService(str(self.root / "missing"))
        with self.assertRaises(RootUnavailableError):
            fs.list_dir("")


class SymlinkTests(FsTestCase):
    def setUp(self):
        super().setUp()
        os.symlink(self.outside, self.root / "escape_dir")
        os.symlink(self.outside / "secret.txt", self.root / "escape_file")
        os.symlink(self.root / "hello.txt", self.root / "inside_link")
        os.symlink(self.root / "nonexistent", self.root / "broken")
        os.symlink("../../outside", self.root / "docs" / "rel_escape")  # відносне посилання за межі кореня

    def test_symlinks_forbidden_by_default(self):
        fs = self.fs()
        for p in ["escape_dir", "escape_file", "escape_dir/secret.txt", "inside_link", "docs/rel_escape/secret.txt"]:
            with self.subTest(path=p), self.assertRaises(ForbiddenError):
                fs.resolve(p)

    def test_symlinks_hidden_from_listing_by_default(self):
        names = {e.name for e in self.fs().list_dir("").entries}
        self.assertEqual(names, {"hello.txt", "docs", "empty"})

    def test_follow_symlinks_still_blocks_escape(self):
        fs = self.fs(follow_symlinks=True)
        for p in ["escape_dir", "escape_file", "escape_dir/secret.txt", "docs/rel_escape/secret.txt"]:
            with self.subTest(path=p), self.assertRaises(ForbiddenError):
                fs.resolve(p)
        names = {e.name for e in fs.list_dir("").entries}
        self.assertIn("inside_link", names)
        self.assertNotIn("escape_dir", names)
        self.assertNotIn("escape_file", names)
        self.assertNotIn("broken", names)  # зламане посилання пропущено

    def test_follow_symlinks_allows_inside_target(self):
        fs = self.fs(follow_symlinks=True)
        with fs.open_file("inside_link").file as f:
            self.assertEqual(f.read(), b"hello")

    def test_symlinked_root_is_allowed(self):
        link = Path(self._tmp.name) / "rootlink"
        os.symlink(self.root, link)
        fs = FileSystemService(str(link))
        self.assertEqual({e.name for e in fs.list_dir("").entries}, {"hello.txt", "docs", "empty"})
        with self.assertRaises(ForbiddenError):
            fs.resolve("../outside")

    def test_sibling_prefix_directory_not_inside(self):
        sibling = Path(self._tmp.name) / "root-evil"
        sibling.mkdir()
        (sibling / "x").write_text("x")
        os.symlink(sibling, self.root / "evil")
        with self.assertRaises(ForbiddenError):
            self.fs(follow_symlinks=True).resolve("evil/x")


class ListingTests(FsTestCase):
    def test_empty_directory(self):
        self.assertEqual(self.fs().list_dir("empty").entries, [])

    def test_hidden_files(self):
        self.assertNotIn(".hidden", {e.name for e in self.fs().list_dir("").entries})
        with self.assertRaises(NotFoundError):
            self.fs().resolve(".hidden")
        self.assertIn(".hidden", {e.name for e in self.fs(show_hidden=True).list_dir("").entries})

    def test_unicode_and_spaces(self):
        for name in ["Привіт світ.txt", "файл з пробілами.md", "ємність ёж.bin", "emoji 😀.txt", "a&b=c#d?.txt"]:
            (self.root / name).write_text("x")
        fs = self.fs()
        names = {e.name for e in fs.list_dir("").entries}
        for name in ["Привіт світ.txt", "ємність ёж.bin", "emoji 😀.txt", "a&b=c#d?.txt"]:
            self.assertIn(name, names)
            self.assertEqual(fs.stat_file(name).name, name)
        (self.root / "Тека з пробілом").mkdir()
        (self.root / "Тека з пробілом" / "внутрішній.txt").write_text("1")
        self.assertEqual([e.name for e in fs.list_dir("Тека з пробілом").entries], ["внутрішній.txt"])

    def test_special_files_skipped(self):
        os.mkfifo(self.root / "pipe")
        self.assertNotIn("pipe", {e.name for e in self.fs().list_dir("").entries})
        with self.assertRaises(NotFoundError):
            self.fs().open_file("pipe")

    def test_sorting(self):
        for name, size, mtime in [("b.txt", 10, 3000), ("A.txt", 300, 1000), ("c.txt", 5, 2000)]:
            p = self.root / name
            p.write_bytes(b"x" * size)
            os.utime(p, (mtime, mtime))
        fs = self.fs()

        def order(sort, order_):
            return [e.name for e in fs.list_dir("", sort, order_).entries if not e.is_dir and e.name.endswith(".txt") and e.name != "hello.txt"]

        self.assertEqual(order("name", "asc"), ["A.txt", "b.txt", "c.txt"])
        self.assertEqual(order("name", "desc"), ["c.txt", "b.txt", "A.txt"])
        self.assertEqual(order("size", "asc"), ["c.txt", "b.txt", "A.txt"])
        self.assertEqual(order("size", "desc"), ["A.txt", "b.txt", "c.txt"])
        self.assertEqual(order("date", "asc"), ["A.txt", "c.txt", "b.txt"])
        self.assertEqual(order("date", "desc"), ["b.txt", "c.txt", "A.txt"])
        # каталоги завжди першими
        for s in ("name", "size", "date"):
            for o in ("asc", "desc"):
                entries = fs.list_dir("", s, o).entries
                flags = [e.is_dir for e in entries]
                self.assertEqual(flags, sorted(flags, reverse=True))

    @unittest.skipIf(os.geteuid() == 0, "root ігнорує права доступу")
    def test_permission_denied(self):
        locked = self.root / "locked"
        locked.mkdir()
        (locked / "f").write_text("x")
        locked.chmod(0)
        secret = self.root / "secret.bin"
        secret.write_text("x")
        secret.chmod(0)
        self.addCleanup(locked.chmod, stat.S_IRWXU)
        fs = self.fs()
        with self.assertRaises(ForbiddenError):
            fs.list_dir("locked")
        with self.assertRaises(ForbiddenError):
            fs.resolve("locked/f")
        with self.assertRaises(ForbiddenError):
            fs.open_file("secret.bin")


class OpenFileTests(FsTestCase):
    def test_open_and_stream_large_file_without_loading_all(self):
        big = self.root / "big.bin"
        with open(big, "wb") as f:
            f.truncate(50 * 1024 * 1024)  # sparse, 50 MiB
        opened = self.fs().open_file("big.bin")
        try:
            self.assertEqual(opened.size, 50 * 1024 * 1024)
            opened.file.seek(10)
            self.assertEqual(len(opened.file.read(1024)), 1024)
        finally:
            opened.close()

    def test_open_rejects_swapped_inode(self):
        fs = self.fs()
        res = fs.resolve("hello.txt")  # «перевірка» шляху
        replacement = self.root / "replacement.tmp"
        replacement.write_text("replacement")  # створюємо до видалення — інший inode
        os.replace(replacement, self.root / "hello.txt")  # «підміна» між перевіркою і відкриттям
        original = fs.resolve
        fs.resolve = lambda rel: res  # type: ignore[assignment]
        try:
            with self.assertRaises(ForbiddenError):
                fs.open_file("hello.txt")
        finally:
            fs.resolve = original  # type: ignore[assignment]

    def test_no_write_api(self):
        public = {n for n in dir(FileSystemService) if not n.startswith("_")}
        for forbidden in ("write", "delete", "remove", "rename", "mkdir", "chmod", "upload", "save", "unlink"):
            self.assertFalse(any(forbidden in n for n in public), forbidden)


if __name__ == "__main__":
    unittest.main()
