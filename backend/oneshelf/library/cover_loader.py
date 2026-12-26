"""Background cover loading (ARCHITECTURE 8.4a): a cover never holds a browser connection while a site is slow.

A browser opens six HTTP/1.1 connections to the server. When each cover request waited for its source, a results
page filled all six and the next tap (open a work, open a chapter) queued behind pictures. Here every missing cover
is a task on its source's own lane: ``warm`` queues the covers of a listing as soon as the listing arrives, and
``wait`` joins the task for at most ``COVER_WAIT_S`` and then gives the connection back (the browser asks again).

- single-flight per cover; a request raises its task's ticket in place, never duplicates it (PERF-CACHE-004);
- a cover goes after every other request of its priority (``Ticket.after_peers``): opening a book first;
- one lane per source, so a slow site only delays its own covers; budgets stay the governor's;
- a failure is remembered for ``COVER_FAILURE_TTL_S`` (a "not found" for ``COVER_NOT_FOUND_BACKOFF_S``, growing
  while the site keeps saying it): asking again costs the source nothing;
- a cover over ``COVER_SHRINK_OVER_BYTES`` is stored at display size (``core/coverthumb.py``); one cached before
  that rule is replaced in the background the first time it is asked for;
- the ``covers`` bookkeeping is written here, off the request path, several rows per commit (P-7).
"""

from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path

from oneshelf.core.coverthumb import shrink_cover
from oneshelf.core.diskcache import CachedFile, DiskCache, sniff_media_type
from oneshelf.core.imagecheck import check_image
from oneshelf.db.connection import connect, transaction
from oneshelf.library import catalog_write
from oneshelf.settings import defaults
from oneshelf.sources.base import FetchedImage, Priority, SourceError, Ticket

log = logging.getLogger("oneshelf.covers")

Fetch = Callable[[str, str, Ticket], FetchedImage]  # (source_id, url, ticket)


@dataclass(eq=False)
class _Task:
    cover_id: str
    url: str
    ticket: Ticket
    order: tuple[int, int]  # (newest listing first, position in it)
    done: threading.Event = field(default_factory=threading.Event)
    result: CachedFile | None = None
    error: Exception | None = None


@dataclass
class _Lane:
    queue: list[_Task] = field(default_factory=list)
    workers: int = 0
    fetched: list[tuple[str, CachedFile]] = field(default_factory=list)


class CoverLoader:
    def __init__(
        self,
        cache: DiskCache,
        db_path: Path,
        fetch: Fetch,
        *,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._cache = cache
        self._db_path = db_path
        self._fetch = fetch
        self._clock = clock
        self._lock = threading.Lock()
        self._lanes: dict[str, _Lane] = {}
        self._tasks: dict[str, _Task] = {}
        self._failed: dict[str, tuple[float, Exception, float]] = {}  # when, what, how long it is kept
        self._misses: dict[str, int] = {}  # "not found" answers in a row, per cover
        self._batch = 0
        self._closed = False
        self._threads: list[threading.Thread] = []
        self._shrinker = ThreadPoolExecutor(max_workers=1, thread_name_prefix="covers-shrink")
        self._shrink_seen: set[str] = set()  # once per cover and process

    # ---- entry points ----------------------------------------------------------------------
    def warm(self, source_id: str, covers: Sequence[tuple[str, str, Priority]]) -> None:
        """Queue ``(cover_id, url, priority)`` of one listing; returns at once and never touches the disk."""
        with self._lock:
            self._batch += 1
            batch = self._batch
            for n, (cover_id, url, priority) in enumerate(covers):
                if self._cache.contains_known(cover_id) is not True and not self._failure(cover_id):
                    self._submit(source_id, cover_id, url, priority, (-batch, n))

    def wait(
        self, source_id: str, cover_id: str, url: str, priority: Priority, timeout_s: float | None
    ) -> CachedFile | None:
        """The cover, ``None`` when it is still on its way after ``timeout_s``, or the fetch's own error."""
        with self._lock:
            failure = self._failure(cover_id)
            if failure is not None:
                raise failure
            task = self._submit(source_id, cover_id, url, priority, (-self._batch, 0))
        if not task.done.wait(timeout_s):
            return None
        if task.error is not None:
            raise task.error
        return task.result

    def shrink_later(self, cover_id: str, hit: CachedFile) -> None:
        """A cache hit stored at full size: serve it now, replace it in the background. Cheap enough for E28."""
        if hit.size <= defaults.COVER_SHRINK_OVER_BYTES:
            return
        with self._lock:
            if self._closed or cover_id in self._shrink_seen:
                return
            self._shrink_seen.add(cover_id)
            self._shrinker.submit(self._shrink_cached, cover_id)

    def close(self, deadline: float) -> None:
        """Queued covers are dropped (they are disposable); a running fetch gets until ``deadline`` (monotonic)."""
        with self._lock:
            self._closed = True
            self._shrinker.shutdown(wait=False, cancel_futures=True)
            for lane in self._lanes.values():
                for task in lane.queue:
                    self._finish(task, None, SourceError("unavailable", "shutting down"))
                lane.queue.clear()
            threads = list(self._threads)
        for t in threads:
            t.join(timeout=max(0.0, deadline - time.monotonic()))

    # ---- queue (all under the lock) --------------------------------------------------------
    def _failure(self, cover_id: str) -> Exception | None:
        got = self._failed.get(cover_id)
        if got is None:
            return None
        if self._clock() - got[0] < got[2]:
            return got[1]
        del self._failed[cover_id]
        return None

    def _wait_after(self, cover_id: str, error: Exception) -> float:
        """How long a failure is remembered: short, or growing while the site keeps saying it has no cover."""
        if not (isinstance(error, SourceError) and error.code == "not_found"):
            self._misses.pop(cover_id, None)
            return defaults.COVER_FAILURE_TTL_S
        steps = defaults.COVER_NOT_FOUND_BACKOFF_S
        n = self._misses.get(cover_id, 0)
        self._misses[cover_id] = n + 1
        return steps[min(n, len(steps) - 1)]

    def _submit(
        self, source_id: str, cover_id: str, url: str, priority: Priority, order: tuple[int, int]
    ) -> _Task:
        task = self._tasks.get(cover_id)
        if task is not None:
            task.ticket.raise_to(priority)
            return task
        task = _Task(cover_id, url, Ticket(priority, after_peers=True), order)
        if self._closed:
            self._finish(task, None, SourceError("unavailable", "shutting down"))
            return task
        lane = self._lanes.setdefault(source_id, _Lane())
        self._tasks[cover_id] = task
        lane.queue.append(task)
        if len(lane.queue) > defaults.COVER_QUEUE_MAX:
            self._drop_least_wanted(lane)
        if lane.workers < defaults.COVER_WORKERS_PER_SOURCE:
            lane.workers += 1
            t = threading.Thread(
                target=self._work, args=(source_id, lane), name=f"covers-{source_id}", daemon=True
            )
            self._threads = [x for x in self._threads if x.is_alive()] + [t]
            t.start()
        return task

    @staticmethod
    def _rank(task: _Task) -> tuple[int, int, int]:
        return (int(task.ticket.priority), *task.order)

    def _drop_least_wanted(self, lane: _Lane) -> None:
        worst = max(lane.queue, key=self._rank)
        lane.queue.remove(worst)
        self._finish(worst, None, SourceError("unavailable", "too many covers queued"))

    def _finish(self, task: _Task, result: CachedFile | None, error: Exception | None) -> None:
        self._tasks.pop(task.cover_id, None)
        task.result, task.error = result, error
        task.done.set()

    # ---- workers ---------------------------------------------------------------------------
    def _work(self, source_id: str, lane: _Lane) -> None:
        while True:
            with self._lock:
                task = min(lane.queue, key=self._rank) if lane.queue else None
                rows: list[tuple[str, CachedFile]] = []
                if task is None or len(lane.fetched) >= defaults.COVER_TOUCH_BATCH:
                    rows, lane.fetched = lane.fetched, []
                if task is not None:
                    lane.queue.remove(task)
                elif not rows:  # idle: the next cover starts a new worker
                    lane.workers -= 1
                    return
            if rows:
                self._record(rows)
            if task is not None:
                self._run(source_id, lane, task)

    def _run(self, source_id: str, lane: _Lane, task: _Task) -> None:
        result: CachedFile | None = None
        error: Exception | None = None
        fetched = False
        try:
            result = self._cache.get(task.cover_id)  # on disk but not indexed yet, or filled meanwhile
            if result is None:
                img = self._fetch(source_id, task.url, task.ticket)
                check_image(img.data, max_bytes=defaults.COVER_MAX_BYTES)
                result = self._store(task.cover_id, shrink_cover(img.data))
                fetched = True
        except Exception as e:  # noqa: BLE001  (handed to whoever waits; a worker never dies of one cover)
            error = e
            if not isinstance(e, SourceError):
                log.warning("cover %s of %s failed", task.cover_id, source_id, exc_info=True)
        with self._lock:
            if error is not None:
                self._failed[task.cover_id] = (self._clock(), error, self._wait_after(task.cover_id, error))
                while len(self._failed) > defaults.COVER_QUEUE_MAX:
                    self._failed.pop(next(iter(self._failed)))
                while len(self._misses) > defaults.COVER_QUEUE_MAX:
                    self._misses.pop(next(iter(self._misses)))
            else:
                self._misses.pop(task.cover_id, None)
                if fetched and result is not None:
                    lane.fetched.append((task.cover_id, result))
            self._finish(task, result, error)

    def _store(self, cover_id: str, data: bytes) -> CachedFile:
        return self._cache.put_bytes(cover_id, data, sniff_media_type(data[:16]))

    def _shrink_cached(self, cover_id: str) -> None:
        try:
            hit = self._cache.get(cover_id, promote=False)
            if hit is None or hit.data is None:
                return
            small = shrink_cover(hit.data)
            if small is not hit.data:
                self._record([(cover_id, self._store(cover_id, small))])
        except Exception:  # noqa: BLE001  (the full-size picture stays)
            log.warning("could not shrink cover %s", cover_id, exc_info=True)

    def _record(self, rows: Sequence[tuple[str, CachedFile]]) -> None:
        try:
            conn = connect(self._db_path)
            try:
                with transaction(conn):
                    for cover_id, stored in rows:
                        catalog_write.touch_cover(conn, cover_id, fetched=stored)
            finally:
                conn.close()
        except Exception:  # noqa: BLE001  (bookkeeping only: the picture is already in the cache)
            log.warning("could not record %d fetched covers", len(rows), exc_info=True)
