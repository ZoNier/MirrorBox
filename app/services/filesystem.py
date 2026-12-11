"""Централізований та єдиний шар доступу до файлової системи.

Усі операції читання проходять через :class:`FileSystemService`. Сервіс:

* приймає лише шлях, відносний до кореня, і ніколи не довіряє клієнту;
* відхиляє ``..``, абсолютні шляхи, NUL-байти та надто довгі шляхи;
* проходить шлях покомпонентно через ``lstat`` — symlink або забороняється,
  або (``follow_symlinks``) розв'язується і перевіряється на вихід за корінь;
* повторно перевіряє фінальний ``realpath`` та ``(st_dev, st_ino)`` відкритого
  дескриптора (захист від підміни між перевіркою і відкриттям);
* не має жодних операцій запису.
"""

from __future__ import annotations

import errno
import logging
import os
import stat
from dataclasses import dataclass
from typing import BinaryIO

from app.models.entries import Entry, FileInfo, Listing

log = logging.getLogger("mirrorbox.fs")

MAX_PATH_LENGTH = 4096
SORT_FIELDS = ("name", "size", "date")


class FsError(Exception):
    """Базова помилка файлового сервісу. ``public_message`` безпечне для показу."""

    status = 500
    public_message = "Internal server error"

    def __init__(self, detail: str = "") -> None:
        super().__init__(detail or self.public_message)
        self.detail = detail or self.public_message


class InvalidPathError(FsError):
    status = 400
    public_message = "Invalid path"


class ForbiddenError(FsError):
    status = 403
    public_message = "Access denied"


class NotFoundError(FsError):
    status = 404
    public_message = "Not found"


class NotDirectoryError(FsError):
    status = 400
    public_message = "Not a directory"


class IsDirectoryError(FsError):
    status = 400
    public_message = "Not a file"


class RootUnavailableError(FsError):
    status = 500
    public_message = "The root directory is unavailable"


@dataclass(frozen=True, slots=True)
class Resolved:
    path: str  # реальний абсолютний шлях усередині кореня
    rel: str  # нормалізований відносний шлях
    st: os.stat_result


@dataclass(slots=True)
class OpenedFile:
    file: BinaryIO
    name: str
    size: int
    mtime: float
    mtime_ns: int

    def close(self) -> None:
        self.file.close()


def _inside(root: str, candidate: str) -> bool:
    try:
        return os.path.commonpath([root, candidate]) == root
    except ValueError:
        return False


def _map_oserror(exc: OSError) -> FsError:
    if isinstance(exc, PermissionError):
        return ForbiddenError("permission denied")
    if isinstance(exc, (FileNotFoundError, NotADirectoryError)):
        return NotFoundError(str(exc.strerror or "not found"))
    if exc.errno in (errno.ENAMETOOLONG,):
        return NotFoundError("name too long")
    if exc.errno in (errno.ELOOP,):
        return ForbiddenError("symlink loop or symlink not allowed")
    return FsError(f"os error: {exc.strerror}")


class FileSystemService:
    def __init__(
        self,
        root: str,
        *,
        show_hidden: bool = False,
        follow_symlinks: bool = False,
    ) -> None:
        self._root = str(root)
        self._show_hidden = show_hidden
        self._follow = follow_symlinks

    # ------------------------------------------------------------------ root
    @property
    def root_real(self) -> str:
        real = os.path.realpath(self._root)
        if not os.path.isdir(real):
            raise RootUnavailableError(f"root directory is not available: {self._root!r}")
        return real

    # --------------------------------------------------------------- parsing
    @staticmethod
    def split_path(rel: str | None) -> list[str]:
        """Перетворює клієнтський шлях у список безпечних компонентів."""
        rel = rel or ""
        if len(rel) > MAX_PATH_LENGTH:
            raise InvalidPathError("path too long")
        if "\x00" in rel:
            raise InvalidPathError("NUL byte in path")
        if rel.startswith("/"):
            raise ForbiddenError("absolute paths are not allowed")
        parts = [p for p in rel.split("/") if p not in ("", ".")]
        if any(p == ".." for p in parts):
            raise ForbiddenError("path traversal is not allowed")
        return parts

    # ------------------------------------------------------------- resolving
    def resolve(self, rel: str | None) -> Resolved:
        parts = self.split_path(rel)
        root = self.root_real
        current = root
        for part in parts:
            if not self._show_hidden and part.startswith("."):
                raise NotFoundError("hidden entry")
            candidate = os.path.join(current, part)
            try:
                lst = os.lstat(candidate)
            except OSError as exc:
                raise _map_oserror(exc) from exc
            if stat.S_ISLNK(lst.st_mode):
                if not self._follow:
                    raise ForbiddenError("symlinks are not allowed")
                try:
                    target = os.path.realpath(candidate, strict=True)
                except OSError as exc:
                    raise _map_oserror(exc) from exc
                if not _inside(root, target):
                    raise ForbiddenError("symlink escapes the root directory")
                current = target
            else:
                current = candidate
        real = os.path.realpath(current)
        if not _inside(root, real):
            raise ForbiddenError("path escapes the root directory")
        try:
            st = os.stat(real)
        except OSError as exc:
            raise _map_oserror(exc) from exc
        return Resolved(path=real, rel="/".join(parts), st=st)

    # --------------------------------------------------------------- listing
    def list_dir(self, rel: str | None, sort: str = "name", order: str = "asc") -> Listing:
        resolved = self.resolve(rel)
        if not stat.S_ISDIR(resolved.st.st_mode):
            raise NotDirectoryError("path is not a directory")
        root = self.root_real
        entries: list[Entry] = []
        try:
            with os.scandir(resolved.path) as it:
                for de in it:
                    name = de.name
                    if not self._show_hidden and name.startswith("."):
                        continue
                    try:
                        name.encode("utf-8")
                    except UnicodeEncodeError:
                        continue  # ім'я, яке неможливо безпечно віддати клієнту
                    try:
                        if de.is_symlink():
                            if not self._follow:
                                continue
                            real = os.path.realpath(de.path, strict=True)
                            if not _inside(root, real):
                                continue
                            st = os.stat(real)
                        else:
                            st = de.stat(follow_symlinks=False)
                    except OSError:
                        continue  # зламане посилання, зникнув під час читання тощо
                    mode = st.st_mode
                    if stat.S_ISDIR(mode):
                        entries.append(Entry(name, True, 0, st.st_mtime))
                    elif stat.S_ISREG(mode):
                        entries.append(Entry(name, False, st.st_size, st.st_mtime))
                    # сокети, FIFO, пристрої навмисно пропускаються
        except OSError as exc:
            raise _map_oserror(exc) from exc
        return Listing(rel=resolved.rel, entries=self.sort_entries(entries, sort, order))

    @staticmethod
    def sort_entries(entries: list[Entry], sort: str, order: str) -> list[Entry]:
        reverse = order == "desc"
        dirs = [e for e in entries if e.is_dir]
        files = [e for e in entries if not e.is_dir]

        def by_name(e: Entry):
            return (e.name.casefold(), e.name)

        if sort == "size":
            dirs.sort(key=by_name, reverse=reverse)  # у каталогів розміру немає
            files.sort(key=lambda e: (e.size, e.name.casefold(), e.name), reverse=reverse)
        elif sort == "date":
            dirs.sort(key=lambda e: (e.mtime, e.name.casefold(), e.name), reverse=reverse)
            files.sort(key=lambda e: (e.mtime, e.name.casefold(), e.name), reverse=reverse)
        else:
            dirs.sort(key=by_name, reverse=reverse)
            files.sort(key=by_name, reverse=reverse)
        return dirs + files  # каталоги завжди першими

    # ----------------------------------------------------------------- files
    def stat_file(self, rel: str | None) -> FileInfo:
        resolved = self.resolve(rel)
        if stat.S_ISDIR(resolved.st.st_mode):
            raise IsDirectoryError("path is a directory")
        if not stat.S_ISREG(resolved.st.st_mode):
            raise NotFoundError("not a regular file")
        return FileInfo(
            rel=resolved.rel,
            name=os.path.basename(resolved.path),
            size=resolved.st.st_size,
            mtime=resolved.st.st_mtime,
        )

    def open_file(self, rel: str | None) -> OpenedFile:
        """Відкриває звичайний файл на читання (без завантаження в RAM)."""
        resolved = self.resolve(rel)
        if stat.S_ISDIR(resolved.st.st_mode):
            raise IsDirectoryError("path is a directory")
        if not stat.S_ISREG(resolved.st.st_mode):
            raise NotFoundError("not a regular file")
        flags = (
            os.O_RDONLY
            | getattr(os, "O_CLOEXEC", 0)
            | getattr(os, "O_NOFOLLOW", 0)
            | getattr(os, "O_NONBLOCK", 0)
        )
        try:
            fd = os.open(resolved.path, flags)
        except OSError as exc:
            raise _map_oserror(exc) from exc
        try:
            fst = os.fstat(fd)
            if (
                not stat.S_ISREG(fst.st_mode)
                or (fst.st_dev, fst.st_ino) != (resolved.st.st_dev, resolved.st.st_ino)
            ):
                raise ForbiddenError("file changed while opening")
            fileobj = os.fdopen(fd, "rb", buffering=0)
        except BaseException:
            os.close(fd)
            raise
        return OpenedFile(
            file=fileobj,
            name=os.path.basename(resolved.path),
            size=fst.st_size,
            mtime=fst.st_mtime,
            mtime_ns=fst.st_mtime_ns,
        )
