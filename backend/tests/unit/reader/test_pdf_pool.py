"""PoolPdfRenderer: priorities, reservation, timeout, crash recovery, shutdown."""

from __future__ import annotations

import os
import signal
import subprocess
import threading
import time
from collections.abc import Iterator
from pathlib import Path

import pytest

from oneshelf.core.imagecheck import check_image
from oneshelf.reader.pdf import PoolPdfRenderer
from oneshelf.reader.pdf_types import PdfError, PdfRenderer
from oneshelf.settings import defaults
from oneshelf.sources.base import Priority

FIX = Path(__file__).parent.parent.parent / "fixtures" / "pdf"
TEXT, SCAN, EXPENSIVE = FIX / "text.pdf", FIX / "scan.pdf", FIX / "expensive.pdf"


@pytest.fixture
def pool() -> Iterator[PoolPdfRenderer]:
    p = PoolPdfRenderer(workers=2)
    yield p
    p.close()


def test_satisfies_protocol_and_renders(pool: PoolPdfRenderer) -> None:
    r: PdfRenderer = pool
    info = r.info(TEXT)
    assert info.page_count == 3 and info.aspects == pytest.approx((612 / 792,) * 3)
    data = r.render(TEXT, 0, width_px=defaults.PDF_RENDER_WIDTH, priority=Priority.VIEW)
    assert check_image(data, max_bytes=10**7).width == defaults.PDF_RENDER_WIDTH


def test_info_version_changes_with_content_and_is_cached(pool: PoolPdfRenderer) -> None:
    a, b = pool.info(TEXT), pool.info(SCAN)
    assert a.version != b.version and str(defaults.PDF_RENDERER_VERSION) in a.version
    pids_before = pool.worker_pids()
    assert pool.info(TEXT) is a  # LRU hit: no worker call (same object)
    assert pool.worker_pids() == pids_before


def test_info_cache_is_keyed_on_size_and_mtime(pool: PoolPdfRenderer, tmp_path: Path) -> None:
    f = tmp_path / "b.pdf"
    f.write_bytes(TEXT.read_bytes())
    first = pool.info(f)
    f.write_bytes((FIX / "mixed.pdf").read_bytes())
    second = pool.info(f)
    assert second.page_count == 4 and second.version != first.version


@pytest.mark.parametrize(
    ("name", "code"),
    [("encrypted.pdf", "encrypted"), ("truncated.pdf", "invalid"), ("zero_pages.pdf", "invalid")],
)
def test_worker_refusals_become_pdf_errors(pool: PoolPdfRenderer, name: str, code: str) -> None:
    with pytest.raises(PdfError) as e:
        pool.info(FIX / name)
    assert e.value.code == code
    with pytest.raises(PdfError) as e2:
        pool.render(FIX / name, 0, width_px=400, priority=Priority.VIEW)
    assert e2.value.code == code
    assert pool.info(TEXT).page_count == 3  # the pool is still healthy


def _bg(fn, *args, **kw):  # type: ignore[no-untyped-def]
    t = threading.Thread(target=lambda: fn(*args, **kw), daemon=True)
    t.start()
    return t


def record_dispatch(pool: PoolPdfRenderer) -> list[Priority]:
    """Priorities in the order *this pool* hands jobs to a worker (a pool-local seam, no global patching)."""
    log: list[Priority] = []
    real_pop = pool.pop

    def recording_pop(heap):  # type: ignore[no-untyped-def]
        job = real_pop(heap)
        log.append(Priority(job.priority))
        return job

    pool.pop = recording_pop
    return log


def _wait_until(cond, what: str, timeout: float = 20.0) -> None:  # type: ignore[no-untyped-def]
    deadline = time.monotonic() + timeout
    while not cond():
        assert time.monotonic() < deadline, f"timed out waiting for {what}"
        time.sleep(0.002)


def test_view_overtakes_ten_queued_ahead_jobs() -> None:
    # Root cause of an earlier flake: the test slept 0.3 s "until the blocker runs", slept 10 ms between submits
    # and read the order in which the *caller threads* returned. Under CPU load the sleeps stretched past the
    # blocker's 1.3 s render (so ahead jobs ran before the VIEW job was even queued) and a caller thread woken
    # late recorded itself after a later job. Now: wait on the pool's own state, and observe the order in which
    # the pool hands jobs to a worker (the only thing priority decides), not thread wake-up order.
    pool = PoolPdfRenderer(workers=1)
    try:
        pool.info(TEXT)  # warm
        dispatched = record_dispatch(pool)
        jobs = [_bg(lambda: pool.render(EXPENSIVE, 0, width_px=300, priority=Priority.AHEAD))]
        _wait_until(lambda: len(dispatched) == 1, "the blocker to be dispatched")
        for _ in range(10):
            jobs.append(_bg(lambda: pool.render(TEXT, 0, width_px=300, priority=Priority.AHEAD)))
        _wait_until(lambda: len(pool.heap) == 10, "ten AHEAD jobs to be queued")
        jobs.append(_bg(lambda: pool.render(TEXT, 0, width_px=300, priority=Priority.VIEW)))
        for t in jobs:
            t.join(60)
            assert not t.is_alive()
        assert dispatched == [Priority.AHEAD, Priority.VIEW] + [Priority.AHEAD] * 10
    finally:
        pool.close()


def test_reserved_worker_serves_view_while_the_others_are_busy() -> None:
    # Same flake class as above: fixed sleeps stood in for "the blocker is running" / "the AHEAD job is queued"
    # and a wall-clock bound for "VIEW was not delayed". State and ordering are observed instead.
    pool = PoolPdfRenderer(workers=2)
    try:
        pool.info(TEXT)
        dispatched = record_dispatch(pool)
        blocker = _bg(lambda: pool.render(EXPENSIVE, 0, width_px=300, priority=Priority.AHEAD))
        _wait_until(lambda: len(dispatched) == 1, "the blocker to be dispatched")
        ahead = _bg(lambda: pool.render(TEXT, 0, width_px=300, priority=Priority.AHEAD))
        _wait_until(lambda: len(pool.heap) == 1, "the AHEAD job to be queued")
        pool.render(TEXT, 1, width_px=300, priority=Priority.VIEW)  # served by the reserved worker
        # dispatch order proves the reserved worker took VIEW ahead of the queued AHEAD job (no liveness timing)
        assert dispatched == [Priority.AHEAD, Priority.VIEW]
        blocker.join(30)
        ahead.join(30)
        assert dispatched == [Priority.AHEAD, Priority.VIEW, Priority.AHEAD]
    finally:
        pool.close()


def test_timeout_kills_and_respawns_then_next_job_succeeds() -> None:
    pool = PoolPdfRenderer(workers=1, page_timeout_s=0.5)
    try:
        pool.info(TEXT)
        pid = pool.worker_pids()[0]
        t0 = time.perf_counter()
        with pytest.raises(PdfError) as e:
            pool.render(EXPENSIVE, 0, width_px=1600, priority=Priority.VIEW)
        assert e.value.code == "timeout" and time.perf_counter() - t0 < 3
        with pytest.raises(OSError):  # the old process is gone
            os.kill(pid, 0)
            time.sleep(0.2)
            os.kill(pid, 0)
        assert pool.render(TEXT, 0, width_px=300, priority=Priority.VIEW)
        assert pool.worker_pids()[0] != pid
    finally:
        pool.close()


def test_killed_worker_gives_crashed_once_then_recovers() -> None:
    pool = PoolPdfRenderer(workers=1)
    try:
        pool.info(TEXT)
        os.kill(pool.worker_pids()[0], signal.SIGKILL)
        time.sleep(0.2)
        with pytest.raises(PdfError) as e:
            pool.render(TEXT, 0, width_px=300, priority=Priority.VIEW)
        assert e.value.code == "crashed"
        assert pool.render(TEXT, 0, width_px=300, priority=Priority.VIEW)
    finally:
        pool.close()


def test_worker_killed_mid_job_is_crashed() -> None:
    pool = PoolPdfRenderer(workers=1)
    try:
        pool.info(TEXT)
        pid = pool.worker_pids()[0]
        _bg(lambda: (time.sleep(0.4), os.kill(pid, signal.SIGKILL)))
        with pytest.raises(PdfError) as e:
            pool.render(EXPENSIVE, 0, width_px=1600, priority=Priority.VIEW)
        assert e.value.code == "crashed"
    finally:
        pool.close()


def test_close_leaves_no_children_and_fails_later_calls() -> None:
    pool = PoolPdfRenderer(workers=2)
    pool.info(TEXT)
    pids = pool.worker_pids()
    assert len(pids) == 2
    pool.close()
    for pid in pids:
        with pytest.raises(ProcessLookupError):
            os.kill(pid, 0)  # reaped, not a zombie
    with pytest.raises(PdfError):
        pool.info(SCAN)
    pool.close()  # idempotent


def test_close_fails_queued_jobs_instead_of_hanging() -> None:
    pool = PoolPdfRenderer(workers=1)
    pool.info(TEXT)
    errors: list[PdfError] = []

    def job() -> None:
        try:
            pool.render(EXPENSIVE, 0, width_px=1600, priority=Priority.AHEAD)
        except PdfError as e:
            errors.append(e)

    ts = [_bg(job) for _ in range(3)]
    time.sleep(0.4)
    pool.close()
    for t in ts:
        t.join(10)
        assert not t.is_alive()
    assert len(errors) == 3


def test_a_worker_is_recycled_before_its_cpu_limit_and_every_page_succeeds() -> None:
    """Review S1: RLIMIT_CPU covers the whole process lifetime, so a busy worker is replaced after a job once its
    CPU time passes half the limit (here a tiny threshold stands in for PDF_WORKER_CPU_S / 2)."""
    p = PoolPdfRenderer(workers=1, recycle_cpu_s=0.01)
    try:
        p.info(TEXT)
        seen = set()
        for i in range(6):
            data = p.render(TEXT, i % 3, width_px=defaults.PDF_RENDER_WIDTH, priority=Priority.VIEW)
            assert check_image(data, max_bytes=10**7).width == defaults.PDF_RENDER_WIDTH
            end = time.monotonic() + 5
            while (
                not p.worker_pids() and time.monotonic() < end
            ):  # the replacement is spawned just after the reply
                time.sleep(0.01)
            seen.update(p.worker_pids())
        assert len(seen) >= 2  # at least one replacement happened
    finally:
        p.close()


def test_the_default_recycle_threshold_is_half_the_cpu_limit() -> None:
    p = PoolPdfRenderer(workers=1)
    try:
        assert p.recycle_cpu_s == defaults.PDF_WORKER_CPU_S / 2
    finally:
        p.close()


def test_background_info_never_takes_the_reserved_worker() -> None:
    pool = PoolPdfRenderer(workers=2)
    try:
        pool.info(TEXT)
        dispatched = record_dispatch(pool)
        blocker = _bg(lambda: pool.render(EXPENSIVE, 0, width_px=300, priority=Priority.AHEAD))
        _wait_until(lambda: len(dispatched) == 1, "the blocker to be dispatched")
        bg_info = _bg(lambda: pool.info(SCAN, priority=Priority.BACKGROUND))
        _wait_until(lambda: len(pool.heap) == 1, "the BACKGROUND info job to be queued")
        pool.render(TEXT, 1, width_px=300, priority=Priority.VIEW)  # the reserved worker is still free for it
        assert dispatched == [Priority.AHEAD, Priority.VIEW]
        blocker.join(30)
        bg_info.join(30)
        assert dispatched == [Priority.AHEAD, Priority.VIEW, Priority.BACKGROUND]
    finally:
        pool.close()


def test_a_failed_respawn_does_not_lose_the_worker(monkeypatch: pytest.MonkeyPatch) -> None:
    """Out of processes or memory for a moment: the slot tries again on the next job instead of dying."""
    pool = PoolPdfRenderer(workers=1)
    try:
        pool.info(TEXT)
        real = subprocess.Popen
        fails = iter([True])

        def popen(*a, **kw):  # type: ignore[no-untyped-def]
            if next(fails, False):
                raise OSError("cannot fork")
            return real(*a, **kw)

        monkeypatch.setattr("oneshelf.reader.pdf.subprocess.Popen", popen)
        os.kill(pool.worker_pids()[0], signal.SIGKILL)
        time.sleep(0.2)
        with pytest.raises(PdfError):
            pool.render(TEXT, 0, width_px=300, priority=Priority.VIEW)
        done: list[bytes] = []
        t = _bg(lambda: done.append(pool.render(TEXT, 0, width_px=300, priority=Priority.VIEW)))
        t.join(10)
        assert done
    finally:
        pool.close()
