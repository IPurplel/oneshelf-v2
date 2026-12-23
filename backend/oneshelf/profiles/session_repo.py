"""Sessions: SQL + the in-memory SessionStore (CONTRACT FILE; ARCHITECTURE 4.2).

No read path writes: activity is kept in memory and flushed by one background transaction (HDD, P-7).
"""

from __future__ import annotations

import hashlib
import logging
import sqlite3
import threading
from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace
from datetime import datetime
from pathlib import Path
from typing import Any

from oneshelf.core import clock
from oneshelf.db.connection import connect, transaction
from oneshelf.profiles.models import ProfileRow, SessionView
from oneshelf.settings import defaults

log = logging.getLogger("oneshelf.sessions")

_SESSION_SQL = (
    "SELECT s.token_hash, s.pin_verified_at, s.last_seen_at,"
    " p.id AS p_id, p.name AS p_name, p.avatar AS p_avatar, p.color AS p_color, p.is_owner AS p_is_owner,"
    " (p.pin_hash IS NOT NULL) AS p_has_pin, p.ui_language AS p_ui_language,"
    " p.created_at AS p_created_at, p.updated_at AS p_updated_at, p.username AS p_username,"
    " (p.password_hash IS NOT NULL) AS p_has_password, p.password_temp AS p_password_temp,"
    " p.can_add_people AS p_can_add_people, p.created_by AS p_created_by,"
    " p.self_created AS p_self_created"
    " FROM sessions s LEFT JOIN profiles p ON p.id = s.profile_id"
    # a suspended account, and the people it added, are signed out for as long as it lasts (4.7)
    " AND NOT EXISTS (SELECT 1 FROM account_limits l WHERE l.profile_id = COALESCE(p.created_by, p.id)"
    " AND l.suspended = 1) WHERE s.token_hash = ?"
)


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def load_session(conn: Any, token_hash: str) -> SessionView | None:
    row = conn.execute(_SESSION_SQL, (token_hash,)).fetchone()
    if row is None:
        return None
    profile = None
    if row["p_id"] is not None:
        profile = ProfileRow(
            id=row["p_id"],
            name=row["p_name"],
            avatar=row["p_avatar"],
            color=row["p_color"],
            is_owner=bool(row["p_is_owner"]),
            has_pin=bool(row["p_has_pin"]),
            ui_language=row["p_ui_language"],
            created_at=row["p_created_at"],
            updated_at=row["p_updated_at"],
            username=row["p_username"],
            has_password=bool(row["p_has_password"]),
            password_temp=bool(row["p_password_temp"]),
            can_add_people=bool(row["p_can_add_people"]),
            created_by=row["p_created_by"],
            self_created=bool(row["p_self_created"]),
        )
    return SessionView(row["token_hash"], profile, row["pin_verified_at"], row["last_seen_at"])


def count_profiles(conn: Any) -> int:
    return int(conn.execute("SELECT count(*) FROM profiles").fetchone()[0])


def flush_activity(conn: Any, touches: Mapping[str, str]) -> None:
    """UPDATE sessions SET last_seen_at for many rows, ONE transaction."""
    if not touches:
        return
    with transaction(conn):
        conn.executemany(
            "UPDATE sessions SET last_seen_at = ? WHERE token_hash = ? AND last_seen_at < ?",
            [(iso, th, iso) for th, iso in touches.items()],
        )


def _last_activity(view: SessionView) -> datetime:
    """Latest of last_seen_at and pin_verified_at: entering the PIN counts as activity (M1)."""
    seen = clock.from_iso(view.last_seen_at)
    if view.pin_verified_at is None:
        return seen
    return max(seen, clock.from_iso(view.pin_verified_at))


@dataclass
class _Memo:
    view: SessionView
    loaded_at: datetime


class SessionStore:
    def __init__(
        self,
        db_path: Path,
        *,
        now: Callable[[], datetime] | None = None,
        memo_ttl_s: float = defaults.SESSION_MEMO_TTL_S,
        flush_every_s: float = defaults.SESSION_TOUCH_INTERVAL_S,
    ) -> None:
        self._db_path = db_path
        self._now: Callable[[], datetime] = now or (lambda: clock.now())  # late-bound: tests patch clock.now
        self._ttl = memo_ttl_s
        self._flush_every = flush_every_s
        self._lock = threading.Lock()
        self._memo: dict[str, _Memo] = {}
        self._activity: dict[str, datetime] = {}
        self._dirty: dict[str, datetime] = {}
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    # ---- resolution ------------------------------------------------------------------------
    def resolve(self, token: str, conn_factory: Callable[[], Any]) -> SessionView | None:
        """Memo hit (age <= ttl) -> no DB. The returned view's last_seen_at is the activity BEFORE this request;
        this request's activity is recorded only while the session is unlocked, so a request rejected as locked
        can never re-open an idle owner session."""
        th = hash_token(token)
        now = self._now()
        with self._lock:
            memo = self._memo.get(th)
            if memo is not None and (now - memo.loaded_at).total_seconds() <= self._ttl:
                view = memo.view
            else:
                view = None
        if view is None:
            view = load_session(conn_factory(), th)  # the caller owns (and closes) the connection
            if view is None:
                with self._lock:
                    self._memo.pop(th, None)
                return None
            with self._lock:
                self._memo[th] = _Memo(view, now)
        with self._lock:
            prev = self._activity.get(th)
            db_seen = _last_activity(view)
            last = db_seen if prev is None or db_seen > prev else prev
            out = replace(view, last_seen_at=clock.to_iso(last))
            if self._unlocked(out, now):
                self._activity[th] = now
                self._dirty[th] = now
        return out

    def _unlocked(self, view: SessionView, now: datetime) -> bool:
        if view.profile is None or not view.profile.has_pin:
            return True
        if view.pin_verified_at is None:
            return False
        idle = (now - _last_activity(view)).total_seconds()
        return idle <= defaults.OWNER_PIN_IDLE_S

    def is_unlocked(self, view: SessionView) -> bool:
        """Member -> True; owner -> PIN verified AND within OWNER_PIN_IDLE_S of its last activity. Pure."""
        return self._unlocked(view, self._now())

    def is_password_fresh(self, view: SessionView) -> bool:
        """The person typed their password on this browser within PEOPLE_VERIFY_S. Not extended by activity: a child
        reading on a parent's session must not keep it open."""
        if view.pin_verified_at is None:
            return False
        age = (self._now() - clock.from_iso(view.pin_verified_at)).total_seconds()
        return age <= defaults.PEOPLE_VERIFY_S

    def activity(self) -> dict[str, str]:
        """token hash -> last request, as far as this process has seen (the database follows within minutes)."""
        with self._lock:
            return {th: clock.to_iso(at) for th, at in self._activity.items()}

    # ---- invalidation ----------------------------------------------------------------------
    def invalidate(self, token_hash: str) -> None:
        with self._lock:
            self._memo.pop(token_hash, None)

    def invalidate_all(self) -> None:
        with self._lock:
            self._memo.clear()

    def invalidate_profile(self, profile_id: str) -> None:
        with self._lock:
            for th in [
                k for k, m in self._memo.items() if m.view.profile and m.view.profile.id == profile_id
            ]:
                del self._memo[th]

    # ---- background flush ------------------------------------------------------------------
    def flush(self) -> None:
        with self._lock:
            touches = {th: clock.to_iso(t) for th, t in self._dirty.items()}
            self._dirty = {}
        if not touches:
            return
        conn: sqlite3.Connection | None = None
        try:
            conn = connect(self._db_path)
            flush_activity(conn, touches)
        except sqlite3.Error:
            log.warning("session activity flush failed; will retry", exc_info=True)
            with self._lock:  # put them back so the next flush retries
                for th, iso in touches.items():
                    self._dirty.setdefault(th, clock.from_iso(iso))
        finally:
            if conn is not None:
                conn.close()

    def start_flusher(self) -> threading.Thread:
        def loop() -> None:
            while not self._stop.wait(self._flush_every):
                self.flush()

        self._thread = threading.Thread(target=loop, name="session-flusher", daemon=True)
        self._thread.start()
        return self._thread

    def stop(self) -> None:
        """Stop the flusher thread and flush what is left (shutdown)."""
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=5)
        self.flush()
