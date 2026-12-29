"""ReaderFetcher: the only path from the reader to adapters for pages, descriptors and book files.

Speed design (ARCHITECTURE 8.2, PERF-CACHE-004/PERF-CONC-010, PERF-CONC-002):
- cache first (RAM tier, then disk promoted to RAM): a hit touches no adapter, network or database;
- every miss is a *task* keyed by its cache key (single-flight); a waiter joins the task and raises its
  ticket, so a queued prefetch becomes VIEW in place and costs one upstream call;
- workers take the highest-priority, oldest task; one worker is reserved for priorities <= RESERVED_FOR, so
  prefetch can never keep the page on screen from starting; the queue is bounded and old prefetch expires.
"""

from __future__ import annotations

import logging
import threading
import time
from collections import OrderedDict
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import TYPE_CHECKING, Any, Literal

from oneshelf.core import clock as wall_clock
from oneshelf.core.caches import Caches
from oneshelf.core.diskcache import CachedFile
from oneshelf.core.imagecheck import check_image
from oneshelf.files.local_index import LocalIndex
from oneshelf.files.types import LocalFile
from oneshelf.reader import books as books_mod
from oneshelf.reader.local import LocalPages
from oneshelf.reader.local import page_key as local_page_key
from oneshelf.reader.pages import TtlMemo
from oneshelf.reader.parsed import ParsedEntries
from oneshelf.reader.pdf_types import PdfError, PdfInfo, PdfRenderer
from oneshelf.reader.verify import Verifier
from oneshelf.settings import defaults
from oneshelf.sources.base import (
    RESERVED_FOR,
    FileRef,
    PageDescriptor,
    Priority,
    SourceError,
    SourceRegistry,
    Ticket,
)

if TYPE_CHECKING:
    from oneshelf.reader.prefetch import Job

log = logging.getLogger("oneshelf.reader.fetcher")


@dataclass(frozen=True)
class UnitRef:
    unit_id: str
    source_id: str
    unit_key: str
    quality: str
    page_source: Literal["images", "pdf"] = "images"
    # INV-11: the permanent file this unit is read from (None: cache, then source). Not part of the identity.
    local: LocalFile | None = field(default=None, compare=False)


@dataclass(frozen=True)
class PageTiming:
    source: Literal["ram", "disk", "miss", "local"]
    wait_ms: float = 0.0
    fetch_ms: float = 0.0
    check_ms: float = 0.0
    disk_ms: float = 0.0


@dataclass(frozen=True)
class BookState:
    kind: Literal["cached", "downloading", "absent", "failed"]
    received: int = 0
    total: int | None = None
    error: BaseException | None = None


@dataclass
class FetcherStats:
    queued: int = 0
    queued_by_priority: dict[Priority, int] = field(default_factory=dict)
    in_flight: int = 0
    hits: int = 0
    misses: int = 0


def desc_key(unit: UnitRef) -> str:
    if unit.page_source == "pdf":
        # a downloaded edition never shares a descriptor with a cached one (its page keys derive from it)
        return f"desc:{unit.unit_id}:pdf" + (f":{unit.local.version}" if unit.local else "")
    return f"desc:{unit.unit_id}:{unit.quality}"


def page_key(unit: UnitRef, desc: PageDescriptor, index: int) -> str:
    return f"page:{unit.unit_id}:{desc.version}:{desc.quality}:{index}"


def book_key(unit: UnitRef) -> str:
    return f"book:{unit.unit_id}"


def _local_task_key(unit: UnitRef, index: int) -> str:
    assert unit.local is not None  # noqa: S101
    return local_page_key(unit.unit_id, unit.local.version, index)


def pdf_desc(unit: UnitRef, info: PdfInfo) -> PageDescriptor:
    """A PageDescriptor view of a PDF, so one page path serves images and rendered PDF pages."""
    return PageDescriptor(
        unit.unit_key,
        info.version,
        f"pdf{defaults.PDF_RENDER_WIDTH}",
        tuple(str(i) for i in range(info.page_count)),
        wall_clock.now_iso(),
    )


class _Task:
    def __init__(
        self,
        key: str,
        kind: str,
        unit: UnitRef,
        index: int | None,
        priority: Priority,
        seq: int,
        now: float,
        origin: str | None,
    ) -> None:
        self.key = key
        self.keys = [key]
        self.kind = kind
        self.unit = unit
        self.index = index
        self.ticket = Ticket(priority)
        self.seq = seq
        self.enq = now
        self.origin = origin
        self.state: Literal["queued", "running", "done", "dropped"] = "queued"
        self.event = threading.Event()
        self.waiters = 0
        self.run: Callable[[_Task], Any] = lambda t: None
        self.result: Any = None
        self.error: BaseException | None = None
        self.submitted = time.perf_counter()
        self.started = 0.0
        self.fetch_ms = 0.0
        self.check_ms = 0.0
        self.disk_ms = 0.0
        self.low = False
        self.dest: Path | None = None
        self.total: int | None = None
        # descriptor tasks: pages to schedule once the descriptor is stored, as {index: planned priority}
        self.then: dict[int, Priority] = {}
        self.then_closed = False


class ReaderFetcher:
    def __init__(
        self,
        registry: SourceRegistry,
        caches: Caches,
        *,
        workers: int = defaults.READER_FETCH_WORKERS,
        clock: Callable[[], float] = time.monotonic,
        pdf_renderer: PdfRenderer | None = None,
    ) -> None:
        from oneshelf.reader.epub import EpubStore  # local: epub imports nothing from here

        self.registry = registry
        self.caches = caches
        self.pdf_renderer = pdf_renderer
        self.verifier = Verifier(caches)
        self.epub = EpubStore(caches)
        self._descs = ParsedEntries(caches.descriptors, PageDescriptor.from_json)
        self.local_index: LocalIndex | None = None
        self.local_pages: LocalPages | None = None
        self.unit_memo: TtlMemo[Any] = TtlMemo(defaults.PAGE_UNIT_MEMO_TTL_S, clock)
        # pages the source answered "not found" for (its detail), and units whose descriptor was refreshed over it
        self._gone: TtlMemo[str] = TtlMemo(defaults.PAGE_GONE_TTL_S, clock)
        self._refreshed: TtlMemo[bool] = TtlMemo(defaults.PAGE_GONE_TTL_S, clock)
        self._book_refs: TtlMemo[FileRef] = TtlMemo(defaults.BOOK_REF_TTL_S, clock)
        self._book_ref_locks: dict[str, threading.Lock] = {}
        self._clock = clock
        self._cv = threading.Condition()
        self._tasks: dict[str, _Task] = {}
        self._queued: dict[str, _Task] = {}
        self._failed: dict[str, BaseException] = {}
        self._seq = 0
        self._closed = False
        self._hits = 0
        self._misses = 0
        self._opened: OrderedDict[str, str] = OrderedDict()
        self._threads: list[threading.Thread] = []
        # prefetch may occupy at most half the workers (and never all of them): the rest stay free for
        # VIEW/NEAR/INTERACTIVE work, and a queued prefetch is still in our queue (promotable) when its page is asked for
        self._low_limit = max(1, min(workers - 1, workers // 2))
        self._running_low = 0
        for i in range(max(0, workers)):
            t = threading.Thread(target=self._worker, name=f"reader-fetch-{i}", daemon=True)
            t.start()
            self._threads.append(t)

    # ---- local files (INV-11) ------------------------------------------------------------------
    def attach_local(self, index: LocalIndex, store: Any) -> None:
        """Wire the permanent files in (``store`` has ``path_of``): readers then prefer them to cache and source."""
        self.local_index = index
        self.local_pages = LocalPages(store, self.caches.mem)
        self.epub.path_of = store.path_of

    def _local_pages(self) -> LocalPages:
        if self.local_pages is None:
            raise SourceError("unavailable", "local files are not available")
        return self.local_pages

    def page_cached(self, unit: UnitRef, desc: PageDescriptor, index: int) -> bool:
        """True when the page is in RAM (local) or in the cache tiers; never touches the disk (request threads)."""
        if unit.local is not None and unit.page_source == "images":
            return self._local_pages().cached(unit.local, index)
        return self.caches.pages.contains_known(page_key(unit, desc, index)) is True

    def book_path(self, unit: UnitRef) -> Path:
        """The file a book is read from: the permanent local file when usable, else the ``books`` cache entry."""
        if unit.local is not None and self.epub.path_of is not None:
            return self.epub.path_of(unit.local)
        got = self.caches.books.get(book_key(unit))
        if got is None:
            raise SourceError("unavailable", "book file not cached")
        return got.path

    # ---- descriptors -------------------------------------------------------------------------
    def _cached_desc(self, unit: UnitRef) -> PageDescriptor | None:
        if unit.local is not None and unit.page_source == "images":
            return self._local_pages().descriptor(unit.local)
        if unit.page_source != "pdf":
            return self._descs.get(desc_key(unit))
        raw = self.caches.descriptors.get_json(desc_key(unit))
        if raw is None:
            return None
        try:
            return pdf_desc(unit, PdfInfo(raw["version"], int(raw["page_count"]), tuple(raw["aspects"])))
        except (KeyError, TypeError, ValueError):
            return None

    def descriptor_ex(self, unit: UnitRef, priority: Priority) -> tuple[PageDescriptor, bool]:
        """(descriptor, answered_from_cache). Offline-safe when cached."""
        if unit.page_source == "pdf":
            info = self.pdf_info(unit, priority)
            return pdf_desc(unit, info), True
        cached = self._cached_desc(unit)
        if cached is not None:
            return cached, True
        task = self._submit(
            desc_key(unit), "descriptor", unit, None, priority, self._run_descriptor, waiter=True
        )
        return self._wait(task, defaults.GOVERNOR_MAX_WAIT_S[priority] + 5), False

    def descriptor(self, unit: UnitRef, priority: Priority) -> PageDescriptor:
        return self.descriptor_ex(unit, priority)[0]

    def _run_descriptor(self, t: _Task) -> PageDescriptor:
        # the request thread plans with the disk-free ``contains_known``, so a descriptor on disk that the startup
        # scan has not indexed yet may reach here: look once (worker thread) before asking the source
        desc = self._cached_desc(t.unit)
        if desc is None:
            adapter = self.registry.get(t.unit.source_id)
            desc = adapter.page_descriptor(t.unit.unit_key, ticket=t.ticket)
            self.caches.descriptors.put_json(desc_key(t.unit), desc.to_json())
        with self._cv:
            follow = dict(t.then)
            t.then_closed = True
        self._schedule_pages(t.unit, follow, t.origin)
        return desc

    def _schedule_pages(self, unit: UnitRef, pages: dict[int, Priority], origin: str | None) -> None:
        """Page jobs that waited for a descriptor; each keeps the priority it was planned with (never above)."""
        from oneshelf.reader.prefetch import Job  # local: prefetch imports UnitRef from this module

        for index, prio in sorted(pages.items()):
            try:
                self._schedule_one(Job("page", unit, prio, index, origin))
            except Exception:  # noqa: BLE001
                log.debug("could not schedule page %s of %s", index, unit.unit_id, exc_info=True)

    def pdf_info(self, unit: UnitRef, priority: Priority) -> PdfInfo:
        raw = self.caches.descriptors.get_json(desc_key(unit))
        if raw is not None:
            try:
                return PdfInfo(raw["version"], int(raw["page_count"]), tuple(raw["aspects"]))
            except (KeyError, TypeError, ValueError):
                pass
        task = self._submit(
            desc_key(unit), "descriptor", unit, None, priority, self._run_pdf_info, waiter=True
        )
        return self._wait(task, defaults.PDF_PAGE_TIMEOUT_S + 5)

    def _run_pdf_info(self, t: _Task) -> PdfInfo:
        if self.pdf_renderer is None:
            raise RuntimeError("no PDF renderer configured")
        info = self.pdf_renderer.info(self.book_path(t.unit))
        self.caches.descriptors.put_json(
            desc_key(t.unit),
            {"version": info.version, "page_count": info.page_count, "aspects": list(info.aspects)},
        )
        return info

    # ---- pages -------------------------------------------------------------------------------
    def page(
        self, unit: UnitRef, desc: PageDescriptor, index: int, priority: Priority, *, timeout_s: float
    ) -> CachedFile:
        return self.page_timed(unit, desc, index, priority, timeout_s=timeout_s)[0]

    def page_timed(
        self, unit: UnitRef, desc: PageDescriptor, index: int, priority: Priority, *, timeout_s: float
    ) -> tuple[CachedFile, PageTiming]:
        local = unit.local is not None and unit.page_source == "images"
        key = _local_task_key(unit, index) if local else page_key(unit, desc, index)
        hit = (
            self._local_pages().peek(unit.local, index)
            if local and unit.local
            else self.caches.pages.get(key)
        )
        if hit is not None:
            with self._cv:
                self._hits += 1
            return hit, PageTiming(hit.tier, disk_ms=hit.disk_ms)
        self._raise_if_gone(key)
        with self._cv:
            self._misses += 1
        task = self._submit(
            key, "page", unit, index, priority, self._page_runner(unit, desc, index), waiter=True
        )
        result: CachedFile = self._wait(task, timeout_s)
        if local:  # read from the content disk, not fetched: no governor, no network
            return result, PageTiming(
                "local", wait_ms=max(0.0, (task.started - task.submitted) * 1000), disk_ms=task.disk_ms
            )
        return result, PageTiming(
            "miss",
            wait_ms=max(0.0, (task.started - task.submitted) * 1000),
            fetch_ms=task.fetch_ms,
            check_ms=task.check_ms,
            disk_ms=task.disk_ms,
        )

    def _raise_if_gone(self, key: str) -> None:
        """A removed page costs the source's small budget once, not on every preload, view and retry."""
        detail = self._gone.get(key)
        if detail is not None:
            raise SourceError("not_found", detail)

    def _page_runner(self, unit: UnitRef, desc: PageDescriptor, index: int) -> Callable[[_Task], CachedFile]:
        def run(t: _Task) -> CachedFile:
            return self._fetch_page_now(t, unit, desc, index)

        return run

    def _fetch_page_now(self, t: _Task, unit: UnitRef, desc: PageDescriptor, index: int) -> CachedFile:
        if unit.local is not None and unit.page_source == "images":
            t0 = time.perf_counter()
            cf = self._local_pages().page(unit.local, index)  # same queue and priorities, no governor
            t.disk_ms = (time.perf_counter() - t0) * 1000
            return cf
        key = page_key(unit, desc, index)
        again = self.caches.pages.get(key)
        if again is not None:  # filled while this task waited in the queue
            return again
        if unit.page_source == "pdf":
            return self._render_pdf_page(t, unit, desc, index)
        adapter = self.registry.get(unit.source_id)
        t0 = time.perf_counter()
        try:
            img = adapter.fetch_page(unit.unit_key, desc, index, ticket=t.ticket)
        except SourceError as e:
            if e.code != "not_found" or not 0 <= index < desc.count:
                raise
            # the source says this version of the unit is gone: drop the descriptor, refetch it once
            fresh = self._refreshed_desc(t, unit, desc)
            if fresh is None or not 0 <= index < fresh.count:
                self._gone.put(key, e.detail)
                raise
            desc, key = fresh, page_key(unit, fresh, index)
            try:
                img = adapter.fetch_page(unit.unit_key, desc, index, ticket=t.ticket)
            except SourceError as again_e:
                if again_e.code == "not_found":
                    self._gone.put(key, again_e.detail)
                raise
        t1 = time.perf_counter()
        info = check_image(img.data, max_bytes=defaults.PAGE_MAX_BYTES)
        t2 = time.perf_counter()
        cf = self.caches.pages.put_bytes(key, img.data, info.media_type)
        t3 = time.perf_counter()
        t.fetch_ms, t.check_ms, t.disk_ms = (t1 - t0) * 1000, (t2 - t1) * 1000, (t3 - t2) * 1000
        self.verifier.enqueue(key)
        return cf

    def _refreshed_desc(self, t: _Task, unit: UnitRef, old: PageDescriptor) -> PageDescriptor | None:
        """The unit's page list asked for again, once per ``PAGE_GONE_TTL_S``; None when it was asked for a moment ago
        and still lists the page that failed (the page is gone, not the unit's version)."""
        dkey = desc_key(unit)
        if self._refreshed.get(dkey):
            known = self._cached_desc(unit)
            return known if known is not None and known.version != old.version else None
        self._refreshed.put(dkey, True)
        try:
            desc = self.registry.get(unit.source_id).page_descriptor(unit.unit_key, ticket=t.ticket)
        except BaseException:
            self._refreshed.pop(dkey)
            self.caches.descriptors.evict(dkey)
            raise
        self.caches.descriptors.put_json(dkey, desc.to_json())
        return desc

    def _render_pdf_page(self, t: _Task, unit: UnitRef, desc: PageDescriptor, index: int) -> CachedFile:
        if self.pdf_renderer is None:
            raise RuntimeError("no PDF renderer configured")
        path = self.book_path(unit)
        t0 = time.perf_counter()
        data = self.pdf_renderer.render(
            path, index, width_px=defaults.PDF_RENDER_WIDTH, priority=t.ticket.priority
        )
        t1 = time.perf_counter()
        info = check_image(data, max_bytes=defaults.PAGE_MAX_BYTES)
        t2 = time.perf_counter()
        cf = self.caches.pages.put_bytes(page_key(unit, desc, index), data, info.media_type)
        t3 = time.perf_counter()
        t.fetch_ms, t.check_ms, t.disk_ms = (t1 - t0) * 1000, (t2 - t1) * 1000, (t3 - t2) * 1000
        self.verifier.enqueue(page_key(unit, desc, index))
        return cf

    # ---- book files --------------------------------------------------------------------------
    def start_book(self, unit: UnitRef, priority: Priority, warm_index: int | None = None) -> None:
        """Begin the (single-flight) download; returns at once."""
        if unit.local is not None or self.caches.books.contains(book_key(unit)):
            return
        self._submit(book_key(unit), "book", unit, warm_index, priority, self._run_book, waiter=False)

    def book(self, unit: UnitRef, priority: Priority, *, timeout_s: float) -> CachedFile:
        got = self.caches.books.get(book_key(unit))
        if got is not None:
            return got
        task = self._submit(book_key(unit), "book", unit, None, priority, self._run_book, waiter=True)
        self._wait(task, timeout_s)
        again = self.caches.books.get(book_key(unit))
        if again is None:
            raise SourceError("unavailable", "book file missing after download")
        return again

    def book_state(self, unit: UnitRef) -> BookState:
        if unit.local is not None:
            return BookState("cached")
        key = book_key(unit)
        if self.caches.books.contains(key):
            return BookState("cached")
        with self._cv:
            task = self._tasks.get(key)
            if task is not None:
                received = 0
                if task.dest is not None:
                    try:
                        received = task.dest.stat().st_size
                    except OSError:
                        received = 0
                return BookState("downloading", received, task.total)
            err = self._failed.pop(key, None)
        if err is not None:
            return BookState("failed", error=err)
        return BookState("absent")

    def book_ref(self, unit: UnitRef, *, ticket: Ticket | None = None) -> FileRef:
        """The source's FileRef for ``unit``: one ``book_file()`` call per unit per ``BOOK_REF_TTL_S``, shared by the
        classification of a cold open and the download job (single-flight per unit)."""
        hit = self._book_refs.get(unit.unit_id)
        if hit is not None:
            return hit
        with self._cv:
            lock = self._book_ref_locks.setdefault(unit.unit_id, threading.Lock())
        with lock:
            hit = self._book_refs.get(unit.unit_id)
            if hit is not None:
                return hit
            ref = self.registry.get(unit.source_id).book_file(unit.unit_key, ticket=ticket)
            self._book_refs.put(unit.unit_id, ref)
            return ref

    def _run_book(self, t: _Task) -> None:
        unit = t.unit
        adapter = self.registry.get(unit.source_id)
        try:
            ref = self.book_ref(unit)
            max_bytes = defaults.PDF_MAX_BYTES if ref.format == "pdf" else defaults.BOOK_MAX_BYTES
            dest = self.caches.books.path_for_new(book_key(unit))
            t.dest, t.total = dest, ref.size_hint
            try:
                adapter.fetch_book(ref, dest, max_bytes=max_bytes, ticket=t.ticket)
                media = books_mod.validate_book(dest, ref.format)
                self.caches.books.put_file(book_key(unit), dest, media)
                self._forget_derived(unit, ref.format)
            except BaseException:
                dest.unlink(missing_ok=True)
                self._book_refs.pop(unit.unit_id)  # the link may be stale: the next attempt asks again
                raise
        except BaseException as e:
            with self._cv:
                self._failed[book_key(unit)] = e
            raise
        if ref.format == "epub" and t.index is not None:
            try:
                self.epub.warm(unit.unit_id, t.index)
            except books_mod.BookInvalid:
                log.info("warm of %s failed: invalid book", unit.unit_id)

    def _forget_derived(self, unit: UnitRef, fmt: str) -> None:
        """A file fetched again may be another edition: what was made from the old one must not be served with it.
        (Rendered PDF pages carry the content version in their key, so only the descriptor is stale.)"""
        if fmt == "pdf":
            self.caches.descriptors.evict(desc_key(replace(unit, page_source="pdf", local=None)))
        else:
            self.epub.forget(unit.unit_id)

    # ---- prefetch ----------------------------------------------------------------------------
    def schedule(self, unit: UnitRef, jobs: Sequence[Job]) -> None:
        """Fire and forget. Re-scheduling a queued job moves it to the back (the plan's order wins) and
        never lowers its priority."""
        for job in jobs:
            try:
                self._schedule_one(job)
            except Exception:  # noqa: BLE001  (planning must never break the request that triggered it)
                log.debug("could not schedule %s", job, exc_info=True)

    def _schedule_one(self, job: Job) -> None:
        u = job.unit
        if job.kind == "descriptor":
            if (
                u.local is not None and u.page_source == "images"
            ):  # a local descriptor needs no task: pages now
                from oneshelf.reader.prefetch import (
                    Job as PageJob,
                )  # local: prefetch imports UnitRef from here

                for i in job.then_pages:
                    self._schedule_one(PageJob("page", u, job.priority, i, job.origin))
                return
            if u.page_source == "pdf" or self.caches.descriptors.contains_known(desc_key(u)):
                return
            self._submit_descriptor(u, job.priority, job.origin, {i: job.priority for i in job.then_pages})
        elif job.kind == "page":
            if job.index is None:
                return
            desc = self._cached_desc(u)
            if desc is None:
                if u.page_source == "pdf":
                    return
                # no descriptor yet: join (or queue) the one descriptor task, which schedules this page after it
                self._submit_descriptor(u, job.priority, job.origin, {job.index: job.priority})
                return
            local = u.local is not None and u.page_source == "images"
            if job.index >= desc.count:
                return
            if local and u.local is not None:
                if self._local_pages().cached(u.local, job.index):
                    return
            elif (
                self.caches.pages.contains_known(page_key(u, desc, job.index)) is True
                or self._gone.get(page_key(u, desc, job.index)) is not None
            ):
                return
            self._submit(
                _local_task_key(u, job.index) if local else page_key(u, desc, job.index), "page", u, job.index, job.priority,
                self._page_runner(u, desc, job.index), origin=job.origin, refresh=True,
            )  # fmt: skip
        elif job.kind == "book":
            if u.local is not None or self.caches.books.contains(book_key(u)):
                if job.index is not None:
                    self._submit(
                        f"warm:{u.unit_id}",
                        "spine",
                        u,
                        job.index,
                        job.priority,
                        self._run_warm,
                        origin=job.origin,
                        refresh=True,
                    )
                return
            self._submit(
                book_key(u),
                "book",
                u,
                job.index,
                job.priority,
                self._run_book,
                origin=job.origin,
                refresh=True,
            )
        elif job.kind == "spine":
            if job.index is None:
                return
            if not self.epub.spine_cached(u.unit_id, job.index, local=u.local):
                self._submit(
                    f"spine:{u.unit_id}:{job.index}", "spine", u, job.index, job.priority,
                    self._run_spine, origin=job.origin, refresh=True,
                )  # fmt: skip

    def _submit_descriptor(
        self, unit: UnitRef, priority: Priority, origin: str | None, then: dict[int, Priority]
    ) -> None:
        """Queue (or join) the unit's single descriptor task and attach the pages that follow it."""
        task = self._submit(
            desc_key(unit), "descriptor", unit, None, priority, self._run_descriptor, origin=origin,
            refresh=True, then=then,
        )  # fmt: skip
        with self._cv:
            late = task.then_closed  # the task stored its descriptor before our pages were attached
        if late:
            self._schedule_pages(unit, then, origin)

    def _run_warm(self, t: _Task) -> None:
        if t.index is not None:
            self.epub.warm(t.unit.unit_id, t.index, local=t.unit.local)

    def _run_spine(self, t: _Task) -> None:
        if t.index is not None:
            self.epub.spine(t.unit.unit_id, t.index, local=t.unit.local)

    def forget(self, unit_id: str) -> int:
        """Drop queued (not started) AHEAD/PREFETCH jobs planned for ``unit_id``; started fetches finish."""
        with self._cv:
            victims = [
                t
                for t in self._queued.values()
                if t.origin == unit_id and t.ticket.priority >= Priority.AHEAD and t.waiters == 0
            ]
            for t in victims:
                self._drop_locked(t)
            return len(victims)

    def opened(self, session_key: str, unit_id: str) -> None:
        """A session opened ``unit_id``: drop what was queued for the unit it had open before (best effort)."""
        with self._cv:
            prev = self._opened.pop(session_key, None)
            self._opened[session_key] = unit_id
            while len(self._opened) > 1000:
                self._opened.popitem(last=False)
        if prev is not None and prev != unit_id:
            self.forget(prev)

    # ---- introspection -------------------------------------------------------------------------
    def stats(self) -> FetcherStats:
        with self._cv:
            self._purge_locked()
            by: dict[Priority, int] = {}
            for t in self._queued.values():
                by[t.ticket.priority] = by.get(t.ticket.priority, 0) + 1
            return FetcherStats(
                len(self._queued), by, len(self._tasks) - len(self._queued), self._hits, self._misses
            )

    def has_queued(self, unit: UnitRef, kind: str, index: int | None) -> bool:
        with self._cv:
            return any(
                t.unit.unit_id == unit.unit_id and t.kind == kind and t.index == index
                for t in self._queued.values()
            )

    def queue_order(self, unit: UnitRef) -> list[int | None]:
        """Page indexes of ``unit`` in the order workers would take them."""
        with self._cv:
            ts = sorted(
                (t for t in self._queued.values() if t.unit.unit_id == unit.unit_id and t.kind == "page"),
                key=lambda t: (t.ticket.priority, t.seq),
            )
            return [t.index for t in ts]

    def wait_idle(self, timeout: float = 10.0) -> bool:
        end = time.monotonic() + timeout
        with self._cv:
            while self._tasks:
                left = end - time.monotonic()
                if left <= 0:
                    return False
                self._cv.wait(min(left, 0.05))
        return True

    def close(self) -> None:
        with self._cv:
            self._closed = True
            self._cv.notify_all()
        for t in self._threads:
            t.join(timeout=2)
        self.verifier.close()
        self.epub.close()
        if self.local_pages is not None:
            self.local_pages.close()

    # ---- machinery -----------------------------------------------------------------------------
    def _submit(
        self,
        key: str,
        kind: str,
        unit: UnitRef,
        index: int | None,
        priority: Priority,
        run: Callable[[_Task], Any],
        *,
        waiter: bool = False,
        origin: str | None = None,
        refresh: bool = False,
        then: dict[int, Priority] | None = None,
    ) -> _Task:
        with self._cv:
            task = self._tasks.get(key)
            if task is not None:
                if then and not task.then_closed:
                    for i, p in then.items():
                        task.then[i] = min(p, task.then.get(i, p))
                before = task.ticket.priority
                task.ticket.raise_to(priority)
                if task.ticket.priority < before and task.state == "queued":
                    self._cv.notify()  # a promoted job may now be eligible for an idle worker
                if refresh and task.state == "queued":
                    self._seq += 1
                    task.seq = self._seq
                    task.enq = self._clock()
                    task.origin = origin
                if waiter:
                    task.waiters += 1
                return task
            self._seq += 1
            task = _Task(key, kind, unit, index, priority, self._seq, self._clock(), origin)
            task.run = run
            task.then = dict(then or {})
            task.waiters = 1 if waiter else 0
            self._tasks[key] = task
            self._queued[key] = task
            self._enforce_bound_locked()
            self._cv.notify()
            return task

    def _wait(self, task: _Task, timeout_s: float) -> Any:
        try:
            if not task.event.wait(timeout_s):
                raise SourceError("unavailable", "timed out waiting for the source", retry_after=1.0)
        finally:
            with self._cv:
                task.waiters -= 1
        if task.error is not None:
            raise task.error
        return task.result

    def _drop_locked(self, t: _Task) -> None:
        self._queued.pop(t.key, None)
        for k in t.keys:
            if self._tasks.get(k) is t:
                del self._tasks[k]
        t.state = "dropped"
        t.error = SourceError("unavailable", "prefetch dropped")
        t.event.set()
        self._cv.notify_all()

    def _enforce_bound_locked(self) -> None:
        while len(self._queued) > defaults.PREFETCH_QUEUE_MAX:
            droppable = [t for t in self._queued.values() if t.waiters == 0]
            if not droppable:
                return
            victim = max(droppable, key=lambda t: (t.ticket.priority, -t.seq))
            self._drop_locked(victim)

    def _purge_locked(self) -> None:
        now = self._clock()
        for t in [
            t for t in self._queued.values() if t.waiters == 0 and now - t.enq > defaults.PREFETCH_TASK_TTL_S
        ]:
            self._drop_locked(t)

    def _take(self) -> _Task | None:
        with self._cv:
            while True:
                if self._closed:
                    return None
                self._purge_locked()
                best: _Task | None = None
                low_ok = self._running_low < self._low_limit
                for t in self._queued.values():
                    if not low_ok and t.ticket.priority > RESERVED_FOR:
                        continue
                    if best is None or (t.ticket.priority, t.seq) < (best.ticket.priority, best.seq):
                        best = t
                if best is not None:
                    del self._queued[best.key]
                    best.state = "running"
                    best.low = best.ticket.priority > RESERVED_FOR
                    if best.low:
                        self._running_low += 1
                    best.started = time.perf_counter()
                    return best
                self._cv.wait(1.0)

    def _worker(self) -> None:
        while (t := self._take()) is not None:
            try:
                t.result = t.run(t)
            except BaseException as e:  # noqa: BLE001  (handed to the waiters / logged for prefetch)
                t.error = e
                if t.waiters <= 0 and not isinstance(e, SourceError | PdfError | books_mod.BookInvalid):
                    log.warning("reader task %s failed", t.kind, exc_info=True)
                else:
                    log.debug("reader task %s failed: %s", t.kind, e)
            finally:
                with self._cv:
                    t.state = "done"
                    if t.low:
                        self._running_low -= 1
                    for k in t.keys:
                        if self._tasks.get(k) is t:
                            del self._tasks[k]
                    t.event.set()
                    self._cv.notify_all()
