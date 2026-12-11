"""Jinja2-середовище та допоміжні функції побудови URL і контексту сторінок."""

from __future__ import annotations

from pathlib import Path
from urllib.parse import quote, urlencode

from jinja2 import Environment, FileSystemLoader, select_autoescape

from app import __version__
from app.models.entries import Listing
from app.services.filesystem import SORT_FIELDS
from app.services.filetypes import TYPE_LABELS, file_type
from app.services.formatting import format_mtime, human_size

TEMPLATES_DIR = Path(__file__).resolve().parent.parent / "templates"


def build_environment() -> Environment:
    return Environment(
        loader=FileSystemLoader(str(TEMPLATES_DIR)),
        autoescape=select_autoescape(["html", "xml"], default=True),
        trim_blocks=True,
        lstrip_blocks=True,
    )


def normalize_sort(sort: str | None, order: str | None) -> tuple[str, str]:
    sort = sort if sort in SORT_FIELDS else "name"
    order = order if order in ("asc", "desc") else "asc"
    return sort, order


def make_url(prefix: str, route: str, **params: str) -> str:
    """Будує URL із коректним percent-encoding (UTF-8, пробіли, кирилиця)."""
    query = urlencode({k: v for k, v in params.items() if v != ""}, quote_via=quote)
    base = f"{prefix}{route}"
    return f"{base}?{query}" if query else (base or "/")


def _join(rel: str, name: str) -> str:
    return f"{rel}/{name}" if rel else name


def build_index_context(
    *,
    prefix: str,
    listing: Listing,
    sort: str,
    order: str,
    theme: str,
    default_language: str,
) -> dict:
    rel = listing.rel
    root_href = make_url(prefix, "/")

    def nav_href(target: str) -> str:
        extra = {"sort": sort, "order": order} if (sort, order) != ("name", "asc") else {}
        route = "/" + quote(target, safe="/") if target else "/"
        if target:
            route = route.rstrip("/") + "/"
        return make_url(prefix, route, **extra)

    crumbs, acc = [], ""
    for part in [p for p in rel.split("/") if p]:
        acc = _join(acc, part)
        crumbs.append({"name": part, "href": nav_href(acc)})

    parent_href = None
    if rel:
        parent = rel.rsplit("/", 1)[0] if "/" in rel else ""
        parent_href = nav_href(parent) if parent else nav_href("")

    entries = []
    for e in listing.entries:
        target = _join(rel, e.name)
        kind = file_type(e.name, e.is_dir)
        iso, text = format_mtime(e.mtime)
        entries.append(
            {
                "name": e.name,
                "is_dir": e.is_dir,
                "type_key": kind,
                "type_label": TYPE_LABELS[kind],
                "size_text": "—" if e.is_dir else human_size(e.size),
                "mtime_iso": iso,
                "mtime_text": text,
                "href": nav_href(target) if e.is_dir else make_url(prefix, "/" + quote(target, safe="/")),
            }
        )

    sort_links = {}
    sort_route = "/" + quote(rel, safe="/") if rel else "/"
    if rel:
        sort_route = sort_route.rstrip("/") + "/"
    for column in SORT_FIELDS:
        next_order = "desc" if (sort == column and order == "asc") else "asc"
        sort_links[column] = {
            "href": make_url(prefix, sort_route, sort=column, order=next_order),
            "state": ("asc" if order == "asc" else "desc") if sort == column else "",
        }

    return {
        "prefix": prefix,
        "version": __version__,
        "theme": theme,
        "default_language": default_language,
        "lang": "uk" if default_language == "uk" else "en",
        "root_href": root_href,
        "breadcrumbs": crumbs,
        "parent_href": parent_href,
        "entries": entries,
        "sort_links": sort_links,
        "current_name": crumbs[-1]["name"] if crumbs else "/",
    }
