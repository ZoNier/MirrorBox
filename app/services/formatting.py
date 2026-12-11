"""Форматування розмірів і дат для відображення."""

from __future__ import annotations

from datetime import datetime, timezone

_UNITS = ("B", "KiB", "MiB", "GiB", "TiB", "PiB")


def human_size(size: int) -> str:
    value = float(size)
    for unit in _UNITS:
        if value < 1024 or unit == _UNITS[-1]:
            if unit == "B":
                return f"{int(value)} B"
            return f"{value:.1f} {unit}"
        value /= 1024
    return f"{size} B"  # недосяжно, для типізатора


def format_mtime(mtime: float) -> tuple[str, str]:
    """Повертає ``(ISO-8601 UTC, 'YYYY-MM-DD HH:MM')``; при помилці — порожні рядки."""
    try:
        dt = datetime.fromtimestamp(mtime, tz=timezone.utc)
    except (OverflowError, OSError, ValueError):
        return "", "—"
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ"), dt.strftime("%Y-%m-%d %H:%M")
