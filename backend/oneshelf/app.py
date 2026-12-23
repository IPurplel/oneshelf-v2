"""create_app (CONTRACT FILE; docs/plan/phase-1.md 4.1).

Startup: mkdirs -> migrate -> registry -> sync sources -> caches (index scans in the background) -> SessionStore
-> fetcher / pin guard -> sweeper + session flusher + warm-up. /api/ready is true once migrations are done.
"""

from __future__ import annotations

import logging
import mimetypes
import threading
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from anyio import to_thread
from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, Response

from oneshelf import __version__
from oneshelf.api import (
    accounts,
    backups,
    covers,
    downloads,
    imports,
    middleware,
    monitor,
    multi_source,
    profiles,
    progress,
    reader,
    shelf,
    sources,
    storage,
    system,
    works,
)
from oneshelf.api import annotations as annotations_api  # phase 5 routers (plan 4.5)
from oneshelf.api import collections as collections_api
from oneshelf.api import corrections as corrections_api
from oneshelf.api import events as events_api
from oneshelf.api import follows as follows_api
from oneshelf.api import history as history_api
from oneshelf.api import notes as notes_api
from oneshelf.api import notifications as notifications_api
from oneshelf.api import smart_shelves as smart_shelves_api
from oneshelf.api import tags as tags_api
from oneshelf.config import Config
from oneshelf.core.caches import Caches, build_caches
from oneshelf.core.errors import ApiError, install_error_handlers
from oneshelf.db.connection import connect
from oneshelf.db.migrate import migrate
from oneshelf.files import auto_download
from oneshelf.files.content import ContentStoreImpl
from oneshelf.files.downloads import DownloadEngine
from oneshelf.files.importer import ImportWorker
from oneshelf.files.local_index import LocalIndex
from oneshelf.files.scheduler import BackupScheduler
from oneshelf.files.storage import StorageRoots
from oneshelf.files.types import ContentStore
from oneshelf.follows import runtime as follows_runtime
from oneshelf.history.types import HistorySink, NullHistorySink
from oneshelf.organise.corrections import CorrectionStore
from oneshelf.profiles.monitor_gate import MonitorGate
from oneshelf.profiles.pin_guard import PinGuard
from oneshelf.profiles.session_repo import SessionStore
from oneshelf.profiles.sign_up_guard import SignUpGuard
from oneshelf.reader.fetcher import ReaderFetcher
from oneshelf.reader.pdf import PoolPdfRenderer
from oneshelf.reader.pdf_types import PdfRenderer
from oneshelf.settings import defaults
from oneshelf.sources.base import SourceRegistry
from oneshelf.sources.local import LocalTitles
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


def _bind_cache_root(roots: StorageRoots, caches: Caches) -> None:
    """INV-18 for the cache disk: while its marker does not match, the disk tier is off (RAM + source only)."""

    def apply(_content_state: object = None) -> None:
        on = roots.status("cache").state != "unavailable"
        changed = [c for c in caches.disk_caches() if c.disk_enabled != on]
        if changed:
            log.warning(
                "cache root is %s: disk cache tier %s", "back" if on else "unavailable", "on" if on else "off"
            )
        for cache in changed:
            cache.set_disk_enabled(on)

    apply()
    roots.add_listener(apply)


class _Files:
    """The phase-3 services, started in lifespan order and stopped in reverse. Every stage is skipped while its
    package is still a stub (``NotImplementedError``), exactly like ``warm_on_start``; the app keeps booting."""

    def __init__(self) -> None:
        self.roots: StorageRoots | None = None
        self.store: ContentStore | None = None
        self.engine: DownloadEngine | None = None
        self.importer: ImportWorker | None = None
        self.scheduler: BackupScheduler | None = None

    def start(
        self,
        app: FastAPI,
        config: Config,
        conn: Any,
        index: LocalIndex,
        titles: LocalTitles,
        reg: SourceRegistry,
        caches: Caches,
        fetcher: ReaderFetcher,
        renderer: PdfRenderer,
    ) -> None:
        try:
            self.roots = StorageRoots.open(config, conn)
            _bind_cache_root(self.roots, caches)
            index.set_root_state(self.roots.status("content").state)
            self.store = ContentStoreImpl(config, self.roots, index)
            self.store.recover(conn)
            self.roots.start_recheck(index.set_root_state)
        except NotImplementedError:  # P3-1 not merged yet
            log.debug("storage roots and content store not implemented yet")
            self.roots = self.store = None
        index.reload(conn)  # after journal recovery: the rows are final
        titles.reload(conn)
        app.state.storage_roots = self.roots
        app.state.content_store = self.store
        if self.roots is not None and self.roots.blocked_reason is not None:
            # data-root guard: a fresh library next to another install's content disk is never served; the owner
            # fixes the mount or runs `adopt-root data`. Nothing below may write to the roots meanwhile.
            log.error("not ready: %s", self.roots.blocked_reason)
            app.state.ready_blocked = True
        if self.store is None:
            return
        fetcher.attach_local(index, self.store)
        try:
            self.engine = DownloadEngine(config.db_path, reg, caches, fetcher, self.store, index)
            self.engine.start()
            auto_download.set_hook(self.engine.on_progress)
        except NotImplementedError:  # P3-2 not merged yet
            self.engine = None
        try:
            self.importer = ImportWorker(config, self.store, index, titles, caches, renderer)
            self.importer.start()
        except NotImplementedError:  # P3-4 not merged yet
            self.importer = None
        if self.roots is not None:
            try:
                self.scheduler = BackupScheduler(config, self.roots)
                self.scheduler.start()
            except NotImplementedError:  # P3-5 not merged yet
                self.scheduler = None
        app.state.download_engine = self.engine
        app.state.import_worker = self.importer
        app.state.backup_scheduler = self.scheduler

    def stop(self) -> None:
        """Before the fetcher closes: nothing may start a source request after this returns."""
        auto_download.set_hook(None)
        for service in (self.scheduler, self.importer, self.engine):
            if service is not None:
                service.stop()
        if self.roots is not None:
            self.roots.close()


def create_app(
    config: Config, *, registry: SourceRegistry | None = None, pdf_renderer: PdfRenderer | None = None
) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        # a handler waiting for a slow site only sleeps in its thread; it must not use up the threads others need
        to_thread.current_default_thread_limiter().total_tokens = defaults.REQUEST_THREADS
        for d in (config.data_dir, config.cache_dir, config.snapshots_dir, config.sources_dir):
            d.mkdir(parents=True, exist_ok=True)
        migrate(config.db_path, config.snapshots_dir)
        local_index = LocalIndex()
        local_titles = LocalTitles()
        reg = (
            registry
            if registry is not None
            else build_registry(config, local_index=local_index, local_titles=local_titles)
        )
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
        app.state.sign_in_guard = PinGuard()
        app.state.monitor_gate = MonitorGate()
        app.state.sign_up_guard = SignUpGuard()
        app.state.history = _start_history(config)  # phase 5: in-memory sessions, background flush
        app.state.corrections = CorrectionStore()
        app.state.local_index = local_index
        app.state.local_titles = local_titles
        files = _Files()
        conn = connect(config.db_path)
        try:
            files.start(app, config, conn, local_index, local_titles, reg, caches, fetcher, renderer)
        finally:
            conn.close()
        stop = threading.Event()
        threading.Thread(target=_sweeper, args=(caches, stop), name="cache-sweeper", daemon=True).start()
        try:
            from oneshelf.reader.warm import warm_on_start

            warm_on_start(config.db_path, caches, local_index=local_index, local_pages=fetcher.local_pages)
        except NotImplementedError:  # P3 not merged yet
            log.debug("reader warm-up not implemented yet")
        from oneshelf.sources.registry import resume_interrupted_builds

        resume_interrupted_builds(reg)  # background threads; a half-built catalogue continues after a restart
        follows_runtime.start(app, config, reg)  # phase 4: event bus, release sink, follow scheduler
        app.state.ready = not getattr(app.state, "ready_blocked", False)
        try:
            yield
        finally:
            app.state.ready = False
            stop.set()
            follows_runtime.stop(app)  # before the fetcher and registry: the scheduler uses the adapters
            files.stop()  # engine, import worker and scheduler stop before the fetcher
            sessions.stop()  # flushes session activity
            app.state.history.close()  # flushes pending reading sessions (phase 5)
            if (catalog := getattr(app.state, "catalog_service", None)) is not None:
                catalog.close()  # stops the catalogue refresh threads (phase-1 LATER 10)
            if (pool := getattr(app.state, "multi_source_pool", None)) is not None:
                pool.shutdown(wait=False, cancel_futures=True)
                app.state.multi_source_pool = None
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
    app.add_middleware(middleware.CompressJson)
    app.add_middleware(middleware.OriginCheck)
    app.add_middleware(middleware.HostGuard, allowed_hosts=config.allowed_hosts)
    app.add_middleware(middleware.TrustedNetwork, networks=config.trusted_networks)

    for module in (
        system,
        profiles,
        accounts,
        shelf,
        sources,
        multi_source,
        works,
        covers,
        reader,
        progress,
        downloads,
        storage,
        imports,
        backups,
        monitor,
    ):
        app.include_router(module.router, prefix="/api")
    for module in (follows_api, notifications_api, events_api):  # phase 4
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
    # Built files have their content hash in the name, so one read serves them for good: from RAM (the disks are
    # HDDs), and as the .gz the build wrote beside each one (browsers take brotli only over https).
    built: dict[str, tuple[bytes, bytes | None, str]] = {}

    def asset(full_path: str, gzip_ok: bool) -> Response | None:
        got = built.get(full_path)
        if got is None:
            path = (root / full_path).resolve()
            if not (path.is_relative_to(root / "assets") and path.is_file()):
                return None
            packed = path.with_name(path.name + ".gz")
            got = (
                path.read_bytes(),
                packed.read_bytes() if packed.is_file() else None,
                mimetypes.guess_type(path.name)[0] or "application/octet-stream",
            )
            built[full_path] = got
        data, small, media_type = got
        headers = {**_SPA_HEADERS, "Cache-Control": "public, max-age=31536000, immutable"}
        if small is not None:
            headers["Vary"] = "Accept-Encoding"
            if gzip_ok:
                headers["Content-Encoding"] = "gzip"
                data = small
        return Response(data, media_type=media_type, headers=headers)

    @app.get("/{full_path:path}", include_in_schema=False)
    def spa(full_path: str, request: Request) -> Any:
        if full_path == "api" or full_path.startswith("api/"):
            raise ApiError(404, "NOT_FOUND", "not found")
        if full_path.startswith("assets/"):
            answer = asset(full_path, "gzip" in request.headers.get("accept-encoding", "").lower())
            if answer is not None:
                return answer
        candidate = (root / full_path).resolve()
        if full_path and candidate.is_file() and candidate.is_relative_to(root):
            return FileResponse(candidate, headers=dict(_SPA_HEADERS))
        index = root / "index.html"
        if not index.is_file():
            raise ApiError(404, "NOT_FOUND", "not found")
        return FileResponse(index, headers={**_SPA_HEADERS, "Cache-Control": "no-cache"})
