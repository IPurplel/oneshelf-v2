"""create_app (CONTRACT FILE; docs/plan/phase-1.md 4.1).

Startup: mkdirs -> migrate -> registry -> sync sources -> caches (index scans in the background) -> SessionStore
-> fetcher / pin guard -> sweeper + session flusher + warm-up. /api/ready is true once migrations are done.
"""

from __future__ import annotations

import logging
import threading
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI
from fastapi.responses import FileResponse

from oneshelf import __version__
from oneshelf.api import annotations as annotations_api  # phase 5 routers (plan 4.5)
from oneshelf.api import collections as collections_api
from oneshelf.api import corrections as corrections_api
from oneshelf.api import covers, middleware, profiles, progress, reader, shelf, sources, system, works
from oneshelf.api import history as history_api
from oneshelf.api import notes as notes_api
from oneshelf.api import smart_shelves as smart_shelves_api
from oneshelf.api import tags as tags_api
from oneshelf.config import Config
from oneshelf.core.caches import Caches, build_caches
from oneshelf.core.errors import ApiError, install_error_handlers
from oneshelf.db.connection import connect
from oneshelf.db.migrate import migrate
from oneshelf.history.types import HistorySink, NullHistorySink
from oneshelf.organise.corrections import CorrectionStore
from oneshelf.profiles.pin_guard import PinGuard
from oneshelf.profiles.session_repo import SessionStore
from oneshelf.reader.fetcher import ReaderFetcher
from oneshelf.reader.pdf import PoolPdfRenderer
from oneshelf.reader.pdf_types import PdfRenderer
from oneshelf.settings import defaults
from oneshelf.sources.base import SourceRegistry
from oneshelf.sources.registry import build_registry

__all__ = ["Caches", "create_app"]

log = logging.getLogger("oneshelf.app")


def _sweeper(caches: Caches, stop: threading.Event) -> None:
    while not stop.wait(defaults.CACHE_SWEEP_INTERVAL_S):
        for cache in caches.disk_caches():
            try:
                cache.sweep()
            except OSError:
                log.warning("cache sweep failed", exc_info=True)


_PHASE5_ROUTERS = (
    collections_api,
    tags_api,
    notes_api,
    annotations_api,
    history_api,
    corrections_api,
    smart_shelves_api,
)


def _start_history(config: Config) -> HistorySink:
    try:
        from oneshelf.history.recorder import start_recorder

        return start_recorder(config.db_path)
    except NotImplementedError:  # P5-4 not merged yet
        log.debug("reading-history recorder not implemented yet")
        return NullHistorySink()


def create_app(
    config: Config, *, registry: SourceRegistry | None = None, pdf_renderer: PdfRenderer | None = None
) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        for d in (config.data_dir, config.cache_dir, config.snapshots_dir, config.sources_dir):
            d.mkdir(parents=True, exist_ok=True)
        migrate(config.db_path, config.snapshots_dir)
        reg = registry if registry is not None else build_registry(config)
        conn = connect(config.db_path)
        try:
            reg.sync_from_db(conn)
        finally:
            conn.close()
        caches = build_caches(config)
        for cache in caches.disk_caches():
            cache.start_index_scan()  # background; lookups work by path meanwhile
        sessions = SessionStore(config.db_path)
        sessions.start_flusher()
        renderer = pdf_renderer or PoolPdfRenderer(workers=config.pdf_render_workers)
        fetcher = ReaderFetcher(reg, caches, pdf_renderer=renderer)
        app.state.pdf_renderer = renderer
        app.state.config = config
        app.state.registry = reg
        app.state.caches = caches
        app.state.sessions = sessions
        app.state.fetcher = fetcher
        app.state.pin_guard = PinGuard()
        app.state.history = _start_history(config)  # phase 5: in-memory sessions, background flush
        app.state.corrections = CorrectionStore()
        stop = threading.Event()
        threading.Thread(target=_sweeper, args=(caches, stop), name="cache-sweeper", daemon=True).start()
        try:
            from oneshelf.reader.warm import warm_on_start

            warm_on_start(config.db_path, caches)
        except NotImplementedError:  # P3 not merged yet
            log.debug("reader warm-up not implemented yet")
        app.state.ready = True
        try:
            yield
        finally:
            app.state.ready = False
            stop.set()
            sessions.stop()  # flushes session activity
            app.state.history.close()  # flushes pending reading sessions (phase 5)
            if (catalog := getattr(app.state, "catalog_service", None)) is not None:
                catalog.close()  # stops the catalogue refresh threads (phase-1 LATER 10)
            fetcher.close()
            renderer.close()
            reg.close()

    app = FastAPI(
        title="OneShelf",
        version=__version__,
        lifespan=lifespan,
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )
    app.state.config = config
    app.state.ready = False
    install_error_handlers(app)

    # outermost first: TrustedNetwork, HostGuard, OriginCheck (add_middleware wraps, so add innermost first)
    app.add_middleware(middleware.OriginCheck)
    app.add_middleware(middleware.HostGuard, allowed_hosts=config.allowed_hosts)
    app.add_middleware(middleware.TrustedNetwork, networks=config.trusted_networks)

    for module in (system, profiles, shelf, sources, works, covers, reader, progress):
        app.include_router(module.router, prefix="/api")
    for module in _PHASE5_ROUTERS:
        app.include_router(module.router, prefix="/api")

    if config.web_dir is not None:
        _mount_spa(app, config.web_dir)
    return app


_SPA_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "Content-Security-Policy": "frame-ancestors 'self'",
    "X-Frame-Options": "SAMEORIGIN",
}


def _mount_spa(app: FastAPI, web_dir: Path) -> None:
    root = web_dir.resolve()

    @app.get("/{full_path:path}", include_in_schema=False)
    def spa(full_path: str) -> Any:
        if full_path == "api" or full_path.startswith("api/"):
            raise ApiError(404, "NOT_FOUND", "not found")
        candidate = (root / full_path).resolve()
        if full_path and candidate.is_file() and candidate.is_relative_to(root):
            headers = dict(_SPA_HEADERS)
            if full_path.startswith("assets/"):
                headers["Cache-Control"] = "public, max-age=31536000, immutable"
            return FileResponse(candidate, headers=headers)
        index = root / "index.html"
        if not index.is_file():
            raise ApiError(404, "NOT_FOUND", "not found")
        return FileResponse(index, headers={**_SPA_HEADERS, "Cache-Control": "no-cache"})
