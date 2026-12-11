"""Обробка помилок: безпечні повідомлення користувачу, stack trace — у лог."""

from __future__ import annotations

import logging

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.services.filesystem import FsError
from app.services.templating import make_url

log = logging.getLogger("mirrorbox.http")

MESSAGES = {
    400: "Bad request",
    403: "Access denied",
    404: "Not found",
    405: "Method not allowed",
    416: "Requested range not satisfiable",
    500: "Internal server error",
}


def render_error(request: Request, status: int, message: str | None = None, headers: dict | None = None) -> HTMLResponse:
    state = request.app.state
    prefix = state.settings.app.url_prefix
    ui = state.settings.ui
    key = status if status in MESSAGES else 500
    html = state.templates.get_template("error.html").render(
        status=status,
        message=message or MESSAGES.get(status, "Error"),
        message_key=key,
        prefix=prefix,
        root_href=make_url(prefix, "/"),
        theme=ui.default_theme,
        default_language=ui.default_language,
        lang="uk" if ui.default_language == "uk" else "en",
    )
    response = HTMLResponse(html, status_code=status, headers=headers)
    response.headers["Cache-Control"] = "no-store"
    return response


def register_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(FsError)
    async def _fs_error(request: Request, exc: FsError):
        if exc.status >= 500:
            log.error("filesystem error on %r: %s", request.url.path, exc.detail)
        else:
            log.info("request rejected: %r %s -> %s (%s)", request.url.path, request.url.query, exc.status, exc.detail)
        return render_error(request, exc.status, exc.public_message)

    @app.exception_handler(StarletteHTTPException)
    async def _http_error(request: Request, exc: StarletteHTTPException):
        return render_error(request, exc.status_code, MESSAGES.get(exc.status_code, "Error"), headers=getattr(exc, "headers", None))

    @app.exception_handler(Exception)
    async def _unhandled(request: Request, exc: Exception):
        log.exception("unhandled error on %r", request.url.path)
        return render_error(request, 500)
