import sqlite3
import threading
from collections.abc import Callable, Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from oneshelf.core import clock
from oneshelf.db.connection import connect
from oneshelf.db.migrate import migrate
from oneshelf.profiles.models import ProfileRow, SessionView
from oneshelf.profiles.session_repo import SessionStore, flush_activity, hash_token, load_session
from oneshelf.settings import defaults

T0 = datetime(2026, 3, 1, 8, 0, 0, tzinfo=UTC)


class FakeNow:
    def __init__(self) -> None:
        self.t = T0

    def __call__(self) -> datetime:
        return self.t

    def advance(self, seconds: float) -> None:
        self.t += timedelta(seconds=seconds)


@pytest.fixture
def db(tmp_path: Path) -> Iterator[Path]:
    path = tmp_path / "s.db"
    migrate(path, tmp_path / "snap")
    yield path


@pytest.fixture
def counted(db: Path) -> Iterator[tuple[Callable[[], sqlite3.Connection], list[str]]]:
    """conn_factory whose connections record every SQL statement executed."""
    statements: list[str] = []
    opened: list[sqlite3.Connection] = []

    def factory() -> sqlite3.Connection:
        c = connect(db)
        c.set_trace_callback(statements.append)
        opened.append(c)
        return c

    yield factory, statements
    for c in opened:
        c.close()


def seed(db: Path, *, owner_pin_verified: str | None, token: str = "tok") -> tuple[str, str, str]:
    conn = connect(db)
    iso = clock.to_iso(T0)
    conn.execute(
        "INSERT INTO profiles(id,name,avatar,color,is_owner,pin_hash,created_at,updated_at)"
        " VALUES ('own','Owner','O','forest',1,'scrypt$x',?,?)",
        (iso, iso),
    )
    conn.execute(
        "INSERT INTO profiles(id,name,avatar,color,is_owner,created_at,updated_at)"
        " VALUES ('mem','Member','M','sky',0,?,?)",
        (iso, iso),
    )
    th = hash_token(token)
    conn.execute(
        "INSERT INTO sessions(token_hash,profile_id,pin_verified_at,created_at,last_seen_at) VALUES (?,?,?,?,?)",
        (th, "own", owner_pin_verified, iso, iso),
    )
    mh = hash_token("member-tok")
    conn.execute(
        "INSERT INTO sessions(token_hash,profile_id,created_at,last_seen_at) VALUES (?,?,?,?)",
        (mh, "mem", iso, iso),
    )
    conn.close()
    return th, "tok", "member-tok"


def store(db: Path, now: FakeNow, **kw: float) -> SessionStore:
    return SessionStore(db, now=now, **kw)  # type: ignore[arg-type]


def test_hash_token_is_sha256_hex() -> None:
    assert hash_token("a") == "ca978112ca1bbdcafac231b39a23dc4da786eff8147c4e72b9807785afee48bb"


def test_load_session_joins_profile_without_pin_hash(db: Path) -> None:
    th, _, _ = seed(db, owner_pin_verified=clock.to_iso(T0))
    conn = connect(db)
    view = load_session(conn, th)
    assert view is not None and view.profile is not None
    assert view.profile.is_owner and view.profile.has_pin and view.profile.name == "Owner"
    assert not hasattr(view.profile, "pin_hash")
    assert load_session(conn, "nope") is None
    conn.close()


def test_memo_hit_does_no_db_access_and_expires(db: Path, counted: tuple) -> None:  # type: ignore[type-arg]
    factory, statements = counted
    seed(db, owner_pin_verified=clock.to_iso(T0))
    now = FakeNow()
    s = store(db, now)
    assert s.resolve("tok", factory) is not None
    first = len(statements)
    assert first > 0
    now.advance(defaults.SESSION_MEMO_TTL_S - 1)
    assert s.resolve("tok", factory) is not None
    assert len(statements) == first  # memo hit: no DB
    now.advance(2)
    assert s.resolve("tok", factory) is not None
    assert len(statements) > first  # expired: reloaded


def test_unknown_token_returns_none(db: Path, counted: tuple) -> None:  # type: ignore[type-arg]
    factory, _ = counted
    seed(db, owner_pin_verified=None)
    assert store(db, FakeNow()).resolve("zzz", factory) is None


def test_invalidate_and_invalidate_profile_force_reload(db: Path, counted: tuple) -> None:  # type: ignore[type-arg]
    factory, statements = counted
    th, _, _ = seed(db, owner_pin_verified=clock.to_iso(T0))
    s = store(db, FakeNow())
    s.resolve("tok", factory)
    s.resolve("member-tok", factory)
    n = len(statements)
    s.invalidate(th)
    s.resolve("tok", factory)
    assert len(statements) > n
    n = len(statements)
    s.resolve("member-tok", factory)
    assert len(statements) == n  # untouched by invalidating the owner token
    s.invalidate_profile("own")
    s.resolve("tok", factory)
    assert len(statements) > n
    n = len(statements)
    s.invalidate_profile("mem")
    s.resolve("member-tok", factory)
    assert len(statements) > n


def test_activity_in_memory_and_flush_is_one_transaction_no_update_in_resolve(
    db: Path, counted: tuple
) -> None:  # type: ignore[type-arg]
    factory, statements = counted
    th, _, _ = seed(db, owner_pin_verified=clock.to_iso(T0))
    mh = hash_token("member-tok")
    now = FakeNow()
    s = store(db, now)
    s.resolve("tok", factory)
    now.advance(120)
    s.resolve("tok", factory)
    s.resolve("member-tok", factory)
    assert not [q for q in statements if q.lstrip().upper().startswith("UPDATE")]
    statements.clear()
    s.flush()
    verify = connect(db)
    rows = dict(verify.execute("SELECT token_hash, last_seen_at FROM sessions").fetchall())
    verify.close()
    assert rows[th] == clock.to_iso(T0 + timedelta(seconds=120))
    assert rows[mh] == clock.to_iso(T0 + timedelta(seconds=120))


def test_flush_activity_single_transaction(db: Path) -> None:
    seed(db, owner_pin_verified=None)
    statements: list[str] = []
    conn = connect(db)
    conn.set_trace_callback(statements.append)
    flush_activity(
        conn,
        {hash_token("tok"): "2026-03-02T00:00:00.000Z", hash_token("member-tok"): "2026-03-02T00:00:01.000Z"},
    )
    conn.close()
    assert sum(q.upper().startswith("BEGIN") for q in statements) == 1
    assert sum(q.upper().startswith("COMMIT") for q in statements) == 1


def view_for(profile: ProfileRow | None, verified: str | None, last_seen: str) -> SessionView:
    return SessionView("h", profile, verified, last_seen)


def profile(owner: bool) -> ProfileRow:
    return ProfileRow("p", "n", "a", "forest", owner, owner, "en", "t", "t")


def test_is_unlocked_member_always_true(db: Path) -> None:
    s = store(db, FakeNow())
    assert s.is_unlocked(view_for(profile(False), None, clock.to_iso(T0)))


def test_is_unlocked_owner_false_without_verification(db: Path) -> None:
    s = store(db, FakeNow())
    assert not s.is_unlocked(view_for(profile(True), None, clock.to_iso(T0)))


def test_owner_unlocked_within_idle_then_locked_after(db: Path, counted: tuple) -> None:  # type: ignore[type-arg]
    factory, _ = counted
    seed(db, owner_pin_verified=clock.to_iso(T0))
    now = FakeNow()
    s = store(db, now)
    v = s.resolve("tok", factory)
    assert v is not None and s.is_unlocked(v)
    now.advance(defaults.OWNER_PIN_IDLE_S - 60)
    v = s.resolve("tok", factory)
    assert v is not None and s.is_unlocked(v)  # activity extends the window
    now.advance(defaults.OWNER_PIN_IDLE_S + 60)
    v = s.resolve("tok", factory)
    assert v is not None and not s.is_unlocked(v)
    now.advance(5)
    v = s.resolve("tok", factory)
    assert v is not None and not s.is_unlocked(v)  # a rejected request must not re-open the session


def test_activity_after_restart_comes_from_last_seen_at(db: Path, counted: tuple) -> None:  # type: ignore[type-arg]
    factory, _ = counted
    seed(db, owner_pin_verified=clock.to_iso(T0))
    now = FakeNow()
    now.advance(defaults.OWNER_PIN_IDLE_S - 100)  # fresh store, nothing in memory
    v = store(db, now).resolve("tok", factory)
    assert v is not None and v.last_seen_at == clock.to_iso(T0)
    assert store(db, now).is_unlocked(v)
    now.advance(200)
    v2 = store(db, now).resolve("tok", factory)
    assert v2 is not None and not store(db, now).is_unlocked(v2)


def test_flusher_thread_flushes_and_stops(db: Path) -> None:
    seed(db, owner_pin_verified=None)
    th = hash_token("member-tok")
    now = FakeNow()
    s = SessionStore(db, now=now, flush_every_s=0.05)
    conn = connect(db)
    s.resolve("member-tok", lambda: conn)
    now.advance(30)
    s.resolve("member-tok", lambda: conn)
    conn.close()
    t = s.start_flusher()
    assert isinstance(t, threading.Thread)
    for _ in range(100):
        c = connect(db)
        got = c.execute("SELECT last_seen_at FROM sessions WHERE token_hash=?", (th,)).fetchone()[0]
        c.close()
        if got == clock.to_iso(T0 + timedelta(seconds=30)):
            break
        threading.Event().wait(0.05)
    s.stop()
    assert got == clock.to_iso(T0 + timedelta(seconds=30))


def _set_pin_verified(db: Path, iso: str) -> None:
    c = connect(db)
    c.execute("UPDATE sessions SET pin_verified_at = ? WHERE token_hash = ?", (iso, hash_token("tok")))
    c.close()


def test_idle_owner_can_unlock_again_after_pin_reentry(db: Path, counted: tuple) -> None:  # type: ignore[type-arg]
    factory, _ = counted
    th, _, _ = seed(db, owner_pin_verified=clock.to_iso(T0))
    now = FakeNow()
    s = store(db, now)
    v = s.resolve("tok", factory)
    assert v is not None and s.is_unlocked(v)
    now.advance(defaults.OWNER_PIN_IDLE_S + 60)
    v = s.resolve("tok", factory)
    assert v is not None and not s.is_unlocked(v)
    _set_pin_verified(db, clock.to_iso(now.t))  # what E5 does; no last_seen_at write
    s.invalidate(th)
    v = s.resolve("tok", factory)
    assert v is not None and s.is_unlocked(v)
    assert clock.from_iso(v.last_seen_at) >= now.t  # the overlaid activity is never older than the PIN entry
    now.advance(30)
    v = s.resolve("tok", factory)
    assert v is not None and s.is_unlocked(v)  # and activity was recorded, so it stays unlocked


def test_stale_pin_verification_still_locks(db: Path, counted: tuple) -> None:  # type: ignore[type-arg]
    factory, _ = counted
    seed(db, owner_pin_verified=clock.to_iso(T0))
    now = FakeNow()
    now.advance(defaults.OWNER_PIN_IDLE_S + 60)
    v = store(db, now).resolve("tok", factory)
    assert v is not None and not store(db, now).is_unlocked(v)


def test_default_clock_follows_clock_now(db: Path, counted: tuple, monkeypatch: pytest.MonkeyPatch) -> None:  # type: ignore[type-arg]
    factory, _ = counted
    seed(db, owner_pin_verified=clock.to_iso(T0))
    fake = FakeNow()
    monkeypatch.setattr(clock, "now", fake)
    s = SessionStore(db)  # no explicit now
    v = s.resolve("tok", factory)
    assert v is not None and s.is_unlocked(v)
    fake.advance(defaults.OWNER_PIN_IDLE_S + 60)
    v = s.resolve("tok", factory)
    assert v is not None and not s.is_unlocked(v)
