"""FollowScheduler (P4-4): grouping, parallelism, full/incremental choice, E69 throttle, sweep, idle cost."""

from __future__ import annotations

import random
import sqlite3
import threading
import time
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from oneshelf.core import clock
from oneshelf.db.connection import connect
from oneshelf.db.migrate import migrate
from oneshelf.events.types import NullPublisher
from oneshelf.follows import follows_repo, watch_repo
from oneshelf.follows import scheduler as scheduler_mod
from oneshelf.follows.checker import CheckOutcome
from oneshelf.follows.scheduler import FollowScheduler
from oneshelf.follows.types import NullReleaseSink
from oneshelf.settings import defaults
from oneshelf.sources.registry_core import SimpleRegistry
from tests import factories
from tests.fakes.follows import FakeClock
from tests.fakes.release_source import GrowingFakeAdapter

START = datetime(2026, 3, 1, 12, 0, tzinfo=UTC)


class RecordingChecker:
    def __init__(self, hold_s: float = 0.0) -> None:
        self.calls: list[tuple[str, bool]] = []
        self.hold_s = hold_s
        self._lock = threading.Lock()
        self.active = 0
        self.max_active = 0
        self.active_by_source: dict[str, int] = {}
        self.max_by_source: dict[str, int] = {}
        self.source_of: dict[str, str] = {}

    def check(self, track_id: str, *, full: bool) -> CheckOutcome:
        src = self.source_of[track_id]
        with self._lock:
            self.calls.append((track_id, full))
            self.active += 1
            self.max_active = max(self.max_active, self.active)
            self.active_by_source[src] = self.active_by_source.get(src, 0) + 1
            self.max_by_source[src] = max(self.max_by_source.get(src, 0), self.active_by_source[src])
        time.sleep(self.hold_s)
        with self._lock:
            self.active -= 1
            self.active_by_source[src] -= 1
        return CheckOutcome(track_id, "ok", "full" if full else "incremental")


@dataclass
class Env:
    db_path: Path
    conn: sqlite3.Connection
    clock: FakeClock
    registry: SimpleRegistry
    profile: str
    tracks: dict[str, list[str]] = field(default_factory=dict)  # source -> track ids
    sleeps: list[float] = field(default_factory=list)

    def add_track(self, source: str, *, baseline: str | None = None, due: str | None = None) -> str:
        work = factories.make_work(self.conn)
        t = factories.make_track(self.conn, work.id, source_id=source)
        now = clock.now_iso()
        follows_repo.upsert(self.conn, self.profile, t.id, work.id, notify=True, download_new=False, now=now)
        watch_repo.ensure(self.conn, t.id, baseline_at=baseline, next_check_at=due or now, now=now)
        self.tracks.setdefault(source, []).append(t.id)
        return t.id

    def scheduler(self, checker: Any | None = None, **kw: Any) -> FollowScheduler:
        return FollowScheduler(
            self.db_path,
            self.registry,
            publisher=NullPublisher(),
            sink=NullReleaseSink(),
            rng=random.Random(3),
            checker=checker,
            sleep=self.sleeps.append,
            **kw,
        )


def _adapter(source_id: str) -> GrowingFakeAdapter:
    a = GrowingFakeAdapter()
    a.info = replace(a.info, id=source_id)
    return a


@pytest.fixture
def env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Env]:
    path = tmp_path / "db" / "oneshelf.db"
    migrate(path, tmp_path / "snaps")
    conn = connect(path)
    fc = FakeClock(START).install(monkeypatch)
    registry = SimpleRegistry([_adapter("fake")])  # the stub checker never reads it
    p = factories.make_profile(conn, name="A")
    yield Env(path, conn, fc, registry, p.id)
    conn.close()


def test_run_due_checks_only_due_tracks(env: Env) -> None:
    due = env.add_track("fake")
    later = (env.clock.now() + timedelta(hours=1)).isoformat()
    env.add_track("fake", due=clock.to_iso(env.clock.now() + timedelta(hours=1)))
    ck = RecordingChecker()
    ck.source_of = {due: "fake"}
    assert env.scheduler(ck).run_due() == 1
    assert [t for t, _ in ck.calls] == [due]
    assert later


def test_checks_of_one_source_run_in_sequence_with_spacing(env: Env) -> None:
    ids = [env.add_track("fake") for _ in range(3)]
    ck = RecordingChecker(hold_s=0.02)
    ck.source_of = dict.fromkeys(ids, "fake")
    assert env.scheduler(ck).run_due() == 3
    assert ck.max_by_source["fake"] == 1
    assert env.sleeps == [defaults.FOLLOW_CHECK_SPACING_S] * 2  # between checks, not after the last


def test_at_most_two_sources_at_once(env: Env) -> None:
    ck = RecordingChecker(hold_s=0.05)
    for src in ("fake", "fake2", "fake3"):
        for _ in range(2):
            ck.source_of[env.add_track(src)] = src
    assert env.scheduler(ck).run_due() == 6
    assert ck.max_active == defaults.FOLLOW_CHECK_PARALLEL_SOURCES == 2
    assert all(m == 1 for m in ck.max_by_source.values())


def test_full_when_baseline_missing_trust_suspicious_or_full_check_is_old(env: Env) -> None:
    now = clock.now_iso()
    old = clock.to_iso(env.clock.now() - timedelta(seconds=defaults.FOLLOW_FULL_CHECK_EVERY_S + 60))
    recent = clock.to_iso(env.clock.now() - timedelta(hours=1))
    no_base = env.add_track("fake")
    suspicious = env.add_track("fake", baseline=now)
    stale = env.add_track("fake", baseline=now)
    fresh = env.add_track("fake", baseline=now)
    for t, last_full in ((suspicious, recent), (stale, old), (fresh, recent)):
        env.conn.execute("UPDATE track_watch SET last_full_at = ? WHERE track_id = ?", (last_full, t))
    env.conn.execute(
        "INSERT INTO catalog_trust(track_id, state, reason, lost_hash, lost_count, known_count, suspicious_since,"
        " last_suspicious_at, updated_at) VALUES (?, 'suspicious', 'collapse', 'h', 5, 100, ?, ?, ?)",
        (suspicious, now, now, now),
    )
    ck = RecordingChecker()
    ck.source_of = dict.fromkeys((no_base, suspicious, stale, fresh), "fake")
    env.scheduler(ck).run_due()
    assert dict(ck.calls) == {no_base: True, suspicious: True, stale: True, fresh: False}


def test_a_failing_checker_does_not_stop_the_pass(env: Env) -> None:
    a, b = env.add_track("fake"), env.add_track("fake")
    seen: list[str] = []

    class Boom:
        def check(self, track_id: str, *, full: bool) -> CheckOutcome:
            seen.append(track_id)
            if track_id == a:
                raise RuntimeError("x")
            return CheckOutcome(track_id, "ok", "full")

    env.scheduler(Boom()).run_due()
    assert set(seen) == {a, b}


def test_request_check_makes_the_track_due_now_unless_checked_recently(env: Env) -> None:
    t = env.add_track("fake", due=clock.to_iso(env.clock.now() + timedelta(hours=5)))
    s = env.scheduler(RecordingChecker())
    queued = s.request_check(t)
    assert queued == clock.to_iso(env.clock.now())
    w = watch_repo.get(env.conn, t)
    assert w is not None and w.next_check_at == queued
    # checked a moment ago: throttled
    env.conn.execute(
        "UPDATE track_watch SET last_check_at = ?, next_check_at = ? WHERE track_id = ?",
        (clock.now_iso(), clock.to_iso(env.clock.now() + timedelta(hours=5)), t),
    )
    assert s.request_check(t) is None
    env.clock.advance(defaults.FOLLOW_MANUAL_CHECK_MIN_S + 1)
    assert s.request_check(t) is not None
    assert s.request_check("no-such-track") is None


def test_request_check_wakes_the_loop(env: Env) -> None:
    t = env.add_track("fake", due=clock.to_iso(env.clock.now() + timedelta(hours=5)))
    s = env.scheduler(RecordingChecker())
    s.request_check(t)
    assert s._wake.is_set()  # noqa: SLF001


def test_sweep_purges_expired_unfollows_and_orphan_watches(env: Env) -> None:
    gone = env.add_track("fake")
    kept = env.add_track("fake")
    too_new = env.add_track("fake")
    other = factories.make_profile(env.conn, name="B").id
    now = env.clock.now()
    old = clock.to_iso(now - timedelta(seconds=defaults.FOLLOW_UNDO_WINDOW_S + 5))
    young = clock.to_iso(now - timedelta(seconds=5))
    follows_repo.remove(env.conn, env.profile, gone, now=old)
    follows_repo.remove(env.conn, env.profile, too_new, now=young)
    env.scheduler(RecordingChecker()).sweep()
    assert follows_repo.get(env.conn, env.profile, gone) is None  # purged
    assert watch_repo.get(env.conn, gone) is None  # orphan watch dropped
    assert follows_repo.get(env.conn, env.profile, too_new) is not None  # still undoable
    assert watch_repo.get(env.conn, too_new) is not None
    assert watch_repo.get(env.conn, kept) is not None
    assert other


def test_sweep_prunes_old_notifications_of_a_quiet_profile(env: Env) -> None:
    from oneshelf.notifications import notifications_repo

    work = factories.make_work(env.conn)
    track = factories.make_track(env.conn, work.id)
    now = env.clock.now()
    for key, age_days in (("old", defaults.NOTIFICATIONS_KEEP_DAYS + 5), ("fresh", 1)):
        notifications_repo.insert(
            env.conn, env.profile, id=f"n-{key}", dedupe_key=key, work_id=work.id, track_id=track.id,
            batch_id=None, unit_ids=[], unit_count=1, created_at=clock.to_iso(now - timedelta(days=age_days)),
        )  # fmt: skip
    env.scheduler(RecordingChecker()).sweep()
    left = [r["dedupe_key"] for r in env.conn.execute("SELECT dedupe_key FROM notifications")]
    assert left == ["fresh"]


def test_stop_join_uses_the_default(env: Env) -> None:
    assert defaults.FOLLOW_SCHEDULER_STOP_JOIN_S == 5.0


def test_idle_tick_is_one_select(env: Env, monkeypatch: pytest.MonkeyPatch) -> None:
    env.add_track("fake", due=clock.to_iso(env.clock.now() + timedelta(hours=5)))
    statements: list[str] = []
    real_connect: Callable[[Path], sqlite3.Connection] = scheduler_mod.connect

    def traced(path: Path) -> sqlite3.Connection:
        c = real_connect(path)
        c.set_trace_callback(statements.append)
        return c

    monkeypatch.setattr(scheduler_mod, "connect", traced)
    assert env.scheduler(RecordingChecker()).run_due() == 0  # F-6
    sql = [
        s
        for s in statements
        if s.lstrip().upper().startswith(("SELECT", "INSERT", "UPDATE", "DELETE", "BEGIN"))
    ]
    assert len(sql) == 1 and sql[0].lstrip().upper().startswith("SELECT")


def test_stop_joins_within_five_seconds(env: Env) -> None:
    s = env.scheduler(RecordingChecker(), start_delay_s=3600.0)
    s.start()
    t0 = time.monotonic()
    s.stop()
    assert time.monotonic() - t0 < 5


def test_thread_runs_due_checks_after_the_start_delay(env: Env) -> None:
    t = env.add_track("fake")
    ck = RecordingChecker()
    ck.source_of = {t: "fake"}
    s = env.scheduler(ck, start_delay_s=0.0, tick_s=0.05)
    s.start()
    try:
        deadline = time.monotonic() + 3
        while not ck.calls and time.monotonic() < deadline:
            time.sleep(0.01)
    finally:
        s.stop()
    assert [c[0] for c in ck.calls] == [t]


def test_default_start_delay_keeps_short_lived_apps_quiet() -> None:
    assert defaults.FOLLOW_SCHEDULER_START_DELAY_S >= 30
