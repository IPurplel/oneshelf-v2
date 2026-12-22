"""E100 GET /search and E101 GET /latest: many sources over ONE connection (ARCHITECTURE 6, 8.4a).

A browser opens at most six HTTP/1.1 connections to the server. One request per source filled them all, so a slow or
dead site delayed the pictures and the next tap. These answer one NDJSON line per source the moment it is ready:

    {"source_id": "3asq", "status": 200, "data": {SearchPage}}
    {"source_id": "arxiv", "status": 503, "problem": {problem JSON}}

Each line is exactly what E20 / E43 would have answered for that source (same service, same content filter)."""

from __future__ import annotations

import asyncio
import json
import threading
from collections.abc import AsyncIterator, Callable, Sequence
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import StreamingResponse

from oneshelf.api import schemas
from oneshelf.api.deps import get_config, require_profile
from oneshelf.config import Config
from oneshelf.core.errors import problem_for
from oneshelf.db.connection import LazyConnection
from oneshelf.library.catalog import CatalogService, get_catalog_service, validation
from oneshelf.library.latest import LatestService, get_latest_service
from oneshelf.profiles.models import ProfileRow
from oneshelf.settings import defaults

router = APIRouter()

_MAX_Q = 200
_MAX_SOURCES = 40
_CREATE_LOCK = threading.Lock()

Ask = Callable[[Any, str], schemas.SearchPage]  # (connection, source id)
Sources = Annotated[list[str], Query(min_length=1, max_length=_MAX_SOURCES)]


def _pool(request: Request) -> ThreadPoolExecutor:
    """Its own threads: a dozen waiting sites never use up the ones that answer the other requests."""
    state = request.app.state
    with _CREATE_LOCK:
        pool: ThreadPoolExecutor | None = getattr(state, "multi_source_pool", None)
        if pool is None:
            pool = state.multi_source_pool = ThreadPoolExecutor(
                defaults.MULTI_SOURCE_WORKERS, thread_name_prefix="multi-source"
            )
    return pool


def _line(db_path: Path, source_id: str, ask: Ask) -> str:
    conn = LazyConnection(db_path)
    try:
        page = ask(conn, source_id)
        return f'{{"source_id":{json.dumps(source_id)},"status":200,"data":{page.model_dump_json()}}}\n'
    except Exception as e:  # noqa: BLE001  (one source's failure is its own line, never the stream's)
        problem = problem_for(e)
        body = bytes(problem.body).decode()
        return f'{{"source_id":{json.dumps(source_id)},"status":{problem.status_code},"problem":{body}}}\n'
    finally:
        conn.close()


def _stream(request: Request, config: Config, sources: Sequence[str], ask: Ask) -> StreamingResponse:
    loop = asyncio.get_running_loop()
    pool = _pool(request)
    jobs = [loop.run_in_executor(pool, _line, config.db_path, s, ask) for s in dict.fromkeys(sources)]

    async def lines() -> AsyncIterator[str]:
        try:
            for ready in asyncio.as_completed(jobs):
                yield await ready
        finally:
            for job in jobs:  # the browser left: what has not started is dropped, the rest fills the cache
                job.cancel()

    return StreamingResponse(
        lines(), media_type="application/x-ndjson", headers={"Cache-Control": "no-store"}
    )


@router.get("/search")
async def search_many(
    request: Request,
    source: Sources,
    q: Annotated[str, Query(max_length=_MAX_Q)] = "",
    lang: Annotated[list[str] | None, Query()] = None,
    profile: ProfileRow = Depends(require_profile),
    catalog: CatalogService = Depends(get_catalog_service),
    config: Config = Depends(get_config),
) -> StreamingResponse:
    query = q.strip()
    if not query:
        raise validation(["query", "q"], "must not be empty")
    return _stream(
        request, config, source, lambda conn, s: catalog.search(conn, profile.id, s, query, 1, lang or [])
    )


@router.get("/latest")
async def latest_many(
    request: Request,
    source: Sources,
    profile: ProfileRow = Depends(require_profile),
    service: LatestService = Depends(get_latest_service),
    config: Config = Depends(get_config),
) -> StreamingResponse:
    return _stream(request, config, source, lambda conn, s: service.latest(conn, profile.id, s, 1))
