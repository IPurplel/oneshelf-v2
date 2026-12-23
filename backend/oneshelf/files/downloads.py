"""The download engine (plan 6 P3-2): permanent copies of units the requesting profile can already open.

A job is one unit. Pages units are fetched page by page into a staging folder and written as one CBZ; book
units (EPUB/PDF) are copied from the books cache or fetched with a preemptible BACKGROUND ticket and committed as
the original file. Nothing is visible before ``ContentStore.commit`` (INV-16); the database is written only when a
job changes state (queued, running, waiting, done, failed, cancelled), never per page; progress lives in memory.
Every source request goes through the adapter at ``Priority.BACKGROUND`` under the host-class budgets, so the
reader is never delayed (S-12): a page job holds one request at a time and a book download yields its slot to a
waiting reader request between chunks (``SourceHttp.download``, plan 4.4) and resumes with ``Range``.

Contract for the app wiring: ``DownloadEngine(db_path, registry, caches, fetcher, store, local_index)``;
``start()`` / ``stop()``; ``pause()`` / ``resume()``; ``progress()`` merged into E46; ``on_progress`` is the
auto-download hook (a hand-off to the engine's own thread, never blocking the caller). ``step()`` runs one
runnable job in the calling thread (the workers use it; tests drive it synchronously).
"""

from __future__ import annotations

import errno
import json
import logging
import os
import queue
import random
import shutil
import threading
from collections import Counter
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import timedelta
from hashlib import sha256
from pathlib import Path
from typing import Any, Literal

from oneshelf.core import clock
from oneshelf.core.caches import Caches
from oneshelf.core.imagecheck import check_image, full_decode_ok
from oneshelf.db.connection import connect
from oneshelf.files import auto_download, cbz, downloads_repo, eligibility, jobs_repo, limits, paths
from oneshelf.files.household_repo import get_files_settings
from oneshelf.files.jobs_repo import JobRow
from oneshelf.files.local_index import LocalIndex
from oneshelf.files.types import (
    CbzInvalid,
    ContentStore,
    StagedFile,
    StorageFull,
    StorageUnavailable,
    WaitReason,
)
from oneshelf.library import catalog_read
from oneshelf.reader import books as books_mod
from oneshelf.reader.books import BookInvalid
from oneshelf.reader.fetcher import ReaderFetcher, UnitRef, book_key, desc_key, page_key
from oneshelf.reader.pdf_types import PdfError
from oneshelf.reader.service import _quality, classify_unit
from oneshelf.settings import defaults
from oneshelf.sources.base import PageDescriptor, Priority, SourceError, SourceRegistry, Ticket

log = logging.getLogger("oneshelf.files.downloads")

_EXT = {"image/jpeg": "jpg", "image/png": "png", "image/webp": "webp", "image/gif": "gif"}
_AUTO_MEMO_MAX = 10_000
_PERMANENT = frozenset(
    {"not_found", "robots_disallowed", "forbidden_host", "capability", "too_large", "parse_error"}
)


@dataclass(frozen=True)
class JobProgress:
    pages_done: int | None = None
    pages_total: int | None = None
    received_bytes: int | None = None
    total_bytes: int | None = None


# ---- internal control flow ------------------------------------------------------------------------------
class _Cancelled(Exception):
    pass


class _Stopped(Exception):
    pass


class _Paused(Exception):
    pass


class _Done(Exception):
    """The unit is already local: the job is finished without a download."""


class _Fail(Exception):
    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


class _WaitFor(Exception):
    def __init__(self, reason: WaitReason, delay_s: float | None = None) -> None:
        super().__init__(reason)
        self.reason = reason
        self.delay_s = delay_s


class _Transient(Exception):
    """Retry later with backoff; consumes an attempt."""

    def __init__(self, code: str, retry_after: float | None = None) -> None:
        super().__init__(code)
        self.code = code
        self.retry_after = retry_after


@dataclass
class _Run:
    job_id: str
    source_id: str
    cancel: threading.Event = field(default_factory=threading.Event)
    lock: threading.Lock = field(default_factory=threading.Lock)  # held while committing / cancelling
    pages_done: int | None = None
    pages_total: int | None = None
    dest: Path | None = None
    total_bytes: int | None = None
    thread: int = field(default_factory=threading.get_ident)


@dataclass(frozen=True)
class _Unit:
    unit: catalog_read.UnitRow
    track: catalog_read.TrackRow
    work: catalog_read.WorkRow


class DownloadEngine:
    def __init__(
        self,
        db_path: Path,
        registry: SourceRegistry,
        caches: Caches,
        fetcher: ReaderFetcher,
        store: ContentStore,
        local_index: LocalIndex,
        *,
        poll_s: float = 1.0,
        rng: Callable[[], float] = random.random,
    ) -> None:
        self._db_path = db_path
        self._registry = registry
        self._caches = caches
        self._fetcher = fetcher
        self._store = store
        self._index = local_index
        self._poll_s = poll_s
        self._rng = rng
        self._lock = threading.Lock()
        self._cv = threading.Condition(self._lock)
        self._running: dict[str, _Run] = {}
        self._stopping = threading.Event()
        self._manual_pause = False
        self._threads: list[threading.Thread] = []
        self._tls = threading.local()
        self._conns: list[tuple[Any, threading.Thread]] = []
        self._auto_q: queue.Queue[tuple[str, str]] = queue.Queue(maxsize=256)
        self._auto_memo: set[tuple[str, str]] = set()
        self._last_prune: Any = clock.now()  # start() prunes once; then once a day

    # ---- lifecycle ----------------------------------------------------------------------------------
    def start(self) -> None:
        if self._threads:
            return
        conn = self._conn()
        n = jobs_repo.requeue_running(
            conn
        )  # a job that was running when the process died resumes from staging
        if n:
            log.info("requeued %d interrupted download job(s)", n)
        self._prune(conn)
        for i in range(max(1, defaults.DOWNLOAD_WORKERS)):
            self._spawn(self._worker, f"download-{i}")
        self._spawn(self._auto_loop, "download-auto")

    def _spawn(self, target: Callable[[], None], name: str) -> None:
        t = threading.Thread(target=target, name=name, daemon=True)
        t.start()
        self._threads.append(t)

    def stop(self) -> None:
        """Interrupt running jobs at their next page/chunk boundary (they go back to ``queued``, staging kept)."""
        self._stopping.set()
        with self._cv:
            self._cv.notify_all()
        for t in self._threads:
            t.join(timeout=15)
        self._threads = []
        me = threading.current_thread()
        with self._lock:
            in_job = any(r.thread == threading.get_ident() for r in self._running.values())
            # a connection is closed only when its thread cannot be using it: that thread has ended, or it is the
            # caller and the caller is not inside a running job
            closing = [(c, t) for c, t in self._conns if not t.is_alive() or (t is me and not in_job)]
            self._conns = [ct for ct in self._conns if ct not in closing]
        for c, _ in closing:
            try:
                c.close()
            except Exception:  # noqa: BLE001  (best effort at shutdown)
                log.debug("closing a download connection failed", exc_info=True)
        if not in_job:
            self._tls = threading.local()

    def pause(self) -> None:
        self._manual_pause = True

    def resume(self) -> None:
        self._manual_pause = False
        self.wake()

    @property
    def paused(self) -> bool:
        return self._manual_pause

    def wake(self) -> None:
        with self._cv:
            self._cv.notify_all()

    def progress(self) -> Mapping[str, JobProgress]:
        with self._lock:
            runs = list(self._running.items())
        out: dict[str, JobProgress] = {}
        for job_id, run in runs:
            received = None
            if run.dest is not None:
                try:
                    received = run.dest.stat().st_size
                except OSError:
                    received = 0
            out[job_id] = JobProgress(run.pages_done, run.pages_total, received, run.total_bytes)
        return out

    # ---- cancel (E48) -------------------------------------------------------------------------------
    def cancel(self, conn: Any, job_id: str) -> JobRow:
        """Cancel an active job. A running one stops at its next page/chunk and discards its staging."""
        with self._lock:
            row = jobs_repo.get(conn, job_id)
            if row is None:
                raise KeyError(job_id)
            if row.state not in ("queued", "running", "waiting"):
                return row
            run = self._running.get(job_id)
            if run is None:
                out = jobs_repo.transition(conn, job_id, "cancelled")
            else:
                with run.lock:  # no commit can interleave: the worker checks ``cancel`` under this lock
                    row = jobs_repo.get(conn, job_id)  # the worker may have settled it while we waited
                    if row is None:
                        raise KeyError(job_id)
                    if row.state not in ("queued", "running", "waiting"):
                        return row
                    run.cancel.set()
                    out = jobs_repo.transition(conn, job_id, "cancelled")
                    if row.state != "running":
                        run = None  # it already left ``running``: nobody else will discard the staging
        if run is None:
            self._discard(job_id)
        return out

    # ---- workers ------------------------------------------------------------------------------------
    def _conn(self) -> Any:
        c = getattr(self._tls, "conn", None)
        if c is None:
            c = connect(self._db_path)
            self._tls.conn = c
            with self._lock:
                self._conns.append((c, threading.current_thread()))
        return c

    def _worker(self) -> None:
        while not self._stopping.is_set():
            try:
                if self.step():
                    continue
            except Exception:  # noqa: BLE001  (a bug in one job must not kill the worker)
                log.exception("download worker error")
            with self._cv:
                if not self._stopping.is_set():
                    self._cv.wait(self._poll_s)

    def step(self) -> bool:
        """Run one runnable job in this thread. False when nothing is runnable (or the engine is stopped)."""
        job = self._claim()
        if job is None:
            return False
        self._run(job)
        return True

    def _claim(self) -> JobRow | None:
        if self._stopping.is_set():
            return None
        with self._lock:
            conn = self._conn_locked()
            settings = get_files_settings(conn)
            if self._manual_pause or settings.downloads_paused:
                return None
            self._maybe_prune(conn)
            rows = jobs_repo.next_runnable(conn, "download", clock.now_iso())
            infos = downloads_repo.unit_infos(conn, [r.unit_id for r in rows if r.unit_id])
            busy = Counter(r.source_id for r in self._running.values())
            for job in rows:
                if job.id in self._running:
                    continue
                info = infos.get(job.unit_id or "")
                source = info.source_id if info is not None else ""
                if source and busy[source] >= defaults.DOWNLOAD_MAX_RUNNING_PER_SOURCE:
                    continue
                if job.state == "waiting" and not self._wait_cleared(job, source):
                    continue
                jobs_repo.transition(conn, job.id, "running", attempts=job.attempts)
                self._running[job.id] = _Run(job.id, source)
                return job
        return None

    def _conn_locked(self) -> Any:
        # ``_conn`` takes the lock to register the connection: do that registration here without re-entering
        c = getattr(self._tls, "conn", None)
        if c is None:
            c = connect(self._db_path)
            self._tls.conn = c
            self._conns.append((c, threading.current_thread()))
        return c

    def _wait_cleared(self, job: JobRow, source: str) -> bool:
        """A waiting job with no retry time waits for a condition; re-check it before spending a slot."""
        reason = job.wait_reason
        if reason == "storage":
            return self._store.status().state == "ok"
        if reason == "space":
            try:
                self._store.ensure_space(0)
            except (StorageFull, StorageUnavailable):
                return False
            return True
        if reason == "source_disabled":
            try:
                return self._registry.is_enabled(source)
            except KeyError:
                return False
        return True

    def _maybe_prune(self, conn: Any) -> None:
        now = clock.now()
        if self._last_prune is None or now - self._last_prune >= timedelta(days=1):
            self._prune(conn)

    def _prune(self, conn: Any) -> None:
        now = clock.now()
        self._last_prune = now
        cutoff = clock.to_iso(now - timedelta(seconds=defaults.DOWNLOAD_JOB_RETENTION_S))
        jobs_repo.prune_finished(conn, cutoff)

    # ---- one job ------------------------------------------------------------------------------------
    def _run(self, job: JobRow) -> None:
        conn = self._conn()
        run = self._running[job.id]
        try:
            self._execute(conn, job, run)
        except BaseException as exc:  # noqa: BLE001  (every outcome maps to exactly one job state)
            self._settle(conn, job, run, exc)
        finally:
            with self._cv:
                self._running.pop(job.id, None)
                self._cv.notify_all()

    def _settle(self, conn: Any, job: JobRow, run: _Run, exc: BaseException) -> None:
        """The one place a job leaves ``running`` other than success. The state write happens under the run lock and
        is skipped when ``cancel`` already wrote ``cancelled``."""
        state: Any = "failed"
        kw: dict[str, Any] = {}
        discard = False
        if isinstance(exc, _Cancelled):
            self._discard(job.id)
            return
        if isinstance(exc, _Stopped):
            state = "queued"
        elif isinstance(exc, _Paused):
            state, kw = "waiting", {"wait_reason": "paused"}
        elif isinstance(exc, _WaitFor):
            state, kw = "waiting", {"wait_reason": exc.reason}
            if exc.delay_s is not None:
                kw["next_attempt_at"] = clock.to_iso(clock.now() + timedelta(seconds=exc.delay_s))
        elif isinstance(exc, _Fail):
            kw, discard = {"error_code": exc.code}, True
        elif isinstance(exc, _Transient):
            state, kw, discard = self._backoff(job, exc.code, exc.retry_after)
        elif isinstance(exc, StorageUnavailable):
            state, kw = "waiting", {"wait_reason": "storage"}
        elif isinstance(exc, StorageFull):
            state, kw = "waiting", self._no_space()
        elif isinstance(exc, SourceError):
            state, kw, discard = self._source_error(job, exc)
        elif isinstance(exc, BookInvalid):
            kw, discard = {"error_code": "BOOK_INVALID"}, True
        elif isinstance(exc, CbzInvalid):
            kw, discard = {"error_code": "CBZ_INVALID"}, True
        elif isinstance(exc, OSError) and exc.errno == errno.ENOSPC:
            state, kw = "waiting", self._no_space()
        elif isinstance(exc, OSError):
            log.warning("download %s: %s", job.id, exc)
            state, kw, discard = self._backoff(job, "STORAGE_ERROR", None)
        elif isinstance(exc, Exception):
            log.exception("download %s failed unexpectedly", job.id, exc_info=exc)
            kw, discard = {"error_code": "INTERNAL"}, True
        else:
            raise exc  # KeyboardInterrupt / SystemExit
        with run.lock:
            if not run.cancel.is_set():
                jobs_repo.transition(conn, job.id, state, **kw)
        if discard:
            self._discard(job.id)

    def _no_space(self) -> dict[str, Any]:
        """Below the free-space floor the job waits until ``_wait_cleared`` sees room. With room left, but not for
        this job, that check would pass at once and restart it for ever, so it gets a time to try again."""
        kw: dict[str, Any] = {"wait_reason": "space"}
        try:
            self._store.ensure_space(0)
        except (StorageFull, StorageUnavailable):
            return kw
        at = clock.now() + timedelta(seconds=defaults.DOWNLOAD_SPACE_RETRY_S)
        return {**kw, "next_attempt_at": clock.to_iso(at)}

    def _source_error(self, job: JobRow, e: SourceError) -> tuple[str, dict[str, Any], bool]:
        if e.code == "preempted":  # a reader needs the slot: wait a moment, no attempt consumed
            delay = defaults.DOWNLOAD_PREEMPT_BACKOFF_S
            at = clock.to_iso(clock.now() + timedelta(seconds=delay))
            return "waiting", {"wait_reason": "preempted", "next_attempt_at": at}, False
        if e.code == "disabled":
            return "waiting", {"wait_reason": "source_disabled"}, False
        if e.code in _PERMANENT:
            return "failed", {"error_code": e.code.upper()}, True
        return self._backoff(job, e.code.upper(), e.retry_after)

    def _backoff(self, job: JobRow, code: str, retry_after: float | None) -> tuple[str, dict[str, Any], bool]:
        attempts = job.attempts + 1
        if attempts >= defaults.DOWNLOAD_MAX_ATTEMPTS:
            return "failed", {"error_code": code, "attempts": attempts}, True
        cap = min(defaults.DOWNLOAD_RETRY_MAX_S, defaults.DOWNLOAD_RETRY_BASE_S * 2**job.attempts)
        delay = max(retry_after or 0.0, self._rng() * cap)  # full jitter, never sooner than Retry-After
        at = clock.to_iso(clock.now() + timedelta(seconds=delay))
        return "waiting", {"wait_reason": "backoff", "next_attempt_at": at, "attempts": attempts}, False

    def _discard(self, job_id: str) -> None:
        try:
            self._store.discard_staging(job_id)
        except Exception:  # noqa: BLE001  (an unmounted disk: the recovery pass removes orphans later)
            log.debug("discarding staging of %s failed", job_id, exc_info=True)

    def _wants_stop(self, run: _Run) -> bool:
        return run.cancel.is_set() or self._stopping.is_set() or self._manual_pause

    def _interrupt(self, run: _Run) -> None:
        if run.cancel.is_set():
            raise _Cancelled
        if self._stopping.is_set():
            raise _Stopped
        if self._manual_pause:
            raise _Paused

    # ---- executing ----------------------------------------------------------------------------------
    def _execute(self, conn: Any, job: JobRow, run: _Run) -> None:
        self._interrupt(run)
        if (
            job.requested_by is None
        ):  # the requesting profile was deleted: never run as the unfiltered "system"
            raise _Fail("UNIT_NOT_READABLE")
        unit_id = job.unit_id or ""
        unit = catalog_read.get_unit(conn, unit_id)
        track = catalog_read.get_track(conn, unit.track_id) if unit else None
        work = catalog_read.get_work(conn, track.work_id) if track else None
        if unit is None or track is None or work is None:
            raise _Fail("UNIT_NOT_READABLE")
        u = _Unit(unit, track, work)
        try:
            if not self._registry.is_enabled(track.source_id):
                raise _WaitFor("source_disabled")
        except KeyError:
            raise _Fail("UNIT_NOT_READABLE") from None
        verdict = eligibility.check(
            conn,
            self._registry,
            self._index,
            get_files_settings(conn),
            job.requested_by,
            unit_id,
            caches=self._caches,
            ignore_job=job.id,
        )
        if verdict == "not_readable":
            raise _Fail("UNIT_NOT_READABLE")
        if verdict == "source_policy":
            raise _Fail("NOT_DOWNLOADABLE")
        if verdict == "already_local":
            self._finish(conn, job, run, None)
            return
        self._check_limits(conn, job)
        kind, page_source = classify_unit(self._registry, self._caches, self._index, unit, track, work)
        staging = self._store.staging_dir(job.id)
        self._store.ensure_space(0)
        self._interrupt(run)
        if kind == "pages" and page_source == "images":
            staged = self._pages_job(run, u, staging)
        else:
            staged = self._book_job(conn, job, run, u, staging)
        self._interrupt(run)
        self._check_limits(conn, job, staged.size_bytes)
        self._store.ensure_space(
            0
        )  # the staged bytes already sit on this disk: counting them again would starve
        target = paths.target_rel(track.source_id, work.title, work.id, _label(unit), unit.id, staged.format)
        self._finish(conn, job, run, (staged, target))

    def _check_limits(self, conn: Any, job: JobRow, need_bytes: int = 1) -> None:
        """The account may have been limited, or have filled up, since the job was queued."""
        refusal = limits.room(conn, job.requested_by or "", need_bytes)
        if refusal is not None:
            raise _Fail(refusal)

    def _finish(self, conn: Any, job: JobRow, run: _Run, commit: tuple[StagedFile, str] | None) -> None:
        with run.lock:
            if run.cancel.is_set():
                raise _Cancelled
            if commit is not None:
                staged, target = commit
                self._store.commit(
                    conn, staged, unit_id=job.unit_id or "", target_rel=target, origin="download"
                )
            jobs_repo.transition(conn, job.id, "done")
        self._discard(job.id)

    # ---- pages --------------------------------------------------------------------------------------
    def _descriptor(self, ref: UnitRef, adapter: Any, ticket: Ticket) -> tuple[PageDescriptor, bool]:
        """(descriptor, came from the cache)."""
        raw = self._caches.descriptors.get_json(desc_key(ref))
        if raw is not None:
            try:
                return PageDescriptor.from_json(raw), True
            except (KeyError, TypeError, ValueError):
                pass
        return adapter.page_descriptor(ref.unit_key, ticket=ticket), False

    def _pages_job(self, run: _Run, u: _Unit, staging: Path) -> StagedFile:
        source = u.track.source_id
        ref = UnitRef(u.unit.id, source, u.unit.source_key, _quality(self._registry, source))
        ticket = Ticket(Priority.BACKGROUND)
        adapter = self._registry.get(source)
        desc, cached = self._descriptor(ref, adapter, ticket)
        while True:
            _reconcile_staging(staging, desc)
            count = desc.count
            run.pages_total, run.pages_done = count, 0
            try:
                for i in range(count):
                    self._interrupt(run)
                    if _page_file(staging, i) is None:
                        self._fetch_page(ref, adapter, desc, i, ticket, staging)
                    run.pages_done = i + 1
                break
            except SourceError as e:
                if e.code != "not_found" or not cached:
                    raise
                # the source says this version of the unit is gone (as in the reader): refetch it once
                self._caches.descriptors.evict(desc_key(ref))
                desc, cached = adapter.page_descriptor(ref.unit_key, ticket=ticket), False
                self._caches.descriptors.put_json(desc_key(ref), desc.to_json())
        self._interrupt(run)
        pages = [p for i in range(count) if (p := _page_file(staging, i)) is not None]
        if len(pages) != count:
            raise CbzInvalid("missing_pages")
        self._store.ensure_space(sum(p.stat().st_size for p in pages))
        direction = catalog_read.effective_direction(u.track.reading_direction, u.work.content_type)
        info = cbz.ComicInfo(
            title=u.unit.title,
            series=u.work.title,
            number=u.unit.number,
            volume=u.unit.volume,
            language_iso=u.track.language,
            web=u.track.source_url,
            manga_rtl=True if direction == "rtl" else (False if direction == "ltr" else None),
        )
        return cbz.write_cbz(staging / "unit.cbz", pages, info=info)

    def _fetch_page(
        self, ref: UnitRef, adapter: Any, desc: PageDescriptor, i: int, ticket: Ticket, staging: Path
    ) -> None:
        got = self._caches.pages.get(page_key(ref, desc, i), promote=False)
        if got is not None:
            data = got.data if got.data is not None else got.path.read_bytes()
        else:
            data = adapter.fetch_page(ref.unit_key, desc, i, ticket=ticket).data
        media = check_image(data, max_bytes=defaults.PAGE_MAX_BYTES).media_type
        tmp = staging / f"tmp-{i + 1:04d}.part"
        tmp.write_bytes(data)
        if not full_decode_ok(tmp):  # the one full decode of this page (the hot path never does it)
            tmp.unlink(missing_ok=True)
            raise SourceError("parse_error", "page failed a full decode")
        ext = _EXT.get(media)
        if ext is None:
            tmp.unlink(missing_ok=True)
            raise SourceError("parse_error", f"unsupported page type {media}")
        os.replace(tmp, staging / f"{i + 1:04d}.{ext}")

    # ---- books --------------------------------------------------------------------------------------
    def _book_job(self, conn: Any, job: JobRow, run: _Run, u: _Unit, staging: Path) -> StagedFile:
        source = u.track.source_id
        ref = UnitRef(u.unit.id, source, u.unit.source_key, "orig")
        part = staging / "book.part"
        fmt: Literal["epub", "pdf"]
        got = self._caches.books.get(book_key(ref), promote=False)
        if got is None and self._fetcher.book_state(ref).kind == "downloading":
            while (
                self._fetcher.book_state(ref).kind == "downloading"
            ):  # the reader is fetching it: wait, copy
                self._interrupt(run)
                self._stopping.wait(0.05)
            got = self._caches.books.get(book_key(ref), promote=False)
        if got is not None:
            fmt = "pdf" if got.media_type == "application/pdf" else "epub"
            part.with_name(part.name + ".validator").unlink(missing_ok=True)
            shutil.copyfile(got.path, part)
        else:
            fref = self._fetcher.book_ref(ref, ticket=Ticket(Priority.BACKGROUND))
            fmt = fref.format
            run.dest, run.total_bytes = part, fref.size_hint
            self._store.ensure_space(fref.size_hint or 0)
            self._check_limits(conn, job, fref.size_hint or 1)
            cap = defaults.PDF_MAX_BYTES if fmt == "pdf" else defaults.BOOK_MAX_BYTES
            # preemptible: between chunks the download yields to a waiting reader request and resumes with Range
            # the abort check makes cancel / pause / shutdown take effect at the next chunk, not at the end of the file
            ticket = Ticket(Priority.BACKGROUND, preemptible=True, should_abort=lambda: self._wants_stop(run))
            try:
                self._registry.get(source).fetch_book(fref, part, max_bytes=cap, ticket=ticket)
            except SourceError as e:
                if e.code == "preempted":
                    self._interrupt(run)  # raises _Cancelled / _Stopped / _Paused when that is why it yielded
                raise
        self._interrupt(run)
        books_mod.validate_book(part, fmt)
        digest = sha256()
        with part.open("rb") as f:
            for block in iter(lambda: f.read(1 << 20), b""):
                digest.update(block)
            os.fsync(f.fileno())
        pages = self._pdf_pages(part) if fmt == "pdf" else None
        return StagedFile(part, fmt, part.stat().st_size, digest.hexdigest(), (), pages)

    def _pdf_pages(self, path: Path) -> int | None:
        renderer = self._fetcher.pdf_renderer
        if renderer is None:
            return None
        try:
            return renderer.info(path, priority=Priority.BACKGROUND).page_count
        except PdfError as e:
            if e.code in ("timeout", "crashed"):
                raise _Transient("PDF_" + e.code.upper()) from e
            raise BookInvalid(f"PDF {e.code}") from e

    # ---- auto-download (O-20) -----------------------------------------------------------------------
    def on_progress(self, profile_id: str, unit_id: str) -> None:
        """The hook ``progress.service.write`` calls after its commit: only a hand-off, never blocking."""
        try:
            self._auto_q.put_nowait((profile_id, unit_id))
        except queue.Full:
            log.debug("auto-download queue full; dropped a hint")

    def drain_auto(self) -> None:
        """Handle every pending hint in this thread (the auto thread's loop body; tests call it directly)."""
        while True:
            try:
                item = self._auto_q.get_nowait()
            except queue.Empty:
                return
            self._handle_auto(item)

    def _auto_loop(self) -> None:
        while not self._stopping.is_set():
            try:
                item = self._auto_q.get(timeout=0.25)
            except queue.Empty:
                continue
            self._handle_auto(item)

    def _handle_auto(self, item: tuple[str, str]) -> None:
        profile_id, unit_id = item
        try:
            conn = self._conn()
            if downloads_repo.auto_download_next(conn, profile_id) <= 0:
                return  # INV-8: off unless the profile turned it on
            if item in self._auto_memo:
                return
            if len(self._auto_memo) >= _AUTO_MEMO_MAX:
                self._auto_memo.clear()
            self._auto_memo.add(item)
            ids = auto_download.plan_next(
                conn, self._registry, self._index, get_files_settings(conn), self._caches, profile_id, unit_id
            )
            for uid in ids:
                if limits.refusal(conn, profile_id) is not None:
                    break
                jobs_repo.insert_download(conn, uid, profile_id)
            if ids:
                self.wake()
        except Exception:  # noqa: BLE001  (a hint must never break anything)
            log.warning("auto-download planning failed", exc_info=True)


# ---- helpers -----------------------------------------------------------------------------------------
def _label(unit: catalog_read.UnitRow) -> str:
    return unit.title or (f"#{unit.number}" if unit.number else "unit")


def _page_file(staging: Path, i: int) -> Path | None:
    return next(iter(sorted(staging.glob(f"{i + 1:04d}.*"))), None)


def _reconcile_staging(staging: Path, desc: PageDescriptor) -> None:
    """Keep pages of the same descriptor version; any other version wipes the staged pages (no mixed chapters)."""
    marker = staging / "desc.json"
    want = {"version": desc.version, "count": desc.count}
    try:
        have = json.loads(marker.read_text())
    except (OSError, ValueError):
        have = None
    if have != want:
        for p in staging.iterdir():
            if p.is_file():
                p.unlink(missing_ok=True)
        tmp = staging / "desc.json.part"
        tmp.write_text(json.dumps(want))
        os.replace(tmp, marker)
