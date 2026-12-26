"""Progress SQL (per-profile table: every query filters by profile_id). Writes happen only in the service's
single ``BEGIN IMMEDIATE`` transaction; nothing here is on a read path of the reader (P-7)."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from oneshelf.library.catalog_read import rating_sql
from oneshelf.library.shelf_repo import hidden_sources_sql

_COLS = "unit_id, work_id, state, locator_json, fraction, revision, client_id, client_label, updated_at"


def unit_work(conn: Any, unit_id: str) -> str | None:
    r = conn.execute(
        "SELECT t.work_id FROM units u JOIN tracks t ON t.id = u.track_id WHERE u.id = ?", (unit_id,)
    ).fetchone()
    return None if r is None else str(r["work_id"])


def unit_source(conn: Any, unit_id: str) -> str | None:
    r = conn.execute(
        "SELECT t.source_id FROM units u JOIN tracks t ON t.id = u.track_id WHERE u.id = ?", (unit_id,)
    ).fetchone()
    return None if r is None else str(r["source_id"])


def work_exists(conn: Any, work_id: str) -> bool:
    return conn.execute("SELECT 1 FROM works WHERE id = ?", (work_id,)).fetchone() is not None


def get_row(conn: Any, profile_id: str, unit_id: str) -> Any | None:
    return conn.execute(
        f"SELECT {_COLS} FROM reading_state WHERE profile_id = ? AND unit_id = ?",  # noqa: S608
        (profile_id, unit_id),
    ).fetchone()


def insert_new(
    conn: Any,
    profile_id: str,
    unit_id: str,
    work_id: str,
    *,
    state: str,
    locator_json: str | None,
    fraction: float | None,
    client_id: str | None,
    client_label: str | None,
    updated_at: str,
) -> bool:
    """Revision 1. False when a row already exists (someone else wrote first)."""
    cur = conn.execute(
        "INSERT INTO reading_state(profile_id, unit_id, work_id, state, locator_json, fraction, revision,"
        " client_id, client_label, updated_at) VALUES (?,?,?,?,?,?,1,?,?,?) ON CONFLICT DO NOTHING",
        (profile_id, unit_id, work_id, state, locator_json, fraction, client_id, client_label, updated_at),
    )
    return bool(cur.rowcount == 1)


def update_cas(
    conn: Any,
    profile_id: str,
    unit_id: str,
    base_revision: int,
    *,
    state: str,
    locator_json: str | None,
    fraction: float | None,
    client_id: str | None,
    client_label: str | None,
    updated_at: str,
) -> bool:
    cur = conn.execute(
        "UPDATE reading_state SET state=?, locator_json=?, fraction=?, revision=revision+1, client_id=?,"
        " client_label=?, updated_at=? WHERE profile_id=? AND unit_id=? AND revision=?",
        (
            state,
            locator_json,
            fraction,
            client_id,
            client_label,
            updated_at,
            profile_id,
            unit_id,
            base_revision,
        ),
    )
    return bool(cur.rowcount == 1)


def work_rows(conn: Any, profile_id: str, work_id: str) -> list[Any]:
    return list(
        conn.execute(
            "SELECT unit_id, state, fraction, updated_at FROM reading_state"
            " WHERE profile_id = ? AND work_id = ? ORDER BY updated_at DESC, unit_id",
            (profile_id, work_id),
        ).fetchall()
    )


def continue_rows(
    conn: Any, profile_id: str, allowed: frozenset[str] | None, hidden: frozenset[str] = frozenset()
) -> list[Any]:
    """The latest non-unread row per work, newest first, minus completed shelf entries, filtered works and works
    of sources hidden from the profile (O-8). Units on a hidden source do not count as the latest one, so a work
    read on two sources continues on the visible one."""
    cond, params = rating_sql(allowed, "w")
    on_visible, on_visible_args = "1=1", list[str]()
    if hidden:
        marks = ",".join("?" for _ in hidden)
        on_visible = (
            "NOT EXISTS (SELECT 1 FROM units hu JOIN tracks ht ON ht.id = hu.track_id"  # noqa: S608  (bound ids)
            f" WHERE hu.id = x.unit_id AND ht.source_id IN ({marks}))"
        )
        on_visible_args = sorted(hidden)
    visible, visible_args = hidden_sources_sql(hidden, "w")
    # One index seek per work (reading_state_work is in exactly this order) rather than a window over every row the
    # profile has. CROSS JOIN keeps SQLite from turning the loop around.
    return list(
        conn.execute(
            "SELECT rs.unit_id, rs.work_id, rs.state, rs.fraction, rs.updated_at,"  # noqa: S608
            " w.title AS w_title, w.content_type, w.creator,"
            " u.track_id, u.title AS u_title, u.number AS u_number, t.source_id, t.cover_url"
            " FROM (SELECT DISTINCT work_id FROM reading_state WHERE profile_id = ?) d"
            " CROSS JOIN reading_state rs ON rs.profile_id = ? AND rs.unit_id ="
            "  (SELECT x.unit_id FROM reading_state x INDEXED BY reading_state_work"
            f"   WHERE x.profile_id = ? AND x.work_id = d.work_id AND x.state != 'unread' AND {on_visible}"
            "   ORDER BY x.updated_at DESC, x.unit_id LIMIT 1)"
            " JOIN works w ON w.id = rs.work_id"
            " JOIN units u ON u.id = rs.unit_id"
            " JOIN tracks t ON t.id = u.track_id"
            " LEFT JOIN shelf_entries se ON se.profile_id = ? AND se.work_id = rs.work_id"
            f" WHERE se.completed_at IS NULL AND {cond} AND {visible}"
            " ORDER BY rs.updated_at DESC, rs.unit_id",
            [profile_id, profile_id, profile_id, *on_visible_args, profile_id, *params, *visible_args],
        ).fetchall()
    )


def profile_ids(conn: Any) -> list[str]:
    return [r["id"] for r in conn.execute("SELECT id FROM profiles ORDER BY created_at, id").fetchall()]


def warm_targets(conn: Any, profile_id: str, limit: int) -> Sequence[Any]:
    """(unit_id, locator_json, track source/quality hint) of the profile's newest continue targets."""
    return conn.execute(
        "SELECT rs.unit_id, rs.locator_json FROM"
        " (SELECT *, ROW_NUMBER() OVER (PARTITION BY work_id ORDER BY updated_at DESC, unit_id) AS rn"
        "  FROM reading_state WHERE profile_id = ? AND state != 'unread') rs"
        " WHERE rs.rn = 1 ORDER BY rs.updated_at DESC LIMIT ?",
        (profile_id, limit),
    ).fetchall()
