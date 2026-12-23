"""PoolPdfRenderer: a bounded pool of sandboxed PDF worker processes (ARCHITECTURE 8.3a, P-11).

Each worker is a ``python -I -m oneshelf.reader.pdf_worker`` child (spawned, never forked, minimal environment,
cwd an empty temp dir). One thread per worker owns its process and serves a priority queue: lowest ``Priority``
value first, oldest first. With two or more workers, worker 0 is reserved: it only takes jobs with priority
``<= RESERVED_FOR``, so a VIEW page never waits behind prefetch. A job that exceeds the wall timeout kills its
worker (a fresh one is started) and fails with ``PdfError("timeout")``; a worker that dies fails the job in
flight with ``PdfError("crashed")`` and is replaced. ``info`` results are kept in a small in-memory LRU keyed by
(path, size, mtime).

The pool sits below the reader fetcher, which already bounds and de-duplicates the render jobs it submits
(PERF-CONC-002), so the queue here is not capped a second time.
"""

from __future__ import annotations

import contextlib
import heapq
import itertools
import json
import os
import select
import shutil
import struct
import subprocess
import sys
import tempfile
import threading
import time
from collections import OrderedDict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal, cast

from oneshelf.reader import pdf_worker
from oneshelf.reader.pdf_types import PdfError, PdfInfo
from oneshelf.settings import defaults
from oneshelf.sources.base import RESERVED_FOR, Priority

_CODES = {"encrypted", "invalid", "too_many_pages", "timeout", "crashed"}
_INFO_LRU = 128
_WORKER_ENV = {"PATH": "/usr/bin:/bin", "LANG": "C.UTF-8", "PYTHONDONTWRITEBYTECODE": "1"}


@dataclass(order=True)
class _Job:
    priority: int
    seq: int
    req: dict[str, Any] = field(compare=False)
    done: threading.Event = field(compare=False, default_factory=threading.Event)
    head: dict[str, Any] | None = field(compare=False, default=None)
    body: bytes = field(compare=False, default=b"")
    error: PdfError | None = field(compare=False, default=None)


class _Timeout(Exception):
    pass


def _read_exact(fd: int, n: int, deadline: float) -> bytes:
    buf = bytearray()
    while len(buf) < n:
        left = deadline - time.monotonic()
        if left <= 0:
            raise _Timeout
        ready, _, _ = select.select([fd], [], [], left)
        if not ready:
            raise _Timeout
        chunk = os.read(fd, min(1 << 20, n - len(buf)))
        if not chunk:
            raise EOFError("worker exited")
        buf += chunk
    return bytes(buf)


def _read_frame(fd: int, limit: int, deadline: float) -> bytes:
    (n,) = struct.unpack(">I", _read_exact(fd, 4, deadline))
    if n > limit:
        raise ValueError("frame too large")
    return _read_exact(fd, n, deadline)


class _Slot(threading.Thread):
    """Owns one worker process and serves jobs from the pool queue."""

    def __init__(self, pool: PoolPdfRenderer, index: int, reserved: bool) -> None:
        super().__init__(name=f"pdf-worker-slot-{index}", daemon=True)
        self.pool = pool
        self.reserved = reserved
        self.proc: subprocess.Popen[bytes] | None = None
        self.proc_lock = threading.Lock()

    # -- process management
    def _spawn(self) -> None:
        with self.proc_lock:
            if self.pool.closed:
                return
            self.proc = subprocess.Popen(  # noqa: S603
                [sys.executable, "-I", "-m", "oneshelf.reader.pdf_worker"],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                cwd=self.pool.workdir,
                env=self.pool.worker_env,
                bufsize=0,
            )

    def kill(self) -> None:
        with self.proc_lock:
            proc, self.proc = self.proc, None
        if proc is None:
            return
        proc.kill()
        proc.wait()
        for f in (proc.stdin, proc.stdout):
            if f:
                f.close()

    # -- one job
    def _call(self, job: _Job) -> None:
        proc = self.proc
        if proc is None or proc.poll() is not None:
            raise EOFError("worker not running")
        if proc.stdin is None or proc.stdout is None:
            raise EOFError("worker pipes closed")
        deadline = time.monotonic() + self.pool.page_timeout_s
        pdf_worker.write_request(proc.stdin, job.req)
        fd = proc.stdout.fileno()

        head = json.loads(_read_frame(fd, pdf_worker.MAX_HEADER_BYTES, deadline))
        job.body = _read_frame(fd, pdf_worker.MAX_BODY_BYTES, deadline)
        if not isinstance(head, dict):
            raise ValueError("bad header")
        job.head = head

    def _serve(self, job: _Job) -> None:
        restart = False
        try:
            self._call(job)
            if job.head and job.head.get("exit"):
                restart = True
            elif job.head and float(job.head.get("cpu_s") or 0.0) > self.pool.recycle_cpu_s:
                restart = (
                    True  # RLIMIT_CPU is for the process lifetime: replace it before it is killed mid-render
                )
        except _Timeout:
            job.error = PdfError("timeout", f"over {self.pool.page_timeout_s}s")
            restart = True
        except (EOFError, OSError, ValueError):
            job.error = PdfError("crashed", "worker process failed")
            restart = True
        job.done.set()
        if restart:
            self.kill()
            if not self.pool.closed:
                with contextlib.suppress(OSError):  # run() tries again before the next job
                    self._spawn()

    def run(self) -> None:
        pool = self.pool
        with contextlib.suppress(OSError):  # the first job reports it as a crash and retries the spawn
            self._spawn()
        while True:
            with pool.cond:
                while not pool.closed and not pool.eligible(self.reserved):
                    pool.cond.wait()
                if pool.closed:
                    return
                job = pool.pop(pool.heap)
            if self.proc is None:
                try:
                    self._spawn()
                except OSError:
                    job.error = PdfError("crashed", "cannot start a worker")
                    job.done.set()
                    continue
            self._serve(job)


class PoolPdfRenderer:
    def __init__(
        self,
        *,
        workers: int = defaults.PDF_RENDER_WORKERS,
        page_timeout_s: float = defaults.PDF_PAGE_TIMEOUT_S,
        recycle_cpu_s: float = defaults.PDF_WORKER_CPU_S / 2,
        worker_env: dict[str, str] | None = None,
    ) -> None:
        self.workers = max(1, workers)
        self.page_timeout_s = page_timeout_s
        self.recycle_cpu_s = recycle_cpu_s
        self.worker_env = {**_WORKER_ENV, **(worker_env or {})}
        self.workdir = tempfile.mkdtemp(prefix="oneshelf-pdf-")
        self.cond = threading.Condition()
        self.heap: list[_Job] = []
        self.pop = heapq.heappop  # the dispatch seam: tests replace it on one pool to observe dispatch order
        self.closed = False
        self._seq = itertools.count()
        self._info: OrderedDict[tuple[str, int, int], PdfInfo] = OrderedDict()
        self._info_lock = threading.Lock()
        reserve = self.workers >= 2  # a single worker cannot spare a reserved slot
        self._slots = [_Slot(self, i, reserved=reserve and i == 0) for i in range(self.workers)]
        for s in self._slots:
            s.start()

    # -- queue
    def eligible(self, reserved: bool) -> bool:
        """Called under ``cond``: is there a job this slot may take? The heap top is the best job overall."""
        return bool(self.heap) and (not reserved or self.heap[0].priority <= RESERVED_FOR)

    def _submit(self, req: dict[str, Any], priority: Priority) -> _Job:
        job = _Job(int(priority), next(self._seq), req)
        with self.cond:
            if self.closed:
                raise PdfError("crashed", "renderer closed")
            heapq.heappush(self.heap, job)
            self.cond.notify_all()
        job.done.wait()
        if job.error is not None:
            raise job.error
        if job.head is None:
            raise PdfError("crashed", "no response")
        if not job.head.get("ok"):
            code = job.head.get("code")
            raise PdfError(
                cast(Literal["invalid"], code if code in _CODES else "invalid"),
                str(job.head.get("detail", "")),
            )
        return job

    # -- PdfRenderer
    def info(self, path: Path, *, priority: Priority = Priority.VIEW) -> PdfInfo:
        try:
            st = path.stat()
        except OSError as e:
            raise PdfError("invalid", "file not readable") from e
        key = (str(path), st.st_size, st.st_mtime_ns)
        with self._info_lock:
            hit = self._info.get(key)
            if hit is not None:
                self._info.move_to_end(key)
                return hit
        h = self._submit({"op": "info", "path": str(path)}, priority).head
        if h is None:
            raise PdfError("crashed", "no response")
        result = PdfInfo(
            f"{h['sha256_12']}v{defaults.PDF_RENDERER_VERSION}", int(h["page_count"]), tuple(h["aspects"])
        )
        with self._info_lock:
            self._info[key] = result
            while len(self._info) > _INFO_LRU:
                self._info.popitem(last=False)
        return result

    def render(self, path: Path, index: int, *, width_px: int, priority: Priority) -> bytes:
        job = self._submit({"op": "render", "path": str(path), "index": index, "width": width_px}, priority)
        return job.body

    def worker_pids(self) -> list[int]:
        return [p.pid for s in self._slots if (p := s.proc) is not None]

    def close(self) -> None:
        with self.cond:
            if self.closed:
                return
            self.closed = True
            pending, self.heap = self.heap, []
            self.cond.notify_all()
        for job in pending:
            job.error = PdfError("crashed", "renderer closed")
            job.done.set()
        for s in self._slots:
            s.kill()  # a busy slot sees EOF, fails its job as crashed and exits
        for s in self._slots:
            s.join(10)
            s.kill()  # a slot that was mid-spawn
        shutil.rmtree(self.workdir, ignore_errors=True)
