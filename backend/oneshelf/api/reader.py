"""Reader routes E29-E34 (thin: logic lives in reader/service.py)."""

from __future__ import annotations

from collections.abc import AsyncIterator
from typing import Annotated, Literal

from anyio import CapacityLimiter, to_thread
from fastapi import APIRouter, Depends, Query, Request, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from oneshelf.api import deps, schemas
from oneshelf.api.deps import SESSION_COOKIE
from oneshelf.core.diskcache import CachedFile
from oneshelf.db.connection import LazyConnection
from oneshelf.organise import corrections_service
from oneshelf.organise.corrections import CorrectionStore
from oneshelf.profiles.models import ProfileRow
from oneshelf.reader import service
from oneshelf.reader.fetcher import PageTiming, ReaderFetcher
from oneshelf.sources.base import SourceRegistry

router = APIRouter(tags=["reader"])


# Every plain ``def`` dependency is one trip to a worker thread and back, and so is each half of a generator one. On
# a RAM hit those trips are most of the answer's time, more so while prefetch threads compete for the interpreter.
# The same checks and objects as in ``api.deps``, in one trip for the profile and none for the rest.
async def _conn(request: Request) -> AsyncIterator[LazyConnection]:
    conn = LazyConnection(deps.get_config(request).db_path)
    try:
        yield conn
    finally:
        # closing may checkpoint the WAL: never on the event loop, and never queued behind busy handlers (a limiter
        # of its own, as FastAPI gives a plain ``def`` generator)
        if conn.connected:
            await to_thread.run_sync(conn.close, limiter=CapacityLimiter(1))


Conn = Annotated[LazyConnection, Depends(_conn)]


def _profile(request: Request, conn: Conn) -> ProfileRow:
    session = deps.current_session(request, conn)
    return deps.require_profile(deps.current_profile(request, session), conn)


async def _registry(request: Request) -> SourceRegistry:
    return deps.get_registry(request)


async def _fetcher(request: Request) -> ReaderFetcher:
    return deps.get_fetcher(request)


async def _corrections(request: Request) -> CorrectionStore:
    return deps.get_corrections(request)


Profile = Annotated[ProfileRow, Depends(_profile)]
Registry = Annotated[SourceRegistry, Depends(_registry)]
Fetcher = Annotated[ReaderFetcher, Depends(_fetcher)]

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


def _json(body: BaseModel) -> Response:
    """The answer FastAPI would write for ``body``, made in the handler's own thread instead of one more trip."""
    return Response(content=body.model_dump_json(), media_type="application/json")


def _preparing(body: schemas.BookPreparing) -> JSONResponse:
    return JSONResponse(body.model_dump(), status_code=202)


@router.get("/reader/units/{unit_id}", response_model=schemas.ReaderContext)
def reader_context(
    unit_id: str,
    conn: Conn,
    profile: Profile,
    registry: Registry,
    fetcher: Fetcher,
    corrections: Annotated[CorrectionStore, Depends(_corrections)],
) -> Response:
    out = service.context(conn, registry, fetcher, profile, unit_id)
    return _json(
        corrections_service.overlay_reader_context(conn, corrections, profile.id, out)
    )  # E96 overlay


@router.get("/reader/units/{unit_id}/pages", response_model=schemas.PageList)
def reader_pages(
    unit_id: str, request: Request, conn: Conn, profile: Profile, registry: Registry, fetcher: Fetcher
) -> Response:
    out = service.page_list(
        conn, registry, fetcher, profile, unit_id, session_key=request.cookies.get(SESSION_COOKIE)
    )
    return _preparing(out) if isinstance(out, schemas.BookPreparing) else _json(out)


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
) -> Response:
    out = service.book_manifest(
        conn, registry, fetcher, profile, unit_id, session_key=request.cookies.get(SESSION_COOKIE)
    )
    return _preparing(out) if isinstance(out, schemas.BookPreparing) else _json(out)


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
