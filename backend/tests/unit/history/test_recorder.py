"""P5-4 recorder: sessions are kept in memory and written in one background transaction (P-7, INV-23)."""

from __future__ import annotations

import sqlite3
import threading
import time
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pytest

from oneshelf.core import clock
from oneshelf.db.connection import connect
from oneshelf.db.migrate import migrate
from oneshelf.history import history_repo
from oneshelf.history.recorder import Recorder, start_recorder
from oneshelf.history.types import HistorySink, ProgressNote
from oneshelf.settings import defaults
from tests import factories

T0 = "2026-12-20T10:00:00.000Z"


def at(seconds: int) -> str:
    base = 10 * 3600
    s = base + seconds
    return f"2026-12-20T{s // 3600 % 24:02d}:{s % 3600 // 60:02d}:{s % 60:02d}.000Z"


@pytest.fixture(autouse=True)
def just_after_the_notes(monkeypatch: pytest.MonkeyPatch) -> None:
    """The notes carry fixed times; without this the recorder calls them idle once the real date moves on."""
    monkeypatch.setattr(clock, "now", lambda: clock.from_iso(at(60)))


@dataclass
class Env:
    db_path: Path
    conn: Any
    profile: str
    other: str
    work: str
    unit: str
    unit2: str
    work2: str
    unit3: str
    recorders: list[Recorder] = field(default_factory=list)

    def rec(self) -> Recorder:
        r = Recorder(self.db_path)
        self.recorders.append(r)
        return r


@pytest.fixture(autouse=True)
def _clock_at_t0(monkeypatch: pytest.MonkeyPatch) -> None:
    """The notes carry fixed times: without this, idle sessions are dropped once the real date passes them."""
    monkeypatch.setattr(clock, "now", lambda: clock.from_iso(T0))


@pytest.fixture
def env(tmp_path: Path) -> Iterator[Env]:
    db = tmp_path / "data" / "oneshelf.db"
    migrate(db, tmp_path / "snap")
    conn = connect(db)
    p = factories.make_profile(conn, name="A")
    q = factories.make_profile(conn, name="B")
    w = factories.make_work(conn)
    u = factories.make_units(conn, factories.make_track(conn, w.id).id, 2)
    w2 = factories.make_work(conn)
    u2 = factories.make_units(conn, factories.make_track(conn, w2.id).id, 1)
    conn.commit()
    e = Env(db, conn, p.id, q.id, w.id, u[0].id, u[1].id, w2.id, u2[0].id)
    yield e
    for r in e.recorders:
        r.close()
    conn.close()


def note(
    env: Env,
    seconds: int,
    *,
    state: str = "partial",
    fraction: float | None = 0.1,
    unit: str | None = None,
    work: str | None = None,
    profile: str | None = None,
) -> ProgressNote:
    return ProgressNote(
        profile or env.profile, unit or env.unit, work or env.work, state, fraction, at(seconds)
    )


def rows(env: Env) -> list[sqlite3.Row]:
    return env.conn.execute("SELECT * FROM reading_history ORDER BY started_at, id").fetchall()


def test_recorder_is_a_history_sink(env: Env) -> None:
    assert isinstance(env.rec(), HistorySink)


def test_notes_extend_one_session_within_the_gap(env: Env) -> None:
    r = env.rec()
    r.note(note(env, 0, fraction=0.1))
    r.note(note(env, 60, fraction=0.3))
    r.note(note(env, 100, fraction=0.5))
    (s,) = r.snapshot(env.profile)
    assert (s.started_at, s.ended_at) == (at(0), at(100))
    assert (s.active_s, s.fraction_start, s.fraction_end, s.completed) == (100, 0.1, 0.5, False)


def test_gap_starts_a_new_session(env: Env) -> None:
    r = env.rec()
    r.note(note(env, 0))
    r.note(note(env, 10))
    r.note(note(env, 10 + defaults.HISTORY_SESSION_GAP_S + 1))
    r.note(note(env, 10 + defaults.HISTORY_SESSION_GAP_S + 20))
    sessions = sorted(r.snapshot(env.profile), key=lambda s: s.started_at)
    assert len(sessions) == 2
    assert len({s.id for s in sessions}) == 2
    assert sessions[1].active_s == 19 or sessions[1].active_s == 20  # second session counts only its own time
    assert sessions[0].active_s == 10


def test_next_chapter_counts_the_time_since_the_last_one(env: Env) -> None:
    """The first write of a chapter comes with its first page turn: the time on its first page is reading too."""
    r = env.rec()
    r.note(note(env, 0))
    r.note(note(env, 60, state="read", fraction=1.0))
    r.note(note(env, 100, unit=env.unit2))
    by_unit = {s.unit_id: s for s in r.snapshot(env.profile)}
    assert by_unit[env.unit].active_s == 60
    assert (by_unit[env.unit2].started_at, by_unit[env.unit2].active_s) == (at(60), 40)


def test_next_chapter_time_is_capped(env: Env) -> None:
    r = env.rec()
    cap = defaults.HISTORY_ACTIVE_GAP_CAP_S
    r.note(note(env, 0))
    r.note(note(env, cap + 60, unit=env.unit2))
    (s,) = r.snapshot(env.profile)
    assert (s.started_at, s.ended_at, s.active_s) == (at(60), at(cap + 60), cap)


def test_time_is_not_carried_to_marks_other_works_profiles_or_after_a_gap(env: Env) -> None:
    r = env.rec()
    r.note(note(env, 0))
    r.note(note(env, 30, unit=env.unit2, state="read", fraction=1.0))  # marked read by hand
    r.note(note(env, 40, unit=env.unit3, work=env.work2))
    r.note(note(env, 40, unit=env.unit2, profile=env.other))
    assert [s.active_s for s in r.snapshot(env.profile)] == [0]
    assert r.snapshot(env.other) == []
    late = env.rec()
    late.note(note(env, 0))
    late.note(note(env, defaults.HISTORY_SESSION_GAP_S + 1, unit=env.unit2))
    assert late.snapshot(env.profile) == []


def test_forgotten_reading_is_not_carried_over(env: Env) -> None:
    r = env.rec()
    r.note(note(env, 0))
    r.forget(env.profile, env.work)
    r.note(note(env, 30, unit=env.unit2))
    r.forget(env.profile)
    r.note(note(env, 60))
    assert r.snapshot(env.profile) == []


def test_active_time_caps_long_pauses(env: Env) -> None:
    r = env.rec()
    r.note(note(env, 0))
    r.note(note(env, defaults.HISTORY_SESSION_GAP_S))  # inside the gap but a long pause
    (s,) = r.snapshot(env.profile)
    assert s.active_s == defaults.HISTORY_ACTIVE_GAP_CAP_S
    assert s.ended_at == at(defaults.HISTORY_SESSION_GAP_S)


def test_completed_marks_the_session(env: Env) -> None:
    r = env.rec()
    r.note(note(env, 0, state="partial"))
    r.note(note(env, 30, state="read", fraction=1.0))
    r.note(note(env, 40, state="partial", fraction=0.2))  # a later partial does not unmark it
    (s,) = r.snapshot(env.profile)
    assert s.completed is True


def test_snapshot_skips_empty_sessions_and_other_profiles(env: Env) -> None:
    r = env.rec()
    r.note(note(env, 0))  # one note: active_s 0 and not completed -> not shown
    r.note(note(env, 0, profile=env.other, state="read"))
    assert r.snapshot(env.profile) == []
    assert len(r.snapshot(env.other)) == 1


def test_notes_do_not_write_until_flush(env: Env) -> None:
    r = env.rec()
    before = env.conn.total_changes
    for i in range(500):
        r.note(note(env, i % 800, fraction=(i % 100) / 100))
    assert env.conn.total_changes == before
    assert rows(env) == []
    wal = env.db_path.with_name(env.db_path.name + "-wal")
    size = wal.stat().st_size if wal.exists() else 0
    r.flush()
    assert len(rows(env)) == 1
    r.flush()  # nothing dirty: no second write
    assert len(rows(env)) == 1
    assert wal.stat().st_size >= size


def test_flush_is_one_transaction(env: Env) -> None:
    r = env.rec()
    r.note(note(env, 0))
    r.note(note(env, 5))
    r.note(note(env, 0, unit=env.unit2, state="read"))
    r.note(note(env, 0, unit=env.unit3, work=env.work2, state="read"))
    commits: list[str] = []
    wconn = connect(env.db_path)
    wconn.set_trace_callback(lambda sql: commits.append(sql) if sql.startswith("COMMIT") else None)
    r._conn = wconn  # noqa: SLF001
    r.flush()
    assert commits == ["COMMIT"]
    assert len(rows(env)) == 3
    r.note(note(env, 20))  # extends the same, already stored session -> upsert, not a duplicate
    r.flush()
    stored = [x for x in rows(env) if x["unit_id"] == env.unit]
    assert len(stored) == 1 and stored[0]["active_s"] == 20 and stored[0]["ended_at"] == at(20)
    assert stored[0]["started_at"] == at(0)


def test_flush_skips_an_open_nobody_read(env: Env) -> None:
    r = env.rec()
    r.note(note(env, 0))  # a single note: no time spent, not finished
    r.flush()
    assert rows(env) == []
    r.note(note(env, 30))  # the same session now has reading time
    r.flush()
    assert len(rows(env)) == 1


def test_note_is_constant_time(env: Env) -> None:
    r = env.rec()

    def per_note(n: int) -> float:
        start = time.perf_counter()
        for i in range(n):
            r.note(note(env, i % 500))
        return (time.perf_counter() - start) / n

    per_note(200)  # warm up
    small = per_note(2000)
    for i in range(500):  # many other open sessions must not slow a note down
        r.note(ProgressNote(env.profile, f"u{i}", env.work, "partial", 0.1, at(0)))
    big = per_note(2000)
    assert big < 0.0005
    assert big < small * 20 + 0.0001


def test_open_sessions_are_bounded(env: Env, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(defaults, "HISTORY_OPEN_SESSIONS_MAX", 3)
    r = env.rec()
    for i in range(6):
        r.note(ProgressNote(env.profile, f"unit-{i}", env.work, "read", 1.0, at(i)))
    assert len(r.snapshot(env.profile)) == 6  # closed-but-unflushed sessions still show
    assert len(r._open) <= 3  # noqa: SLF001


def test_flush_skips_deleted_profiles_and_paused_history(env: Env) -> None:
    r = env.rec()
    ghost = "ghost-profile"
    r.note(note(env, 0, state="read"))
    r.note(note(env, 0, profile=ghost, state="read"))
    r.note(note(env, 0, profile=env.other, state="read"))
    env.conn.execute(
        "INSERT INTO profile_settings(profile_id,key,value_json,updated_at) VALUES (?,?,?,?)",
        (env.other, "history_enabled", "false", T0),
    )
    env.conn.commit()
    r.flush()
    assert [x["profile_id"] for x in rows(env)] == [env.profile]
    assert r.snapshot(env.other) == []  # dropped, not kept for the next flush


def test_forget_drops_pending_sessions(env: Env) -> None:
    r = env.rec()
    r.note(note(env, 0, state="read"))
    r.note(note(env, 0, state="read", unit=env.unit3, work=env.work2))
    r.forget(env.profile, env.work)
    assert [s.work_id for s in r.snapshot(env.profile)] == [env.work2]
    r.forget(env.profile)
    assert r.snapshot(env.profile) == []
    r.flush()
    assert rows(env) == []


def test_clear_during_flush_leaves_nothing(env: Env, monkeypatch: pytest.MonkeyPatch) -> None:
    r = env.rec()
    r.note(note(env, 0, state="read"))
    in_write = threading.Event()
    release = threading.Event()
    real = history_repo.upsert_sessions

    def slow(conn: Any, sessions: Any) -> None:
        in_write.set()
        release.wait(5)
        real(conn, sessions)

    monkeypatch.setattr(history_repo, "upsert_sessions", slow)
    flusher = threading.Thread(target=r.flush)
    flusher.start()
    assert in_write.wait(5)
    done = threading.Event()

    def clear() -> None:
        r.forget(env.profile)  # must wait for the in-flight flush
        history_repo.delete_all(env.conn, env.profile)
        env.conn.commit()
        done.set()

    clearer = threading.Thread(target=clear)
    clearer.start()
    time.sleep(0.2)
    assert not done.is_set()  # forget is waiting for the write lock
    release.set()
    flusher.join(5)
    clearer.join(5)
    assert done.is_set()
    assert rows(env) == []
    r.flush()
    assert rows(env) == []


def test_forget_between_take_and_write_is_not_written(env: Env, monkeypatch: pytest.MonkeyPatch) -> None:
    r = env.rec()
    r.note(note(env, 0, state="read"))
    real_take = r._take_dirty  # noqa: SLF001

    def take_then_forget() -> Any:
        taken = real_take()
        r.forget(env.profile)  # lands after the dirty set was taken, before the write
        return taken

    monkeypatch.setattr(r, "_take_dirty", take_then_forget)
    r.flush()
    assert rows(env) == []


def test_close_flushes(env: Env) -> None:
    r = start_recorder(env.db_path)
    r.note(note(env, 0, state="read"))
    assert rows(env) == []
    r.close()
    assert len(rows(env)) == 1


def test_background_thread_flushes(env: Env, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(defaults, "HISTORY_FLUSH_INTERVAL_S", 0.05)
    r = start_recorder(env.db_path)
    try:
        r.note(note(env, 0, state="read"))
        deadline = time.time() + 5
        while time.time() < deadline and not rows(env):
            time.sleep(0.05)
        assert len(rows(env)) == 1
    finally:
        r.close()


def test_deleted_entry_is_not_written_again(env: Env) -> None:
    r = env.rec()
    r.note(note(env, 0))
    r.note(note(env, 60))
    (sid,) = [s.id for s in r.snapshot(env.profile)]
    r.flush()  # the session is stored; it stays open in memory (not dirty)
    assert [x["id"] for x in rows(env)] == [sid]
    r.forget_session(env.profile, sid)
    history_repo.delete_by_id(env.conn, env.profile, sid)
    env.conn.commit()
    r.note(note(env, 120))  # the reader is still open: starts a new session, never the deleted one
    r.flush()
    assert rows(env) == []
    assert all(s.id != sid for s in r.snapshot(env.profile))


def test_forget_session_keeps_other_sessions_of_the_work(env: Env) -> None:
    r = env.rec()
    r.note(note(env, 0, state="read"))
    r.note(note(env, 0, state="read", unit=env.unit2))
    first = next(s.id for s in r.snapshot(env.profile) if s.unit_id == env.unit)
    r.forget_session(env.profile, first)
    assert [s.unit_id for s in r.snapshot(env.profile)] == [env.unit2]


def test_forget_session_between_take_and_write_is_not_written(
    env: Env, monkeypatch: pytest.MonkeyPatch
) -> None:
    r = env.rec()
    r.note(note(env, 0, state="read"))
    (sid,) = [s.id for s in r.snapshot(env.profile)]
    real_take = r._take_dirty  # noqa: SLF001

    def take_then_forget() -> Any:
        taken = real_take()
        r.forget_session(env.profile, sid)
        return taken

    monkeypatch.setattr(r, "_take_dirty", take_then_forget)
    r.flush()
    assert rows(env) == []


def test_close_never_raises_when_the_final_flush_fails(env: Env, monkeypatch: pytest.MonkeyPatch) -> None:
    r = env.rec()
    r.note(note(env, 0, state="read"))

    def boom(conn: Any, sessions: Any) -> None:
        raise sqlite3.OperationalError("database is locked")

    monkeypatch.setattr(history_repo, "upsert_sessions", boom)
    r.close()  # must not raise
    assert r._conn is None  # noqa: SLF001
