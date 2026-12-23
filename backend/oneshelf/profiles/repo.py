"""Profile and session SQL. The only reader/writer of profiles.pin_hash after setup (ARCHITECTURE 4.4).

No function here commits: callers wrap writes in ``with transaction(conn):`` (one user action = one commit).
Per-profile data (``profile_settings``) is always filtered by ``profile_id``.
"""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Mapping
from typing import Any

from oneshelf.core import clock
from oneshelf.core.ids import new_id
from oneshelf.profiles.models import ProfileRow

_COLS = (
    "id, name, avatar, color, is_owner, is_manager, household_id, (pin_hash IS NOT NULL) AS has_pin, ui_language,"
    " created_at, updated_at"
)
_UPDATABLE = frozenset({"name", "avatar", "color", "ui_language"})


def _row(r: sqlite3.Row) -> ProfileRow:
    return ProfileRow(
        id=r["id"],
        name=r["name"],
        avatar=r["avatar"],
        color=r["color"],
        is_owner=bool(r["is_owner"]),
        has_pin=bool(r["has_pin"]),
        ui_language=r["ui_language"],
        created_at=r["created_at"],
        updated_at=r["updated_at"],
        is_manager=bool(r["is_manager"]),
        household_id=r["household_id"],
    )


def list_profiles(conn: Any) -> list[ProfileRow]:
    """Every profile of every household: background upkeep only, never a request (use ``list_household``)."""
    rows = conn.execute(f"SELECT {_COLS} FROM profiles ORDER BY is_owner DESC, created_at, id").fetchall()  # noqa: S608
    return [_row(r) for r in rows]


def list_household(conn: Any, household_id: str) -> list[ProfileRow]:
    rows = conn.execute(
        f"SELECT {_COLS} FROM profiles WHERE household_id = ? ORDER BY is_manager DESC, created_at, id",  # noqa: S608
        (household_id,),
    ).fetchall()
    return [_row(r) for r in rows]


def count_household(conn: Any, household_id: str) -> int:
    r = conn.execute("SELECT count(*) FROM profiles WHERE household_id = ?", (household_id,)).fetchone()
    return int(r[0])


def get_in_household(conn: Any, household_id: str, profile_id: str) -> ProfileRow | None:
    """None for a profile of another household too: to a request it does not exist (P-1)."""
    r = conn.execute(
        f"SELECT {_COLS} FROM profiles WHERE id = ? AND household_id = ?",  # noqa: S608
        (profile_id, household_id),
    ).fetchone()
    return None if r is None else _row(r)


def get_manager(conn: Any, household_id: str) -> ProfileRow | None:
    r = conn.execute(
        f"SELECT {_COLS} FROM profiles WHERE household_id = ? AND is_manager = 1",  # noqa: S608
        (household_id,),
    ).fetchone()
    return None if r is None else _row(r)


def get_profile(conn: Any, profile_id: str) -> ProfileRow | None:
    r = conn.execute(f"SELECT {_COLS} FROM profiles WHERE id = ?", (profile_id,)).fetchone()  # noqa: S608
    return None if r is None else _row(r)


def get_owner_id(conn: Any) -> str | None:
    r = conn.execute("SELECT id FROM profiles WHERE is_owner = 1").fetchone()
    return None if r is None else str(r["id"])


def insert_profile(
    conn: Any,
    *,
    name: str,
    avatar: str,
    color: str,
    ui_language: str,
    household_id: str,
    is_owner: bool = False,
    is_manager: bool = False,
    pin_hash: str | None = None,
) -> ProfileRow:
    """IntegrityError on a duplicate name (case-insensitive) is mapped to PROFILE_NAME_TAKEN by the service."""
    pid = new_id()
    now = clock.now_iso()
    conn.execute(
        "INSERT INTO profiles(id, name, avatar, color, is_owner, is_manager, household_id, ui_language, pin_hash,"
        " created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
        (
            pid,
            name,
            avatar,
            color,
            1 if is_owner else 0,
            1 if is_manager else 0,
            household_id,
            ui_language,
            pin_hash,
            now,
            now,
        ),
    )
    row = get_profile(conn, pid)
    if row is None:
        raise LookupError(pid)
    return row


def update_profile(conn: Any, profile_id: str, **fields: Any) -> ProfileRow:
    """Only name/avatar/color/ui_language; never pin_hash, is_owner, is_manager or household_id."""
    unknown = set(fields) - _UPDATABLE
    if unknown:
        raise ValueError(f"cannot update {sorted(unknown)}")
    if fields:
        sets = ", ".join(f"{k} = ?" for k in fields)
        conn.execute(
            f"UPDATE profiles SET {sets}, updated_at = ? WHERE id = ?",  # noqa: S608  (column names are whitelisted)
            (*fields.values(), clock.now_iso(), profile_id),
        )
    row = get_profile(conn, profile_id)
    if row is None:
        raise LookupError(profile_id)
    return row


def delete_profile(conn: Any, profile_id: str) -> None:
    """Cascades shelf, reading state and settings (FK); sessions keep existing with profile_id NULL."""
    conn.execute("DELETE FROM profiles WHERE id = ?", (profile_id,))


def get_pin_hash(conn: Any, profile_id: str) -> str | None:
    r = conn.execute("SELECT pin_hash FROM profiles WHERE id = ?", (profile_id,)).fetchone()
    return None if r is None else r["pin_hash"]


def set_pin_hash(conn: Any, profile_id: str, pin_hash: str) -> None:
    conn.execute(
        "UPDATE profiles SET pin_hash = ?, updated_at = ? WHERE id = ?",
        (pin_hash, clock.now_iso(), profile_id),
    )


# ---- sessions ---------------------------------------------------------------------------------
def create_session(
    conn: Any,
    token_hash: str,
    household_id: str,
    profile_id: str | None,
    client_label: str | None,
    pin_verified_at: str | None,
) -> None:
    now = clock.now_iso()
    conn.execute(
        "INSERT INTO sessions(token_hash, household_id, profile_id, client_label, pin_verified_at, created_at,"
        " last_seen_at) VALUES (?,?,?,?,?,?,?)",
        (token_hash, household_id, profile_id, client_label, pin_verified_at, now, now),
    )


def session_exists(conn: Any, token_hash: str) -> bool:
    return conn.execute("SELECT 1 FROM sessions WHERE token_hash = ?", (token_hash,)).fetchone() is not None


def set_session_profile(
    conn: Any, token_hash: str, profile_id: str | None, client_label: str | None, pin_verified_at: str | None
) -> None:
    """A None client_label keeps the stored label."""
    conn.execute(
        "UPDATE sessions SET profile_id = ?, client_label = COALESCE(?, client_label), pin_verified_at = ?"
        " WHERE token_hash = ?",
        (profile_id, client_label, pin_verified_at, token_hash),
    )


def delete_session(conn: Any, token_hash: str) -> None:
    conn.execute("DELETE FROM sessions WHERE token_hash = ?", (token_hash,))


def lock_owner_sessions(conn: Any, owner_id: str, *, except_token_hash: str | None) -> list[str]:
    """pin_verified_at = NULL on every owner session (except one); returns the affected token hashes."""
    rows = conn.execute(
        "SELECT token_hash FROM sessions WHERE profile_id = ? AND (? IS NULL OR token_hash <> ?)",
        (owner_id, except_token_hash, except_token_hash),
    ).fetchall()
    hashes = [r["token_hash"] for r in rows]
    conn.execute(
        "UPDATE sessions SET pin_verified_at = NULL WHERE profile_id = ? AND (? IS NULL OR token_hash <> ?)",
        (owner_id, except_token_hash, except_token_hash),
    )
    return hashes


# ---- per-profile settings ---------------------------------------------------------------------
def get_settings(conn: Any, profile_id: str) -> dict[str, Any]:
    rows = conn.execute(
        "SELECT key, value_json FROM profile_settings WHERE profile_id = ?", (profile_id,)
    ).fetchall()
    return {r["key"]: json.loads(r["value_json"]) for r in rows}


def put_settings(conn: Any, profile_id: str, values: Mapping[str, Any]) -> None:
    now = clock.now_iso()
    conn.executemany(
        "INSERT INTO profile_settings(profile_id, key, value_json, updated_at) VALUES (?,?,?,?)"
        " ON CONFLICT(profile_id, key) DO UPDATE SET value_json = excluded.value_json,"
        " updated_at = excluded.updated_at",
        [(profile_id, k, json.dumps(v, ensure_ascii=False), now) for k, v in values.items()],
    )
