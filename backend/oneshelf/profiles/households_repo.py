"""Household, invite and household-session SQL (ARCHITECTURE 4.6). The only reader/writer of ``password_hash``.

No function here commits: callers wrap writes in ``with transaction(conn):``.
"""

from __future__ import annotations

import sqlite3
from typing import Any

from oneshelf.core import clock
from oneshelf.core.ids import new_id
from oneshelf.core.text import normalize_key
from oneshelf.profiles.models import HouseholdRow, InviteRow

_COLS = "id, name, is_admin, (password_hash IS NOT NULL) AS has_password, created_at"


def _row(r: sqlite3.Row | None) -> HouseholdRow | None:
    if r is None:
        return None
    return HouseholdRow(r["id"], r["name"], bool(r["is_admin"]), bool(r["has_password"]), r["created_at"])


def get(conn: Any, household_id: str) -> HouseholdRow | None:
    return _row(conn.execute(f"SELECT {_COLS} FROM households WHERE id = ?", (household_id,)).fetchone())  # noqa: S608


def get_admin(conn: Any) -> HouseholdRow | None:
    return _row(conn.execute(f"SELECT {_COLS} FROM households WHERE is_admin = 1").fetchone())  # noqa: S608


def list_all(conn: Any) -> list[HouseholdRow]:
    rows = conn.execute(f"SELECT {_COLS} FROM households ORDER BY is_admin DESC, created_at, id").fetchall()  # noqa: S608
    return [h for h in map(_row, rows) if h is not None]


def open_household(conn: Any) -> HouseholdRow | None:
    """The household a device belongs to without signing in: the admin's, while it is the only one and has no
    password. The second condition alone would be enough (an invite needs the password first); both are checked."""
    rows = conn.execute(f"SELECT {_COLS} FROM households LIMIT 2").fetchall()  # noqa: S608
    only = _row(rows[0]) if len(rows) == 1 else None
    return only if only is not None and only.is_admin and not only.has_password else None


def credentials(conn: Any, name: str) -> tuple[str, str] | None:
    """(household id, password hash) for a sign-in name; None when there is no such household or no password yet."""
    r = conn.execute(
        "SELECT id, password_hash FROM households WHERE name_key = ? AND password_hash IS NOT NULL",
        (normalize_key(name),),
    ).fetchone()
    return None if r is None else (r["id"], r["password_hash"])


def insert(conn: Any, *, name: str, is_admin: bool, password_hash: str | None) -> HouseholdRow:
    """IntegrityError on a taken name is mapped to HOUSEHOLD_NAME_TAKEN by the service."""
    hid, now = new_id(), clock.now_iso()
    conn.execute(
        "INSERT INTO households(id, name, name_key, is_admin, password_hash, created_at, updated_at)"
        " VALUES (?,?,?,?,?,?,?)",
        (hid, name, normalize_key(name), 1 if is_admin else 0, password_hash, now, now),
    )
    return HouseholdRow(hid, name, is_admin, password_hash is not None, now)


def set_name(conn: Any, household_id: str, name: str) -> None:
    conn.execute(
        "UPDATE households SET name = ?, name_key = ?, updated_at = ? WHERE id = ?",
        (name, normalize_key(name), clock.now_iso(), household_id),
    )


def set_password_hash(conn: Any, household_id: str, password_hash: str) -> None:
    conn.execute(
        "UPDATE households SET password_hash = ?, updated_at = ? WHERE id = ?",
        (password_hash, clock.now_iso(), household_id),
    )


def set_password_rehash(conn: Any, household_id: str, old: str, new: str) -> None:
    """Same password, newer scrypt cost; never overwrites a password changed meanwhile."""
    conn.execute(
        "UPDATE households SET password_hash = ? WHERE id = ? AND password_hash = ?", (new, household_id, old)
    )


def delete(conn: Any, household_id: str) -> None:
    """Cascades its profiles (and through them every per-profile row), sessions and invites."""
    conn.execute("DELETE FROM households WHERE id = ? AND is_admin = 0", (household_id,))


def delete_sessions(conn: Any, household_id: str, *, except_token_hash: str | None = None) -> None:
    conn.execute(
        "DELETE FROM sessions WHERE household_id = ? AND (? IS NULL OR token_hash <> ?)",
        (household_id, except_token_hash, except_token_hash),
    )


# ---- invites ------------------------------------------------------------------------------------
_INVITE = "id, kind, household_id, created_at, expires_at"


def _invite(r: sqlite3.Row) -> InviteRow:
    return InviteRow(r["id"], r["kind"], r["household_id"], r["created_at"], r["expires_at"])


def insert_invite(
    conn: Any, *, code_hash: str, kind: str, household_id: str | None, expires_at: str
) -> InviteRow:
    row = InviteRow(new_id(), kind, household_id, clock.now_iso(), expires_at)
    conn.execute(
        "INSERT INTO household_invites(id, code_hash, kind, household_id, created_at, expires_at)"
        " VALUES (?,?,?,?,?,?)",
        (row.id, code_hash, kind, household_id, row.created_at, expires_at),
    )
    return row


def find_invite(conn: Any, code_hash: str, now: str) -> InviteRow | None:
    r = conn.execute(
        f"SELECT {_INVITE} FROM household_invites WHERE code_hash = ? AND expires_at > ?",  # noqa: S608
        (code_hash, now),
    ).fetchone()
    return None if r is None else _invite(r)


def list_invites(conn: Any, now: str) -> list[InviteRow]:
    rows = conn.execute(
        f"SELECT {_INVITE} FROM household_invites WHERE expires_at > ? ORDER BY created_at, id",  # noqa: S608
        (now,),
    ).fetchall()
    return [_invite(r) for r in rows]


def delete_invite(conn: Any, invite_id: str) -> bool:
    return bool(conn.execute("DELETE FROM household_invites WHERE id = ?", (invite_id,)).rowcount)


def delete_expired_invites(conn: Any, now: str) -> None:
    conn.execute("DELETE FROM household_invites WHERE expires_at <= ?", (now,))


def delete_resets(conn: Any, household_id: str) -> None:
    conn.execute("DELETE FROM household_invites WHERE kind = 'reset' AND household_id = ?", (household_id,))


def active_job_ids(conn: Any, household_id: str) -> list[str]:
    rows = conn.execute(
        "SELECT id FROM file_jobs WHERE household_id = ? AND kind = 'download'"
        " AND state IN ('queued','running','waiting')",
        (household_id,),
    ).fetchall()
    return [r["id"] for r in rows]
