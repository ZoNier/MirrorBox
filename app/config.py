"""Завантаження та валідація конфігурації (JSON + Pydantic)."""

from __future__ import annotations

import json
import logging
import os
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

DEFAULT_CONFIG_PATH = "/etc/mirrorbox/settings.json"
CONFIG_ENV_VAR = "MIRRORBOX_CONFIG"

log = logging.getLogger("mirrorbox.config")


class ConfigError(Exception):
    """Зрозуміла людині помилка конфігурації."""


class AppSettings(BaseModel):
    model_config = ConfigDict(extra="ignore")

    host: str = "127.0.0.1"
    port: int = Field(default=8765, ge=1, le=65535)
    log_level: Literal["critical", "error", "warning", "info", "debug", "trace"] = "info"
    # Префікс URL, якщо застосунок опубліковано під підшляхом (напр. "/files").
    # Reverse proxy має сам прибирати префікс перед передачею запиту.
    url_prefix: str = ""

    @field_validator("host")
    @classmethod
    def _host_not_empty(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("must not be empty")
        return v

    @field_validator("log_level", mode="before")
    @classmethod
    def _lower_level(cls, v):
        return v.strip().lower() if isinstance(v, str) else v

    @field_validator("url_prefix")
    @classmethod
    def _normalize_prefix(cls, v: str) -> str:
        v = v.strip().rstrip("/")
        if not v:
            return ""
        if not v.startswith("/") or any(c in v for c in " ?#\\\"'<>"):
            raise ValueError("must look like '/files' (leading slash, no spaces or special characters)")
        return v


class FilesystemSettings(BaseModel):
    model_config = ConfigDict(extra="ignore")

    root_directory: str = "/mnt/mirrorbox"
    show_hidden: bool = False
    follow_symlinks: bool = False

    @field_validator("root_directory")
    @classmethod
    def _absolute(cls, v: str) -> str:
        v = v.strip()
        if not v or not os.path.isabs(v):
            raise ValueError("must be an absolute path such as '/mnt/mirrorbox'")
        if "\x00" in v:
            raise ValueError("must not contain NUL characters")
        return v


class UISettings(BaseModel):
    model_config = ConfigDict(extra="ignore")

    default_theme: Literal["dark", "light"] = "dark"
    default_language: Literal["auto", "uk", "en"] = "auto"

    @field_validator("default_theme", "default_language", mode="before")
    @classmethod
    def _lower(cls, v):
        return v.strip().lower() if isinstance(v, str) else v


class Settings(BaseModel):
    model_config = ConfigDict(extra="ignore")

    app: AppSettings = Field(default_factory=AppSettings)
    filesystem: FilesystemSettings = Field(default_factory=FilesystemSettings)
    ui: UISettings = Field(default_factory=UISettings)


def _format_validation_error(exc: ValidationError) -> str:
    lines = []
    for err in exc.errors():
        loc = ".".join(str(p) for p in err["loc"]) or "<root>"
        lines.append(f"  - {loc}: {err['msg']}")
    return "\n".join(lines)


def load_settings(path: str | os.PathLike[str] | None = None) -> Settings:
    """Читає конфігурацію.

    Порядок вибору файлу: аргумент ``path`` → ``$MIRRORBOX_CONFIG`` →
    ``/etc/mirrorbox/settings.json``. Якщо файл явно вказано, але його немає —
    це помилка. Якщо немає стандартного файлу — застосовуються безпечні defaults.
    """
    explicit = path or os.environ.get(CONFIG_ENV_VAR)
    config_path = Path(explicit or DEFAULT_CONFIG_PATH)

    if not config_path.is_file():
        if explicit:
            raise ConfigError(f"configuration file not found: {config_path}")
        log.warning("configuration file %s not found, using defaults", config_path)
        return Settings()

    try:
        raw = config_path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise ConfigError(f"cannot read {config_path}: {exc}") from exc

    try:
        data = json.loads(raw) if raw.strip() else {}
    except json.JSONDecodeError as exc:
        raise ConfigError(
            f"{config_path} is not valid JSON (line {exc.lineno}, column {exc.colno}): {exc.msg}"
        ) from exc
    if not isinstance(data, dict):
        raise ConfigError(f"{config_path}: top-level value must be a JSON object")

    try:
        return Settings.model_validate(data)
    except ValidationError as exc:
        raise ConfigError(f"invalid configuration in {config_path}:\n{_format_validation_error(exc)}") from exc
