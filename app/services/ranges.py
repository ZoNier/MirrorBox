"""Розбір HTTP-заголовка Range (одиничний діапазон ``bytes=``)."""

from __future__ import annotations

import re

_RANGE_RE = re.compile(r"^bytes=(\d{0,18})-(\d{0,18})$")


class RangeNotSatisfiable(Exception):
    """Діапазон некоректний або виходить за межі файлу (HTTP 416)."""


def parse_range(header: str | None, size: int) -> tuple[int, int] | None:
    """Повертає ``(start, end)`` включно, або ``None`` якщо Range не задано.

    Невідомі одиниці (не ``bytes``) ігноруються, як вимагає RFC 9110.
    Некоректний синтаксис, кілька діапазонів і діапазони поза файлом дають
    :class:`RangeNotSatisfiable`.
    """
    if header is None:
        return None
    header = header.strip()
    if not header:
        return None
    if not header.lower().startswith("bytes="):
        return None
    match = _RANGE_RE.match("bytes=" + header[6:].strip())
    if not match:
        raise RangeNotSatisfiable("malformed range")
    first, last = match.groups()
    if size <= 0:
        raise RangeNotSatisfiable("empty file")
    if first == "" and last == "":
        raise RangeNotSatisfiable("malformed range")
    if first == "":  # суфікс: останні N байтів
        length = int(last)
        if length == 0:
            raise RangeNotSatisfiable("zero-length suffix")
        return max(size - length, 0), size - 1
    start = int(first)
    if start >= size:
        raise RangeNotSatisfiable("start beyond end of file")
    end = int(last) if last != "" else size - 1
    if end < start:
        raise RangeNotSatisfiable("end before start")
    return start, min(end, size - 1)
