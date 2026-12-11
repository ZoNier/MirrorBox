"""Прості моделі даних, які повертає filesystem-сервіс."""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True, slots=True)
class Entry:
    name: str
    is_dir: bool
    size: int
    mtime: float


@dataclass(frozen=True, slots=True)
class Listing:
    """Вміст каталогу. ``rel`` — нормалізований шлях відносно кореня ('' = корінь)."""

    rel: str
    entries: list[Entry] = field(default_factory=list)


@dataclass(frozen=True, slots=True)
class FileInfo:
    rel: str
    name: str
    size: int
    mtime: float
