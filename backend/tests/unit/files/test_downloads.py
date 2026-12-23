"""The download engine (plan P3-2): FakeAdapter, FakeContentStore, fake clock, synchronous ``engine.step()``."""

from __future__ import annotations

import dataclasses
import json
import sqlite3
import threading
import time
from collections.abc import Iterator
from datetime import timedelta
from pathlib import Path

import pytest

from oneshelf.core import clock
from oneshelf.core.diskcache import DiskCache
from oneshelf.db.connection import connect
from oneshelf.files import cbz, jobs_repo
from oneshelf.files.downloads import _quality
from oneshelf.files.types import StorageFull, StorageUnavailable
from oneshelf.reader.books import validate_book
from oneshelf.reader.fetcher import UnitRef, book_key, desc_key, page_key
from oneshelf.settings import defaults
from oneshelf.sources.base import FileRef, PageDescriptor, Priority, SourceError, Ticket
from oneshelf.sources.fake import FakeAdapter, _page_png
from tests import factories
from tests.unit.files._dl_rig import Rig, make_rig


@pytest.fixture
def rig(tmp_path: Path, db: sqlite3.Connection) -> Iterator[Rig]:
    yield from make_rig(tmp_path, db)


def _wait_done(r: Rig, job_id: str, seconds: float = 20.0) -> None:
    import time

    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline and r.job(job_id).state != "done":
        time.sleep(0.02)
    assert r.job(job_id).state == "done"


def _manga(rig: Rig, key: str = "fake-long") -> list[str]:
    _, _, units = factories.seed_fake(rig.db, key)
    return [u.id for u in units]


def _local(rig: Rig, unit_id: str):  # type: ignore[no-untyped-def]
    entry = rig.index.get(unit_id)
    assert entry is not None, "unit was not committed"
    return entry


def test_pages_job_builds_cbz_in_reading_order(rig: Rig) -> None:
    ids = _manga(rig)
    job = rig.job_for(ids[0])
    assert rig.engine.step() is True
    assert rig.job(job.id).state == "done"
    entry = _local(rig, ids[0])
    assert entry.format == "cbz" and entry.origin == "download" and entry.page_count == 6
    assert entry.rel_path.startswith("library/fake/") and entry.rel_path.endswith(".cbz")
    info = cbz.inspect_cbz(rig.store.path_of(entry))
    assert list(info.page_names) == [f"000{i}.png" for i in range(1, 7)]
    assert info.comic_info is not None and info.comic_info.series == "Fake Long Series"
    assert info.comic_info.number == "1" and info.comic_info.language_iso == "en"
    import zipfile

    with zipfile.ZipFile(rig.store.path_of(entry)) as z:
        assert z.read("0003.png") == _page_png("fl-1", 2)  # page order == source order
    assert not (rig.store.root / defaults.CONTENT_STAGING_DIR / job.id).exists()  # staging discarded
    assert rig.step_idle()


def test_cached_pages_are_reused_without_fetch_or_promotion(rig: Rig) -> None:
    ids = _manga(rig)
    ref = UnitRef(ids[0], "fake", "fl-1", "orig")
    desc = PageDescriptor("fl-1", "v1", "orig", tuple(f"p{i + 1}.png" for i in range(6)), clock.now_iso())
    rig.caches.descriptors.put_json(f"desc:{ids[0]}:orig", desc.to_json())
    for i in range(6):
        rig.caches.pages.put_bytes(page_key(ref, desc, i), _page_png("fl-1", i), "image/png")
    rig.caches.mem.clear() if hasattr(rig.caches.mem, "clear") else None
    seen: list[bool] = []
    original = DiskCache.get

    def spy(self: DiskCache, key: str, *, promote: bool = True):  # type: ignore[no-untyped-def]
        if key.startswith("page:"):
            seen.append(promote)
        return original(self, key, promote=promote)

    DiskCache.get = spy  # type: ignore[method-assign]
    try:
        rig.job_for(ids[0])
        rig.engine.step()
    finally:
        DiskCache.get = original  # type: ignore[method-assign]
    assert rig.fetch_pages_calls() == 0
    assert seen and not any(seen)  # every page read used promote=False
    assert _local(rig, ids[0]).page_count == 6


class TwelvePages(FakeAdapter):
    """12-page chapters; ``stop_after`` makes the fetch of that page index call ``on_stop`` (a mid-job stop)."""

    def __init__(self) -> None:
        super().__init__()
        self.stop_at: int | None = None
        self.on_stop = lambda: None

    def page_descriptor(self, unit_key: str, *, ticket: Ticket) -> PageDescriptor:
        d = super().page_descriptor(unit_key, ticket=ticket)
        return PageDescriptor(
            d.unit_key, d.version, d.quality, tuple(f"p{i + 1}.png" for i in range(12)), d.fetched_at
        )

    def fetch_page(self, unit_key, desc, index, *, ticket):  # type: ignore[no-untyped-def]
        img = super().fetch_page(unit_key, desc, index, ticket=ticket)
        if self.stop_at is not None and index == self.stop_at:
            self.on_stop()
        return img


def test_kill_mid_download_resumes_without_half_files(tmp_path: Path, db: sqlite3.Connection) -> None:
    adapter = TwelvePages()
    r = Rig(tmp_path, db, adapter)
    try:
        ids = _manga(r)
        job = r.job_for(ids[0])
        adapter.stop_at = 4  # the 5th page is fetched, then the process "dies"
        adapter.on_stop = r.engine.stop
        r.engine.step()
        assert r.index.get(ids[0]) is None and r.store.commits == []  # nothing listed before the commit
        staged = sorted(p.name for p in (r.store.root / defaults.CONTENT_STAGING_DIR / job.id).iterdir())
        assert staged.count("desc.json") == 1 and len([n for n in staged if n.endswith(".png")]) == 5
        assert not any(n.endswith(".part") for n in staged)  # no half page
        # the process is killed: the row is still 'running'
        jobs_repo.transition(db, job.id, "running")
        adapter.stop_at = None
        adapter.calls.clear()
        engine2 = r.new_engine()
        engine2.start()  # requeues the job that was 'running' when the process died, then resumes it
        try:
            _wait_done(r, job.id)
        finally:
            engine2.stop()
        assert r.fetch_pages_calls() == 7  # only the pages it did not have
        assert r.store.commits == [ids[0]]
        assert _local(r, ids[0]).page_count == 12
    finally:
        r.engine.stop()
        r.fetcher.close()


def test_a_changed_descriptor_version_wipes_staging(tmp_path: Path, db: sqlite3.Connection) -> None:
    adapter = TwelvePages()
    r = Rig(tmp_path, db, adapter)
    try:
        ids = _manga(r)
        job = r.job_for(ids[0])
        adapter.stop_at = 2
        adapter.on_stop = r.engine.stop
        r.engine.step()
        stage = r.store.root / defaults.CONTENT_STAGING_DIR / job.id
        (stage / "0001.png").write_bytes(b"old-version-page")
        desc = json.loads((stage / "desc.json").read_text())
        desc["version"] = "ancient"
        (stage / "desc.json").write_text(json.dumps(desc))
        adapter.stop_at = None
        adapter.calls.clear()
        engine2 = r.new_engine()
        engine2.start()
        try:
            _wait_done(r, job.id)
        finally:
            engine2.stop()
        assert r.fetch_pages_calls() == 12  # everything refetched
        assert r.job(job.id).state == "done"
    finally:
        r.engine.stop()
        r.fetcher.close()


def test_unit_turning_unreadable_fails_job_without_fetch(rig: Rig) -> None:
    ids = _manga(rig, "fake-manga")
    # (a) the unit became external after it was queued
    j1 = rig.job_for(ids[0])
    rig.db.execute(
        "UPDATE units SET availability='external', external_url='https://x.test/' WHERE id=?", (ids[0],)
    )
    # (b) the source is hidden for the requester
    j2 = rig.job_for(ids[1])
    rig.db.execute(
        "INSERT INTO profile_settings(profile_id, key, value_json, updated_at) VALUES (?,?,?,?)",
        (rig.profile.id, "hidden_sources", json.dumps({"source_ids": ["fake"]}), clock.now_iso()),
    )
    rig.run_all()
    for j in (j1, j2):
        row = rig.job(j.id)
        assert row.state == "failed" and row.error_code == "UNIT_NOT_READABLE"
    assert rig.adapter.calls == []  # type: ignore[attr-defined]  # no fetch of any kind
    assert rig.store.commits == []


def test_a_disabled_source_makes_the_job_wait(rig: Rig) -> None:
    ids = _manga(rig, "fake-manga")
    job = rig.job_for(ids[0])
    rig.registry.apply(rig.db, "fake", enabled=False, settings=None)
    rig.run_all()
    row = rig.job(job.id)
    assert (row.state, row.wait_reason) == ("waiting", "source_disabled")
    assert rig.adapter.calls == []  # type: ignore[attr-defined]
    rig.registry.apply(rig.db, "fake", enabled=True, settings=None)
    rig.run_all()
    assert rig.job(job.id).state == "done"


def test_a_source_policy_change_fails_the_job(rig: Rig) -> None:
    ids = _manga(rig, "fake-manga")
    job = rig.job_for(ids[0])
    rig.settings(source_downloads={"fake": False})
    rig.run_all()
    row = rig.job(job.id)
    assert row.state == "failed" and row.error_code == "NOT_DOWNLOADABLE"


def test_backoff_respects_retry_after_and_caps_attempts(rig: Rig, monkeypatch: pytest.MonkeyPatch) -> None:
    ids = _manga(rig, "fake-manga")
    job = rig.job_for(ids[0])
    rig.adapter.fail_next("page_descriptor", SourceError("rate_limited", "slow", retry_after=1000))  # type: ignore[attr-defined]
    before = clock.now()
    rig.engine.step()
    row = rig.job(job.id)
    assert (row.state, row.wait_reason, row.attempts) == ("waiting", "backoff", 1)
    due = clock.from_iso(row.next_attempt_at or "")
    assert due - before >= timedelta(seconds=1000) - timedelta(seconds=1)  # Retry-After wins over base 60 s
    assert rig.engine.step() is False  # not due yet
    # rng=1.0 -> full jitter is the cap: attempt n waits min(MAX, BASE * 2**n)
    for n in range(2, defaults.DOWNLOAD_MAX_ATTEMPTS + 1):
        rig.advance(defaults.DOWNLOAD_RETRY_MAX_S * n * 10, monkeypatch)
        rig.adapter.fail_next("page_descriptor", SourceError("unavailable", "down"))  # type: ignore[attr-defined]
        assert rig.engine.step() is True
        row = rig.job(job.id)
        gap = clock.from_iso(row.next_attempt_at or "") - clock.now() if row.next_attempt_at else None
        if n < defaults.DOWNLOAD_MAX_ATTEMPTS:
            assert row.state == "waiting" and row.attempts == n
            assert gap is not None and gap <= timedelta(seconds=defaults.DOWNLOAD_RETRY_MAX_S + 1)
    assert (
        row.state == "failed"
        and row.error_code == "UNAVAILABLE"
        and row.attempts == defaults.DOWNLOAD_MAX_ATTEMPTS
    )


@pytest.mark.parametrize(
    "code", ["not_found", "robots_disallowed", "forbidden_host", "capability", "too_large", "parse_error"]
)
def test_permanent_errors_fail_at_once(rig: Rig, code: str) -> None:
    ids = _manga(rig, "fake-manga")
    job = rig.job_for(ids[0])
    rig.adapter.fail_next("page_descriptor", SourceError(code, "no"))  # type: ignore[attr-defined,arg-type]
    rig.engine.step()
    row = rig.job(job.id)
    assert row.state == "failed" and row.error_code == code.upper() and row.attempts == 0
    assert rig.step_idle()


def test_book_job_copies_from_books_cache(rig: Rig) -> None:
    ids = _manga(rig, "fake-book")
    ref = UnitRef(ids[0], "fake", "fb-1", "orig")
    src = rig.adapter._book_bytes(FileRef("https://fake.test/files/fb-1.epub", "epub"))  # type: ignore[attr-defined]
    cached = rig.caches.books.path_for_new(book_key(ref))
    cached.write_bytes(src)
    rig.caches.books.put_file(book_key(ref), cached, "application/epub+zip")
    rig.job_for(ids[0])
    rig.engine.step()
    entry = _local(rig, ids[0])
    assert entry.format == "epub" and rig.store.path_of(entry).read_bytes() == src
    assert not [c for c in rig.adapter.calls if c[0] == "fetch_book"]  # type: ignore[attr-defined]
    validate_book(rig.store.path_of(entry), "epub")


def test_book_job_fetches_a_pdf_and_records_pages(rig: Rig) -> None:
    ids = _manga(rig, "fake-pdf")
    rig.job_for(ids[0])
    rig.engine.step()
    entry = _local(rig, ids[0])
    assert entry.format == "pdf" and entry.page_count == 12
    assert rig.store.path_of(entry).read_bytes()[:5] == b"%PDF-"


def test_book_job_waits_for_a_reader_download_and_copies_it(rig: Rig) -> None:
    ids = _manga(rig, "fake-book")
    adapter: FakeAdapter = rig.adapter  # type: ignore[assignment]
    adapter.hold_download()
    ref = UnitRef(ids[0], "fake", "fb-1", "orig")
    rig.fetcher.start_book(ref, defaults_priority())  # the reader is downloading it
    assert adapter.download_held.wait(5)
    rig.job_for(ids[0])
    t = threading.Thread(target=rig.engine.step)
    t.start()
    t.join(0.3)
    assert t.is_alive()  # waiting for the reader's download
    adapter.release_download()
    t.join(10)
    assert not t.is_alive()
    assert len([c for c in adapter.calls if c[0] == "fetch_book"]) == 1  # one upstream download for both
    assert _local(rig, ids[0]).format == "epub"


def defaults_priority():  # type: ignore[no-untyped-def]
    from oneshelf.sources.base import Priority

    return Priority.VIEW


class PreemptOnce(FakeAdapter):
    def __init__(self) -> None:
        super().__init__()
        self.tickets: list[Ticket] = []
        self.preempt = True

    def fetch_book(self, ref, dest, *, max_bytes, ticket):  # type: ignore[no-untyped-def]
        self.tickets.append(ticket)
        if self.preempt:
            self.preempt = False
            dest.write_bytes(b"PK partial")
            raise SourceError("preempted", "a reader needs the slot")
        return super().fetch_book(ref, dest, max_bytes=max_bytes, ticket=ticket)


def test_book_job_preempted_by_view_resumes(
    tmp_path: Path, db: sqlite3.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    adapter = PreemptOnce()
    r = Rig(tmp_path, db, adapter)
    try:
        ids = _manga(r, "fake-book")
        job = r.job_for(ids[0])
        before = clock.now()
        r.engine.step()
        row = r.job(job.id)
        assert (row.state, row.wait_reason, row.attempts) == (
            "waiting",
            "preempted",
            0,
        )  # no attempt consumed
        gap = clock.from_iso(row.next_attempt_at or "") - before
        assert (
            timedelta(seconds=defaults.DOWNLOAD_PREEMPT_BACKOFF_S - 1)
            <= gap
            <= timedelta(seconds=defaults.DOWNLOAD_PREEMPT_BACKOFF_S + 5)
        )
        assert adapter.tickets[0].preemptible and adapter.tickets[0].priority.name == "BACKGROUND"
        assert (r.store.root / defaults.CONTENT_STAGING_DIR / job.id).exists()  # partial kept for Range
        assert r.engine.step() is False  # the reader goes first: not due yet
        r.advance(defaults.DOWNLOAD_PREEMPT_BACKOFF_S + 1, monkeypatch)
        r.engine.step()
        assert r.job(job.id).state == "done" and r.index.get(ids[0]) is not None
    finally:
        r.engine.stop()
        r.fetcher.close()


def test_disk_full_waits_and_resumes(rig: Rig) -> None:
    ids = _manga(rig, "fake-manga")
    rig.store.min_free_bytes = 10**9
    rig.store.free_bytes = 1000
    job = rig.job_for(ids[0])
    rig.engine.step()
    row = rig.job(job.id)
    assert (row.state, row.wait_reason, row.attempts) == ("waiting", "space", 0)
    assert rig.engine.step() is False  # still full: nothing to do, nothing consumed
    rig.store.free_bytes = 10**12
    assert rig.engine.step() is True
    assert rig.job(job.id).state == "done"


def test_unmounted_disk_waits_for_storage(rig: Rig) -> None:
    ids = _manga(rig, "fake-manga")
    rig.store.set_state("unavailable")
    job = rig.job_for(ids[0])
    rig.engine.step()
    row = rig.job(job.id)
    assert (row.state, row.wait_reason, row.attempts) == ("waiting", "storage", 0)
    assert rig.adapter.calls == []  # type: ignore[attr-defined]
    rig.store.set_state("ok")
    rig.engine.step()
    assert rig.job(job.id).state == "done"


def test_storage_vanishing_at_commit_waits_for_storage(rig: Rig) -> None:
    ids = _manga(rig, "fake-manga")
    rig.store.fail_commit_with = StorageUnavailable("gone")
    job = rig.job_for(ids[0])
    rig.engine.step()
    row = rig.job(job.id)
    assert (row.state, row.wait_reason) == ("waiting", "storage")
    rig.store.fail_commit_with = None
    rig.engine.step()
    assert rig.job(job.id).state == "done"


class CountingFetch(FakeAdapter):
    def __init__(self) -> None:
        super().__init__()
        self.running = 0
        self.max_running = 0
        self._lk = threading.Lock()
        self.gate = threading.Event()

    def fetch_page(self, unit_key, desc, index, *, ticket):  # type: ignore[no-untyped-def]
        with self._lk:
            self.running += 1
            self.max_running = max(self.max_running, self.running)
        try:
            self.gate.wait(0.05)
            return super().fetch_page(unit_key, desc, index, ticket=ticket)
        finally:
            with self._lk:
                self.running -= 1


def test_one_running_job_per_source(tmp_path: Path, db: sqlite3.Connection) -> None:
    adapter = CountingFetch()
    r = Rig(tmp_path, db, adapter)
    try:
        ids = _manga(r)
        jobs = [r.job_for(i) for i in ids[:4]]
        r.engine.start()
        deadline = clock.now() + timedelta(seconds=20)
        while clock.now() < deadline and any(r.job(j.id).state != "done" for j in jobs):
            threading.Event().wait(0.05)
        assert all(r.job(j.id).state == "done" for j in jobs)
        assert adapter.max_running == 1  # DOWNLOAD_WORKERS = 2, but one running job per source
        assert [r.job(j.id).created_at for j in jobs] == sorted(r.job(j.id).created_at for j in jobs)
    finally:
        r.engine.stop()
        r.fetcher.close()


def test_cancel_discards_staging(tmp_path: Path, db: sqlite3.Connection) -> None:
    adapter = TwelvePages()
    r = Rig(tmp_path, db, adapter)
    try:
        ids = _manga(r)
        job = r.job_for(ids[0])
        adapter.stop_at = 3
        adapter.on_stop = lambda: r.engine.cancel(db, job.id)
        r.engine.step()
        assert r.job(job.id).state == "cancelled"
        assert not (r.store.root / defaults.CONTENT_STAGING_DIR / job.id).exists()
        assert r.index.get(ids[0]) is None and r.store.commits == []
        assert r.fetch_pages_calls() == 4  # it stopped at the next page boundary
    finally:
        r.engine.stop()
        r.fetcher.close()


def test_cancelling_a_queued_job_just_cancels_it(rig: Rig) -> None:
    ids = _manga(rig, "fake-manga")
    job = rig.job_for(ids[0])
    out = rig.engine.cancel(rig.db, job.id)
    assert out.state == "cancelled" and rig.step_idle()


def test_job_writes_db_only_on_state_changes(rig: Rig, monkeypatch: pytest.MonkeyPatch) -> None:
    ids = _manga(rig)
    job = rig.job_for(ids[0])
    writes: list[str] = []
    from oneshelf.files import downloads as downloads_mod

    real_connect = downloads_mod.connect

    def traced(path: Path):  # type: ignore[no-untyped-def]
        c = real_connect(path)
        c.set_trace_callback(
            lambda sql: (
                writes.append(sql)
                if sql.lstrip().upper().startswith(("UPDATE", "INSERT", "DELETE"))
                else None
            )
        )
        return c

    monkeypatch.setattr(downloads_mod, "connect", traced)
    rig.engine.step()
    assert rig.job(job.id).state == "done"
    # queued -> running -> done: one UPDATE each; 6 pages add none (the content store is the fake: no journal)
    assert len(writes) == 2 and all(w.lstrip().upper().startswith("UPDATE FILE_JOBS") for w in writes), writes


def test_pause_stops_new_jobs_until_resume(rig: Rig) -> None:
    ids = _manga(rig, "fake-manga")
    job = rig.job_for(ids[0])
    rig.engine.pause()
    assert rig.engine.step() is False and rig.job(job.id).state == "queued"
    rig.engine.resume()
    assert rig.engine.step() is True and rig.job(job.id).state == "done"


def test_the_household_pause_setting_stops_new_jobs(rig: Rig) -> None:
    ids = _manga(rig, "fake-manga")
    job = rig.job_for(ids[0])
    rig.settings(downloads_paused=True)
    assert rig.engine.step() is False and rig.job(job.id).state == "queued"
    rig.settings(downloads_paused=False)
    assert rig.engine.step() is True


def test_progress_is_in_memory_and_merged(rig: Rig) -> None:
    ids = _manga(rig)
    job = rig.job_for(ids[0])
    seen: dict[str, object] = {}
    adapter: FakeAdapter = rig.adapter  # type: ignore[assignment]
    orig = adapter.fetch_page

    def spy(unit_key, desc, index, *, ticket):  # type: ignore[no-untyped-def]
        if index == 3:
            seen.update(rig.engine.progress())
        return orig(unit_key, desc, index, ticket=ticket)

    adapter.fetch_page = spy  # type: ignore[method-assign]
    rig.engine.step()
    p = seen[job.id]
    assert (p.pages_done, p.pages_total) == (3, 6)  # type: ignore[attr-defined]
    assert job.id not in rig.engine.progress()  # forgotten once finished


def test_running_jobs_requeue_on_start_and_old_jobs_are_pruned(rig: Rig) -> None:
    ids = _manga(rig, "fake-manga")
    a = rig.job_for(ids[0])
    b = rig.job_for(ids[1])
    jobs_repo.transition(rig.db, a.id, "running")
    jobs_repo.transition(rig.db, b.id, "done")
    rig.db.execute("UPDATE file_jobs SET updated_at='2000-01-01T00:00:00.000Z' WHERE id=?", (b.id,))
    rig.engine.start()
    rig.engine.stop()
    assert rig.job(a.id).state in ("queued", "done")
    assert jobs_repo.get(rig.db, b.id) is None


def test_an_already_local_unit_finishes_without_a_fetch(rig: Rig) -> None:
    ids = _manga(rig, "fake-manga")
    job = rig.job_for(ids[0])
    from oneshelf.files.types import LocalFile

    rig.index.put(LocalFile(ids[0], "library/x.cbz", "cbz", 1, "0" * 64, (), None, "import", "t"))
    rig.engine.step()
    assert rig.job(job.id).state == "done" and rig.adapter.calls == []  # type: ignore[attr-defined]


# ---- fix round B: M5, S3, S4, S7 ----------------------------------------------------------------------
def test_book_job_resolves_the_link_at_background(rig: Rig) -> None:
    from oneshelf.sources.base import Priority

    ids = _manga(rig, "fake-book")
    rig.job_for(ids[0])
    rig.engine.step()
    prios = [c[3] for c in rig.adapter.calls if c[0] == "book_file"]  # type: ignore[attr-defined]
    assert prios == [Priority.BACKGROUND]


def test_pdf_page_count_runs_at_background(rig: Rig) -> None:
    from oneshelf.sources.base import Priority

    ids = _manga(rig, "fake-pdf")
    rig.job_for(ids[0])
    rig.engine.step()
    calls = [c for c in rig.fetcher.pdf_renderer.calls if c[0] == "info"]  # type: ignore[union-attr]
    assert calls and all(c[4] == Priority.BACKGROUND for c in calls)


class ChunkedBook(FakeAdapter):
    """fetch_book writes chunks and honours the ticket's abort check as SourceHttp does between chunks."""

    def __init__(self) -> None:
        super().__init__()
        self.chunks_written = 0
        self.on_chunk = lambda n: None

    def fetch_book(self, ref, dest, *, max_bytes, ticket):  # type: ignore[no-untyped-def]
        with dest.open("wb") as f:
            for _ in range(50):
                f.write(b"x" * 100)
                self.chunks_written += 1
                self.on_chunk(self.chunks_written)
                if ticket.aborted:
                    raise SourceError("preempted", "stopped by the owner of the request")
        return 5000


def test_cancel_stops_a_running_book_download_at_the_next_chunk(
    tmp_path: Path, db: sqlite3.Connection
) -> None:
    adapter = ChunkedBook()
    r = Rig(tmp_path, db, adapter)
    try:
        ids = _manga(r, "fake-book")
        job = r.job_for(ids[0])
        adapter.on_chunk = lambda n: r.engine.cancel(db, job.id) if n == 3 else None
        r.engine.step()
        assert r.job(job.id).state == "cancelled"
        assert adapter.chunks_written == 3
        assert not (r.store.root / defaults.CONTENT_STAGING_DIR / job.id).exists()
    finally:
        r.engine.stop()
        r.fetcher.close()


def test_stop_interrupts_a_running_book_download_and_keeps_the_partial(
    tmp_path: Path, db: sqlite3.Connection
) -> None:
    adapter = ChunkedBook()
    r = Rig(tmp_path, db, adapter)
    try:
        ids = _manga(r, "fake-book")
        job = r.job_for(ids[0])
        adapter.on_chunk = lambda n: r.engine.pause() if n == 2 else None
        r.engine.step()
        row = r.job(job.id)
        assert (row.state, row.wait_reason) == ("waiting", "paused")
        assert adapter.chunks_written == 2
    finally:
        r.engine.stop()
        r.fetcher.close()


def test_jobs_of_a_deleted_profile_never_run_unfiltered(rig: Rig) -> None:
    ids = _manga(rig, "fake-manga")
    job = rig.job_for(ids[0])
    rig.db.execute(
        "UPDATE file_jobs SET requested_by=NULL WHERE id=?", (job.id,)
    )  # what ON DELETE SET NULL does
    rig.engine.step()
    row = rig.job(job.id)
    assert row.state == "failed" and row.error_code == "UNIT_NOT_READABLE"
    assert rig.adapter.calls == [] and rig.store.commits == []  # type: ignore[attr-defined]


class _Reuploaded(FakeAdapter):
    """The version named by a cached descriptor is gone: its pages answer not_found."""

    def fetch_page(self, unit_key: str, desc: PageDescriptor, index: int, *, ticket: Ticket):  # type: ignore[no-untyped-def]
        if desc.version == "stale":
            raise SourceError("not_found", "chapter was re-uploaded")
        return super().fetch_page(unit_key, desc, index, ticket=ticket)


def test_a_stale_cached_descriptor_is_refetched_once(tmp_path: Path, db: sqlite3.Connection) -> None:
    r = Rig(tmp_path, db, _Reuploaded())
    try:
        _, _, units = factories.seed_fake(db, "fake-long")
        unit = units[0]
        ref = UnitRef(unit.id, "fake", unit.source_key, _quality(r.registry, "fake"))
        fresh = r.adapter.page_descriptor(unit.source_key, ticket=Ticket(Priority.BACKGROUND))
        r.caches.descriptors.put_json(desc_key(ref), dataclasses.replace(fresh, version="stale").to_json())
        job = r.job_for(unit.id)
        r.engine.step()
        assert (r.job(job.id).state, r.job(job.id).error_code) == ("done", None)
        assert r.caches.descriptors.get_json(desc_key(ref))["version"] == fresh.version
    finally:
        r.engine.stop()
        r.fetcher.close()


def test_cancel_during_the_commit_keeps_the_finished_job(rig: Rig, db: sqlite3.Connection) -> None:
    _, _, units = factories.seed_fake(db, "fake-long")
    job = rig.job_for(units[0].id)
    inside, go = threading.Event(), threading.Event()
    real = rig.store.commit

    def slow(*args, **kwargs):  # type: ignore[no-untyped-def]
        inside.set()
        go.wait(5)
        return real(*args, **kwargs)

    rig.store.commit = slow  # type: ignore[method-assign]
    worker = threading.Thread(target=rig.engine.step)
    worker.start()
    assert inside.wait(10)
    seen: list[str] = []

    def cancel() -> None:
        conn = connect(rig.db_path)
        seen.append(rig.engine.cancel(conn, job.id).state)
        conn.close()

    canceller = threading.Thread(target=cancel)
    canceller.start()
    time.sleep(0.2)  # let cancel reach the run lock
    go.set()
    worker.join()
    canceller.join()
    assert seen == ["done"] and rig.job(job.id).state == "done"


def test_a_job_too_big_for_the_free_space_waits_instead_of_looping(
    rig: Rig, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Room above the floor, but not for this job: without a retry time the engine started it again at once, for ever."""
    ids = _manga(rig, "fake-manga")
    real = rig.store.ensure_space

    def small(need: int) -> None:
        if need > 0:
            raise StorageFull("not enough room for this one")
        real(need)

    monkeypatch.setattr(rig.store, "ensure_space", small)
    job = rig.job_for(ids[0])
    assert rig.engine.step() is True
    row = rig.job(job.id)
    assert (row.state, row.wait_reason, row.attempts) == ("waiting", "space", 0)
    assert row.next_attempt_at is not None
    assert rig.engine.step() is False
    monkeypatch.setattr(rig.store, "ensure_space", real)
    rig.advance(defaults.DOWNLOAD_SPACE_RETRY_S + 1, monkeypatch)
    assert rig.engine.step() is True
    assert rig.job(job.id).state == "done"
