"""HTTP-маршрути: перегляд каталогів, завантаження файлів, healthz."""

from __future__ import annotations

import re
from email.utils import formatdate
import stat
from urllib.parse import quote

import anyio.to_thread
from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, JSONResponse, Response, StreamingResponse

from app import __version__
from app.routes.errors import render_error
from app.services.filesystem import OpenedFile
from app.services.ranges import RangeNotSatisfiable, parse_range
from app.services.templating import build_index_context, normalize_sort

CHUNK_SIZE = 256 * 1024

_UNSAFE_ASCII = re.compile(r'[^\x20-\x7e]|["\\%;]')


def content_disposition(name: str) -> str:
    """Безпечний Content-Disposition: ASCII-fallback + RFC 5987 ``filename*``."""
    fallback = _UNSAFE_ASCII.sub("_", name).strip() or "download"
    return f"attachment; filename=\"{fallback}\"; filename*=UTF-8''{quote(name, safe='')}"


async def _stream(opened: OpenedFile, start: int, length: int):
    """Читає файл шматками у thread pool, не блокуючи event loop."""
    try:
        opened.file.seek(start)
        remaining = length
        while remaining > 0:
            chunk = await anyio.to_thread.run_sync(opened.file.read, min(CHUNK_SIZE, remaining))
            if not chunk:
                break
            remaining -= len(chunk)
            yield chunk
    finally:
        opened.close()


def build_router() -> APIRouter:
    router = APIRouter()

    @router.get("/", response_class=HTMLResponse)
    def index(request: Request, path: str = "", sort: str = "name", order: str = "asc"):
        state = request.app.state
        sort, order = normalize_sort(sort, order)
        listing = state.fs.list_dir(path, sort, order)
        context = build_index_context(
            prefix=state.settings.app.url_prefix,
            listing=listing,
            sort=sort,
            order=order,
            theme=state.settings.ui.default_theme,
            default_language=state.settings.ui.default_language,
        )
        html = state.templates.get_template("index.html").render(**context)
        return HTMLResponse(html, headers={"Cache-Control": "no-cache"})

    def stream_file(request: Request, path: str):
        opened = request.app.state.fs.open_file(path)
        try:
            try:
                byte_range = parse_range(request.headers.get("range"), opened.size)
            except RangeNotSatisfiable:
                opened.close()
                return render_error(request, 416, headers={"Content-Range": f"bytes */{opened.size}"})

            headers = {
                "Accept-Ranges": "bytes",
                "Content-Disposition": content_disposition(opened.name),
                "Last-Modified": formatdate(opened.mtime, usegmt=True),
                "ETag": f'W/"{opened.size:x}-{opened.mtime_ns:x}"',
                "Cache-Control": "no-cache",
                "X-Content-Type-Options": "nosniff",
            }
            if byte_range is None:
                status, start, length = 200, 0, opened.size
            else:
                start, end = byte_range
                length = end - start + 1
                status = 206
                headers["Content-Range"] = f"bytes {start}-{end}/{opened.size}"
            headers["Content-Length"] = str(length)

            if request.method == "HEAD":
                opened.close()
                return Response(status_code=status, headers=headers, media_type="application/octet-stream")
        except BaseException:
            opened.close()
            raise
        return StreamingResponse(
            _stream(opened, start, length),
            status_code=status,
            headers=headers,
            media_type="application/octet-stream",
        )

    @router.api_route("/download", methods=["GET", "HEAD"])
    def download(request: Request, path: str = ""):
        # Backward compatibility for existing links.
        return stream_file(request, path)

    @router.get("/robots.txt", include_in_schema=False)
    def robots_txt():
        return Response(
            "User-agent: *\\nDisallow: /\\n",
            media_type="text/plain",
            headers={"Cache-Control": "no-cache"},
        )

    @router.get("/healthz")
    def healthz():
        return JSONResponse({"status": "ok", "version": __version__}, headers={"Cache-Control": "no-store"})

    @router.api_route("/{file_path:path}", methods=["GET", "HEAD"])
    def direct_file(request: Request, file_path: str, sort: str = "name", order: str = "asc"):
        # Direct filesystem URL: /file.txt or /folder/file.txt.
        # Directories render the listing at their clean path, retaining sort state.
        resolved = request.app.state.fs.resolve(file_path)
        if stat.S_ISDIR(resolved.st.st_mode):
            state = request.app.state
            sort, order = normalize_sort(sort, order)
            listing = state.fs.list_dir(file_path, sort, order)
            context = build_index_context(
                prefix=state.settings.app.url_prefix,
                listing=listing,
                sort=sort,
                order=order,
                theme=state.settings.ui.default_theme,
                default_language=state.settings.ui.default_language,
            )
            html = state.templates.get_template("index.html").render(**context)
            return HTMLResponse(html, headers={"Cache-Control": "no-cache"})
        return stream_file(request, file_path)

    return router
