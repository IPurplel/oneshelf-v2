"""FollowChecker (P4-4): fetch at BACKGROUND, apply + detect + record in one transaction, notify, sink, events."""

from __future__ import annotations

import random
import sqlite3
from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from oneshelf.core import clock
from oneshelf.db.connection import connect
from oneshelf.db.migrate import migrate
from oneshelf.follows import follows_repo, watch_repo
from oneshelf.follows.checker import FollowChecker
from oneshelf.follows.types import DetectResult, ProfileRelease, ReleaseBatch
from oneshelf.notifications import service as notify_service
from oneshelf.settings import defaults
from oneshelf.sources.base import CatalogResult, Priority, SourceError, Ticket, UnitMeta
from oneshelf.sources.registry_core import SimpleRegistry
from tests import factories
from tests.fakes.follows import FakeClock, RecordingPublisher, RecordingReleaseSink
from tests.fakes.release_source import GrowingFakeAdapter

START = datetime(2026, 3, 1, 12, 0, tzinfo=UTC)
KEY = "fake-long"  # 120 chapters, newest-first pages of 50


class StubDetect:
    """Stand-in for P4-3: first call sets the baseline; later calls release every unit not released yet."""

    def __init__(self) -> None:
        self.calls = 0
        self.script: DetectResult | None = None
        self.known: set[str] = set()

    def _units(self, conn: Any, track_id: str) -> list[str]:
        rows = conn.execute("SELECT id FROM units WHERE track_id = ? ORDER BY source_order", (track_id,))
        return [r["id"] for r in rows]

    def __call__(self, conn: Any, track_id: str, *, now_iso: str) -> DetectResult:
        self.calls += 1
        if self.script is not None:
            return self.script
        w = watch_repo.get(conn, track_id)
        assert w is not None
        if w.baseline_at is None:
            watch_repo.set_baseline(conn, track_id, now_iso, now=now_iso)
            self.known = set(self._units(conn, track_id))
            return DetectResult(track_id, "baseline")
        ids = [u for u in self._units(conn, track_id) if u not in self.known]
        batch = watch_repo.insert_batch(conn, track_id, ids, detected_at=now_iso)
        return DetectResult(track_id, "new", batch) if batch else DetectResult(track_id, "none")


@dataclass
class StubNotify:
    batches: list[ReleaseBatch] = field(default_factory=list)
    conn_holder: list[sqlite3.Connection] = field(default_factory=list)

    def __call__(self, conn: Any, batch: ReleaseBatch) -> notify_service.FanOut:
        self.batches.append(batch)
        rows = follows_repo.active_followers(conn, batch.track_id)
        return notify_service.FanOut(
            [
                ProfileRelease(f.profile_id, f.track_id, f.work_id, batch.unit_ids, f.download_new)
                for f in rows
            ],
            [],
        )


@dataclass
class Env:
    db_path: Path
    conn: sqlite3.Connection
    clock: FakeClock
    adapter: GrowingFakeAdapter
    registry: SimpleRegistry
    publisher: RecordingPublisher
    sink: RecordingReleaseSink
    detect: StubDetect
    notify: Any  # StubNotify, or a replacement fan-out callable
    track_id: str
    work_id: str
    profiles: list[str]
    refreshing: set[str] = field(default_factory=set)

    def checker(self) -> FollowChecker:
        return FollowChecker(
            self.db_path,
            self.registry,
            publisher=self.publisher,
            sink=self.sink,
            fan_out_fn=self.notify,
            detect_fn=self.detect,
            is_refreshing=lambda t: t in self.refreshing,
            rng=random.Random(7),
        )

    def watch(self) -> Any:
        w = watch_repo.get(self.conn, self.track_id)
        assert w is not None
        return w


@pytest.fixture
def env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Env]:
    path = tmp_path / "db" / "oneshelf.db"
    migrate(path, tmp_path / "snaps")
    conn = connect(path)
    fc = FakeClock(START).install(monkeypatch)
    adapter = GrowingFakeAdapter()
    registry = SimpleRegistry([adapter])
    work = factories.make_work(conn)
    track = factories.make_track(conn, work.id, source_key=KEY, language="ar")
    p1 = factories.make_profile(conn, name="A")
    p2 = factories.make_profile(conn, name="B")
    now = clock.now_iso()
    follows_repo.upsert(conn, p1.id, track.id, work.id, notify=True, download_new=True, now=now)
    follows_repo.upsert(conn, p2.id, track.id, work.id, notify=True, download_new=False, now=now)
    watch_repo.ensure(conn, track.id, baseline_at=None, next_check_at=now, now=now)
    yield Env(
        path,
        conn,
        fc,
        adapter,
        registry,
        RecordingPublisher(),
        RecordingSinkAllowing(),
        StubDetect(),
        StubNotify(),
        track.id,
        work.id,
        [p1.id, p2.id],
    )
    conn.close()


def RecordingSinkAllowing() -> RecordingReleaseSink:  # noqa: N802
    return RecordingReleaseSink(allowed={"fake"})


def _spy_pages(adapter: GrowingFakeAdapter) -> list[int]:
    """Count progress() invocations (= chapter-list pages read) per list_units call."""
    pages: list[int] = []
    real = adapter.list_units

    def spy(
        source_key: str,
        language: str,
        *,
        ticket: Ticket | None = None,
        progress: Callable[[Sequence[UnitMeta]], bool] | None = None,
    ) -> CatalogResult:
        n = 0
        pages.append(0)

        def counting(batch: Sequence[UnitMeta]) -> bool:
            nonlocal n
            n += 1
            pages[-1] = n
            return True if progress is None else progress(batch)

        return real(source_key, language, ticket=ticket, progress=counting)

    adapter.list_units = spy  # type: ignore[method-assign]
    return pages


def test_full_check_reads_every_page(env: Env) -> None:
    pages = _spy_pages(env.adapter)
    out = env.checker().check(env.track_id, full=True)
    assert pages == [3]  # 120 units = 50 + 50 + 20
    assert out.kind == "full"
    assert env.watch().last_full_at is not None


def test_incremental_3asq_reads_first_page_only(env: Env, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(defaults, "FOLLOW_FIRST_PAGE_ONLY_SOURCES", ("fake",))
    env.checker().check(env.track_id, full=True)  # baseline
    env.adapter.grow(KEY, 3)
    pages = _spy_pages(env.adapter)
    out = env.checker().check(env.track_id, full=False)
    assert pages == [1]  # F-1: one chapter-list request
    assert out.kind == "incremental"
    assert out.result == "new"
    assert out.new_units == 3


def test_incremental_of_other_sources_reads_the_complete_list(env: Env) -> None:
    env.checker().check(env.track_id, full=True)
    pages = _spy_pages(env.adapter)
    env.checker().check(env.track_id, full=False)
    assert pages == [3]


def test_checks_use_background_tickets(env: Env) -> None:
    env.checker().check(env.track_id, full=True)
    assert env.adapter.calls
    assert {p for (m, _k, _i, p) in env.adapter.calls if m == "list_units"} == {Priority.BACKGROUND}


def test_new_units_produce_one_batch_and_one_notify_call(env: Env) -> None:
    env.checker().check(env.track_id, full=True)  # baseline
    env.adapter.grow(KEY, 3)
    out = env.checker().check(env.track_id, full=True)
    assert out.result == "new" and out.new_units == 3
    assert len(env.notify.batches) == 1
    assert len(env.notify.batches[0].unit_ids) == 3
    w = env.watch()
    assert w.last_result == "new" and w.failures == 0
    lo = clock.from_iso(w.next_check_at) - env.clock.now()
    assert (
        defaults.FOLLOW_CHECK_INTERVAL_S - defaults.FOLLOW_CHECK_JITTER_S
        <= lo.total_seconds()
        <= defaults.FOLLOW_CHECK_INTERVAL_S + defaults.FOLLOW_CHECK_JITTER_S
    )


def test_no_new_units_do_not_notify(env: Env) -> None:
    env.checker().check(env.track_id, full=True)
    out = env.checker().check(env.track_id, full=True)
    assert out.result == "ok"
    assert env.notify.batches == []
    assert env.watch().last_result == "ok"


def test_suspicious_rechecks_in_two_hours_and_never_notifies(env: Env) -> None:
    env.detect.script = DetectResult(env.track_id, "suspicious")
    out = env.checker().check(env.track_id, full=True)
    assert out.result == "suspicious"
    assert env.notify.batches == []
    w = env.watch()
    assert w.last_result == "suspicious"
    wait = (clock.from_iso(w.next_check_at) - env.clock.now()).total_seconds()
    assert wait == pytest.approx(defaults.FOLLOW_SUSPICIOUS_RECHECK_S)


def test_error_backs_off_with_retry_after(env: Env) -> None:
    env.adapter.fail_next("list_units", SourceError("rate_limited", "slow", retry_after=7200))
    out = env.checker().check(env.track_id, full=True)
    assert (out.result, out.error_code, out.retry_after) == ("error", "rate_limited", 7200)
    w = env.watch()
    assert (w.last_result, w.last_error_code, w.failures) == ("error", "rate_limited", 1)
    wait = (clock.from_iso(w.next_check_at) - env.clock.now()).total_seconds()
    assert wait >= 7200  # never sooner than Retry-After
    assert wait <= max(7200, defaults.FOLLOW_RETRY_MAX_S)


def test_repeated_errors_grow_failures_and_stay_capped(env: Env) -> None:
    for _ in range(12):
        env.adapter.fail_next("list_units", SourceError("unavailable", "down"))
        env.checker().check(env.track_id, full=False)
        wait = (clock.from_iso(env.watch().next_check_at) - env.clock.now()).total_seconds()
        assert 0 <= wait <= defaults.FOLLOW_RETRY_MAX_S
    assert env.watch().failures == 12


def test_network_exception_is_an_error_not_a_crash(env: Env) -> None:
    import httpx

    env.adapter.fail_next("list_units", httpx.ConnectError("boom"))  # type: ignore[arg-type]
    out = env.checker().check(env.track_id, full=True)
    assert (out.result, out.error_code) == ("error", "unavailable")
    assert env.watch().failures == 1


def test_not_found_is_an_error_with_the_normal_interval(env: Env) -> None:
    env.adapter.fail_next("list_units", SourceError("not_found", "gone"))
    out = env.checker().check(env.track_id, full=True)
    assert out.result == "error" and out.error_code == "not_found"
    wait = (clock.from_iso(env.watch().next_check_at) - env.clock.now()).total_seconds()
    assert wait >= defaults.FOLLOW_CHECK_INTERVAL_S - defaults.FOLLOW_CHECK_JITTER_S


@pytest.mark.parametrize("code", ["robots_disallowed", "capability", "disabled", "forbidden_host"])
def test_robots_or_capability_is_skipped(env: Env, code: str) -> None:
    env.adapter.fail_next("list_units", SourceError(code, "no"))  # type: ignore[arg-type]
    out = env.checker().check(env.track_id, full=True)
    assert out.result == "skipped"
    w = env.watch()
    assert (w.last_result, w.failures) == ("skipped", 0)
    wait = (clock.from_iso(w.next_check_at) - env.clock.now()).total_seconds()
    assert wait >= defaults.FOLLOW_CHECK_INTERVAL_S - defaults.FOLLOW_CHECK_JITTER_S


def test_disabled_source_is_skipped_without_a_request(env: Env) -> None:
    env.registry._enabled["fake"] = False
    out = env.checker().check(env.track_id, full=True)
    assert out.result == "skipped"
    assert env.adapter.calls == []


def test_non_followable_source_is_skipped_without_a_request(
    env: Env, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(defaults, "FOLLOW_EXCLUDED_SOURCES", ("fake",))
    out = env.checker().check(env.track_id, full=True)
    assert out.result == "skipped"
    assert env.adapter.calls == []


def test_sink_gets_only_download_new_releases(env: Env) -> None:
    env.checker().check(env.track_id, full=True)
    env.adapter.grow(KEY, 2)
    env.checker().check(env.track_id, full=True)
    assert len(env.sink.calls) == 1
    got = env.sink.calls[0]
    assert [r.profile_id for r in got] == [env.profiles[0]]
    assert all(r.download_new for r in got)


def test_sink_not_called_when_nobody_opted_in(env: Env) -> None:
    follows_repo.upsert(
        env.conn,
        env.profiles[0],
        env.track_id,
        env.work_id,
        notify=True,
        download_new=False,
        now=clock.now_iso(),
    )
    env.checker().check(env.track_id, full=True)
    env.adapter.grow(KEY, 2)
    env.checker().check(env.track_id, full=True)
    assert env.sink.calls == []


def test_sink_failure_does_not_fail_check(env: Env) -> None:
    def boom(conn: Any, releases: Sequence[ProfileRelease]) -> None:
        raise RuntimeError("sink down")

    env.sink.on_releases = boom  # type: ignore[method-assign]
    env.checker().check(env.track_id, full=True)
    env.adapter.grow(KEY, 2)
    out = env.checker().check(env.track_id, full=True)
    assert out.result == "new"
    assert env.watch().last_result == "new"


def test_refreshing_track_is_rescheduled(env: Env) -> None:
    env.refreshing.add(env.track_id)
    out = env.checker().check(env.track_id, full=True)
    assert out.result == "skipped"
    assert env.adapter.calls == []  # never runs together with a user's refresh
    wait = (clock.from_iso(env.watch().next_check_at) - env.clock.now()).total_seconds()
    assert wait == pytest.approx(defaults.FOLLOW_REFRESH_RETRY_S)


def test_followers_get_follow_and_units_events_on_new_releases(env: Env) -> None:
    env.checker().check(env.track_id, full=True)
    env.adapter.grow(KEY, 1)
    env.checker().check(env.track_id, full=True)
    for pid in env.profiles:
        types = [e.type for e in env.publisher.for_profile(pid)]
        assert "units" in types
        assert "follow" in types


def test_detect_failure_rolls_back_the_catalogue_write(env: Env) -> None:
    def boom(conn: Any, track_id: str, *, now_iso: str) -> DetectResult:
        raise RuntimeError("detect broke")

    env.detect = boom  # type: ignore[assignment]
    out = env.checker().check(env.track_id, full=True)
    assert out.result == "error"
    n = env.conn.execute("SELECT COUNT(*) FROM units WHERE track_id = ?", (env.track_id,)).fetchone()[0]
    assert n == 0  # apply_catalog + detect + record_check are one transaction


def test_notify_failure_rolls_back_the_batch_and_the_next_check_notifies_once(env: Env) -> None:
    env.checker().check(env.track_id, full=True)  # baseline
    env.adapter.grow(KEY, 2)
    env.clock.advance(60)  # the new units are first seen after the follows
    calls: list[int] = []

    def flaky(conn: Any, batch: ReleaseBatch) -> notify_service.FanOut:
        out = notify_service.fan_out(conn, batch)  # really inserts, then fails: e.g. "database is locked"
        calls.append(1)
        if len(calls) == 1:
            raise RuntimeError("database is locked")
        return out

    env.notify = flaky
    first = env.checker().check(env.track_id, full=True)
    assert first.result == "error"
    count = "SELECT COUNT(*) FROM {} WHERE track_id = ?"
    assert env.conn.execute(count.format("notifications"), (env.track_id,)).fetchone()[0] == 0
    assert env.conn.execute(count.format("release_batches"), (env.track_id,)).fetchone()[0] == 0  # not lost
    assert [
        e for pid in env.profiles for e in env.publisher.for_profile(pid) if e.type == "notification"
    ] == []

    env.clock.advance(7200)
    second = env.checker().check(env.track_id, full=True)
    assert second.result == "new"
    for pid in env.profiles:
        n = env.conn.execute("SELECT COUNT(*) FROM notifications WHERE profile_id = ?", (pid,)).fetchone()[0]
        assert n == 1
        events = [e for e in env.publisher.for_profile(pid) if e.type == "notification"]
        assert len(events) == 1  # published after the commit, once
