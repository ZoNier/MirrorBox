"""Фабрика FastAPI-застосунку. Жодних побічних ефектів під час імпорту."""

from __future__ import annotations

import logging
from pathlib import Path

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from starlette.datastructures import MutableHeaders

from app import __version__
from app.config import Settings, load_settings
from app.routes.browser import build_router
from app.routes.errors import register_error_handlers
from app.services.filesystem import FileSystemService, FsError
from app.services.templating import build_environment

log = logging.getLogger("mirrorbox")

STATIC_DIR = Path(__file__).resolve().parent / "static"

SECURITY_HEADERS = {
    "Content-Security-Policy": (
        "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' data:; "
        "base-uri 'none'; form-action 'none'; frame-ancestors 'none'"
    ),
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Cross-Origin-Resource-Policy": "same-origin",
}


class SecurityHeadersMiddleware:
    """Мінімальний ASGI-middleware: додає безпечні заголовки без буферизації тіла."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        async def send_with_headers(message):
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                for key, value in SECURITY_HEADERS.items():
                    headers.setdefault(key, value)
            await send(message)

        await self.app(scope, receive, send_with_headers)


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or load_settings()
    app = FastAPI(
        title="MirrorBox",
        version=__version__,
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )
    app.state.settings = settings
    app.state.fs = FileSystemService(
        settings.filesystem.root_directory,
        show_hidden=settings.filesystem.show_hidden,
        follow_symlinks=settings.filesystem.follow_symlinks,
    )
    app.state.templates = build_environment()

    try:
        root = app.state.fs.root_real
        log.info("serving %s (read-only) as MirrorBox %s", root, __version__)
    except FsError as exc:
        log.warning("%s — requests will fail until the directory exists", exc.detail)

    app.add_middleware(SecurityHeadersMiddleware)
    register_error_handlers(app)
    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")
    app.include_router(build_router())
    return app
