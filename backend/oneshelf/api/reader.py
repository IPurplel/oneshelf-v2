"""Reader routes E29-E34 (thin: logic lives in reader/service.py)."""

from __future__ import annotations

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query, Request, Response
from fastapi.responses import JSONResponse

from oneshelf.api import schemas
from oneshelf.api.deps import (
    SESSION_COOKIE,
    get_conn,
    get_corrections,
    get_fetcher,
    get_registry,
    require_profile,
)
from oneshelf.core.diskcache import CachedFile
from oneshelf.db.connection import LazyConnection
from oneshelf.organise import corrections_service
from oneshelf.organise.corrections import CorrectionStore
from oneshelf.profiles.models import ProfileRow
from oneshelf.reader import service
from oneshelf.reader.fetcher import PageTiming, ReaderFetcher
from oneshelf.sources.base import SourceRegistry

router = APIRouter(tags=["reader"])

Conn = Annotated[LazyConnection, Depends(get_conn)]
Profile = Annotated[ProfileRow, Depends(require_profile)]
Registry = Annotated[SourceRegistry, Depends(get_registry)]
Fetcher = Annotated[ReaderFetcher, Depends(get_fetcher)]

_BINARY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "Content-Security-Policy": "sandbox; default-src 'none'",
}


def _bytes(cf: CachedFile) -> bytes:
    return cf.data if cf.data is not None else cf.path.read_bytes()


def _server_timing(t: PageTiming) -> str:
    return (
        f"wait;dur={t.wait_ms:.1f}, fetch;dur={t.fetch_ms:.1f}, check;dur={t.check_ms:.1f}, "
        f"disk;dur={t.disk_ms:.1f}"
    )


def _preparing(body: schemas.BookPreparing) -> JSONResponse:
    return JSONResponse(body.model_dump(), status_code=202)


@router.get("/reader/units/{unit_id}", response_model=schemas.ReaderContext)
def reader_context(
    unit_id: str,
    conn: Conn,
    profile: Profile,
    registry: Registry,
    fetcher: Fetcher,
    corrections: Annotated[CorrectionStore, Depends(get_corrections)],
) -> schemas.ReaderContext:
    out = service.context(conn, registry, fetcher, profile, unit_id)
    return corrections_service.overlay_reader_context(conn, corrections, profile.id, out)  # E96 overlay


@router.get("/reader/units/{unit_id}/pages", response_model=schemas.PageList)
def reader_pages(
    unit_id: str, request: Request, conn: Conn, profile: Profile, registry: Registry, fetcher: Fetcher
) -> schemas.PageList | JSONResponse:
    out = service.page_list(
        conn, registry, fetcher, profile, unit_id, session_key=request.cookies.get(SESSION_COOKIE)
    )
    return _preparing(out) if isinstance(out, schemas.BookPreparing) else out


@router.get("/reader/units/{unit_id}/pages/{index}")
def reader_page(
    unit_id: str,
    index: int,
    conn: Conn,
    profile: Profile,
    registry: Registry,
    fetcher: Fetcher,
    v: str | None = None,  # a hint only: a stale version serves the current one
    hint: Annotated[Literal["view", "near", "ahead"], Query()] = "view",
) -> Response:
    cf, timing = service.page(conn, registry, fetcher, profile, unit_id, index, hint)
    return Response(
        content=_bytes(cf),
        media_type=cf.media_type,
        headers={
            **_BINARY_HEADERS,
            "Cache-Control": "private, max-age=604800, immutable",
            "X-OneShelf-Cache": timing.source,
            "Server-Timing": _server_timing(timing),
        },
    )


@router.get("/reader/units/{unit_id}/book", response_model=schemas.BookManifest)
def reader_book(
    unit_id: str, request: Request, conn: Conn, profile: Profile, registry: Registry, fetcher: Fetcher
) -> schemas.BookManifest | JSONResponse:
    out = service.book_manifest(
        conn, registry, fetcher, profile, unit_id, session_key=request.cookies.get(SESSION_COOKIE)
    )
    return _preparing(out) if isinstance(out, schemas.BookPreparing) else out


@router.get("/reader/units/{unit_id}/book/spine/{index}")
def reader_spine(
    unit_id: str, index: int, conn: Conn, profile: Profile, registry: Registry, fetcher: Fetcher
) -> Response:
    cf, source = service.book_spine(conn, registry, fetcher, profile, unit_id, index)
    return Response(
        content=_bytes(cf),
        media_type="text/html; charset=utf-8",
        headers={
            "X-Content-Type-Options": "nosniff",
            "Content-Security-Policy": (
                "sandbox allow-same-origin; default-src 'none'; img-src 'self'; font-src 'self'; "
                "style-src 'unsafe-inline'; frame-ancestors 'self'"
            ),
            "X-Frame-Options": "SAMEORIGIN",
            "Cache-Control": "private, max-age=3600",
            "X-OneShelf-Cache": source,
            "Server-Timing": f"disk;dur={cf.disk_ms:.1f}",
        },
    )


@router.get("/reader/units/{unit_id}/book/res/{path:path}")
def reader_resource(
    unit_id: str, path: str, conn: Conn, profile: Profile, registry: Registry, fetcher: Fetcher
) -> Response:
    cf, source = service.book_resource(conn, registry, fetcher, profile, unit_id, path)
    return Response(
        content=_bytes(cf),
        media_type=cf.media_type,
        headers={
            **_BINARY_HEADERS,
            "Cache-Control": "private, max-age=604800, immutable",
            "X-OneShelf-Cache": source,
        },
    )
