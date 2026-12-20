"""reading_history SQL and the ``history_enabled`` profile setting (docs/plan/phase-5.md 4.2, P5-4).

Every statement on the per-profile table names ``profile_id``. Writes do not commit; callers wrap them in
``with transaction(conn):`` (the recorder's flush is the only writer of rows besides the clear endpoints).
Clearing deletes ``reading_history`` rows only (INV-23).
"""

from __future__ import annotations

import json
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from typing import Any

from oneshelf.core import clock
from oneshelf.history.types import HistorySession
from oneshelf.library.catalog_read import cover_id_for
from oneshelf.settings import defaults

SETTING_KEY = "history_enabled"
_COLS = "id, profile_id, unit_id, work_id, started_at, ended_at, active_s, fraction_start, fraction_end, completed"


def _session(r: Any) -> HistorySession:
    return HistorySession(
        id=r["id"],
        profile_id=r["profile_id"],
        unit_id=r["unit_id"],
        work_id=r["work_id"],
        started_at=r["started_at"],
        ended_at=r["ended_at"],
        active_s=r["active_s"],
        fraction_start=r["fraction_start"],
        fraction_end=r["fraction_end"],
        completed=bool(r["completed"]),
    )


def upsert_sessions(conn: Any, sessions: Iterable[HistorySession]) -> None:
    """Insert or extend sessions. A session whose profile, work or unit no longer exists is skipped."""
    conn.executemany(
        "INSERT INTO reading_history(profile_id, id, unit_id, work_id, started_at, ended_at, active_s,"
        " fraction_start, fraction_end, completed)"
        " SELECT ?,?,?,?,?,?,?,?,?,? WHERE EXISTS (SELECT 1 FROM profiles WHERE id = ?)"
        " AND EXISTS (SELECT 1 FROM units WHERE id = ?) AND EXISTS (SELECT 1 FROM works WHERE id = ?)"
        " ON CONFLICT(profile_id, id) DO UPDATE SET ended_at = excluded.ended_at, active_s = excluded.active_s,"
        " fraction_end = excluded.fraction_end, completed = excluded.completed",
        [
            (
                s.profile_id,
                s.id,
                s.unit_id,
                s.work_id,
                s.started_at,
                s.ended_at,
                s.active_s,
                s.fraction_start,
                s.fraction_end,
                1 if s.completed else 0,
                s.profile_id,
                s.unit_id,
                s.work_id,
            )
            for s in sessions
        ],
    )


def page(
    conn: Any, profile_id: str, after: tuple[str, str] | None, limit: int, work_id: str | None = None
) -> list[HistorySession]:
    """Newest first, keyset on (started_at DESC, id ASC); ``after`` = the last (started_at, id) already served."""
    where = "profile_id = ?"
    args: list[Any] = [profile_id]
    if work_id is not None:
        where += " AND work_id = ?"
        args.append(work_id)
    if after is not None:
        where += " AND (started_at < ? OR (started_at = ? AND id > ?))"
        args += [after[0], after[0], after[1]]
    rows = conn.execute(
        f"SELECT {_COLS} FROM reading_history WHERE {where} ORDER BY started_at DESC, id ASC LIMIT ?",  # noqa: S608
        (*args, limit),
    ).fetchall()
    return [_session(r) for r in rows]


def since(conn: Any, profile_id: str, started_after: str | None) -> list[HistorySession]:
    """Every stored session of the profile that started at or after ``started_after`` (None = all), for stats."""
    if started_after is None:
        rows = conn.execute(
            f"SELECT {_COLS} FROM reading_history WHERE profile_id = ?",  # noqa: S608
            (profile_id,),
        ).fetchall()
    else:
        rows = conn.execute(
            f"SELECT {_COLS} FROM reading_history WHERE profile_id = ? AND started_at >= ?",  # noqa: S608
            (profile_id, started_after),
        ).fetchall()
    return [_session(r) for r in rows]


def get(conn: Any, profile_id: str, session_id: str) -> HistorySession | None:
    r = conn.execute(
        f"SELECT {_COLS} FROM reading_history WHERE profile_id = ? AND id = ?",  # noqa: S608
        (profile_id, session_id),
    ).fetchone()
    return None if r is None else _session(r)


def delete_all(conn: Any, profile_id: str) -> int:
    return int(conn.execute("DELETE FROM reading_history WHERE profile_id = ?", (profile_id,)).rowcount)


def delete_by_work(conn: Any, profile_id: str, work_id: str) -> int:
    return int(
        conn.execute(
            "DELETE FROM reading_history WHERE profile_id = ? AND work_id = ?", (profile_id, work_id)
        ).rowcount
    )


def delete_by_id(conn: Any, profile_id: str, session_id: str) -> int:
    return int(
        conn.execute(
            "DELETE FROM reading_history WHERE profile_id = ? AND id = ?", (profile_id, session_id)
        ).rowcount
    )


# ---- the history_enabled setting (profile_settings) --------------------------------------------------------------------
def _enabled(value_json: str | None) -> bool:
    if value_json is None:
        return defaults.HISTORY_ENABLED_DEFAULT
    return bool(json.loads(value_json))


def history_enabled(conn: Any, profile_id: str) -> bool:
    r = conn.execute(
        "SELECT value_json FROM profile_settings WHERE profile_id = ? AND key = ?", (profile_id, SETTING_KEY)
    ).fetchone()
    return _enabled(None if r is None else r["value_json"])


def enabled_map(conn: Any, profile_ids: Sequence[str]) -> dict[str, bool]:
    """History on/off for several profiles in one read; a missing profile row simply has the default."""
    out = {pid: defaults.HISTORY_ENABLED_DEFAULT for pid in profile_ids}
    if not profile_ids:
        return out
    marks = ",".join("?" for _ in profile_ids)
    rows = conn.execute(
        f"SELECT profile_id, value_json FROM profile_settings WHERE key = ? AND profile_id IN ({marks})",  # noqa: S608
        (SETTING_KEY, *profile_ids),
    ).fetchall()
    for r in rows:
        out[r["profile_id"]] = _enabled(r["value_json"])
    return out


def existing_profiles(conn: Any, profile_ids: Sequence[str]) -> set[str]:
    if not profile_ids:
        return set()
    marks = ",".join("?" for _ in profile_ids)
    rows = conn.execute(f"SELECT id FROM profiles WHERE id IN ({marks})", tuple(profile_ids)).fetchall()  # noqa: S608
    return {r["id"] for r in rows}


def set_history_enabled(conn: Any, profile_id: str, enabled: bool) -> None:
    conn.execute(
        "INSERT INTO profile_settings(profile_id, key, value_json, updated_at) VALUES (?,?,?,?)"
        " ON CONFLICT(profile_id, key) DO UPDATE SET value_json = excluded.value_json,"
        " updated_at = excluded.updated_at",
        (profile_id, SETTING_KEY, json.dumps(enabled), clock.now_iso()),
    )


# ---- cards for entries (read only) -------------------------------------------------------------------------------------
@dataclass(frozen=True)
class WorkCard:
    id: str
    title: str
    content_type: str
    creator: str | None
    cover_id: str | None


@dataclass(frozen=True)
class UnitCard:
    id: str
    track_id: str
    title: str | None
    number: str | None


def work_cards(conn: Any, work_ids: Sequence[str]) -> dict[str, WorkCard]:
    if not work_ids:
        return {}
    marks = ",".join("?" for _ in work_ids)
    rows = conn.execute(
        "SELECT w.id, w.title, w.content_type, w.creator,"  # noqa: S608
        " (SELECT t.source_id FROM tracks t WHERE t.work_id = w.id AND t.cover_url IS NOT NULL"
        "  ORDER BY t.created_at, t.id LIMIT 1) AS cover_source,"
        " (SELECT t.cover_url FROM tracks t WHERE t.work_id = w.id AND t.cover_url IS NOT NULL"
        "  ORDER BY t.created_at, t.id LIMIT 1) AS cover_url"
        f" FROM works w WHERE w.id IN ({marks})",
        tuple(work_ids),
    ).fetchall()
    return {
        r["id"]: WorkCard(
            r["id"],
            r["title"],
            r["content_type"],
            r["creator"],
            cover_id_for(r["cover_source"], r["cover_url"]) if r["cover_url"] else None,
        )
        for r in rows
    }


def unit_cards(conn: Any, unit_ids: Sequence[str]) -> dict[str, UnitCard]:
    if not unit_ids:
        return {}
    marks = ",".join("?" for _ in unit_ids)
    rows = conn.execute(
        f"SELECT id, track_id, title, number FROM units WHERE id IN ({marks})",  # noqa: S608
        tuple(unit_ids),
    ).fetchall()
    return {r["id"]: UnitCard(r["id"], r["track_id"], r["title"], r["number"]) for r in rows}


__all__ = [
    "SETTING_KEY",
    "UnitCard",
    "WorkCard",
    "delete_all",
    "delete_by_id",
    "delete_by_work",
    "enabled_map",
    "existing_profiles",
    "get",
    "history_enabled",
    "page",
    "set_history_enabled",
    "since",
    "unit_cards",
    "upsert_sessions",
    "work_cards",
]
