"""Груба класифікація файлів за розширенням (лише для відображення)."""

from __future__ import annotations

import os

_GROUPS: dict[str, set[str]] = {
    "image": {".jpg", ".jpeg", ".png", ".gif", ".webp", ".svg", ".bmp", ".tif", ".tiff", ".heic", ".avif", ".ico"},
    "video": {".mp4", ".mkv", ".avi", ".mov", ".webm", ".flv", ".wmv", ".m4v", ".ts"},
    "audio": {".mp3", ".flac", ".wav", ".ogg", ".opus", ".m4a", ".aac", ".wma"},
    "archive": {".zip", ".tar", ".gz", ".tgz", ".bz2", ".xz", ".7z", ".rar", ".zst", ".iso", ".img", ".deb"},
    "document": {".pdf", ".doc", ".docx", ".odt", ".xls", ".xlsx", ".ods", ".ppt", ".pptx", ".odp", ".epub", ".rtf"},
    "text": {".txt", ".md", ".log", ".csv", ".ini", ".conf", ".cfg"},
    "code": {".py", ".js", ".json", ".yml", ".yaml", ".toml", ".sh", ".c", ".h", ".cpp", ".go", ".rs", ".java", ".html", ".css", ".xml", ".sql"},
}
_BY_EXT = {ext: kind for kind, exts in _GROUPS.items() for ext in exts}

TYPE_LABELS = {
    "dir": "Folder",
    "image": "Image",
    "video": "Video",
    "audio": "Audio",
    "archive": "Archive",
    "document": "Document",
    "text": "Text",
    "code": "Code",
    "file": "File",
}


def file_type(name: str, is_dir: bool) -> str:
    if is_dir:
        return "dir"
    return _BY_EXT.get(os.path.splitext(name)[1].lower(), "file")
