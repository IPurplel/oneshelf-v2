"""Account and device SQL (ARCHITECTURE 4.6). The only reader/writer of ``profiles.password_hash``.

No function here commits: callers wrap writes in ``with transaction(conn):``.
"""

from __future__ import annotations

import json
from typing import Any

from oneshelf.core import clock
from oneshelf.profiles.models import ProfileRow
from oneshelf.profiles.repo import COLS, row_to_profile


def accounts_on(conn: Any) -> bool:
    """True once the owner has a password: from then on nobody is listed to a device they did not sign in on."""
    return (
        conn.execute("SELECT 1 FROM profiles WHERE is_owner = 1 AND password_hash IS NOT NULL").fetchone()
        is not None
    )


# ---- people making their own accounts -----------------------------------------------------------
_SETTINGS_KEY = "accounts"


def sign_up_open(conn: Any) -> bool:
    """The owner's switch. Open unless they closed it; an unreadable value counts as closed."""
    row = conn.execute("SELECT value_json FROM household_settings WHERE key = ?", (_SETTINGS_KEY,)).fetchone()
    if row is None:
        return True
    try:
        stored = json.loads(row["value_json"])
    except ValueError:
        return False
    return isinstance(stored, dict) and stored.get("sign_up_open") is True


def set_sign_up_open(conn: Any, value: bool) -> None:
    conn.execute(
        "INSERT INTO household_settings(key, value_json, updated_at) VALUES (?,?,?)"
        " ON CONFLICT(key) DO UPDATE SET value_json = excluded.value_json, updated_at = excluded.updated_at",
        (_SETTINGS_KEY, json.dumps({"sign_up_open": value}), clock.now_iso()),
    )


def count_self_created(conn: Any) -> int:
    return int(conn.execute("SELECT count(*) FROM profiles WHERE self_created = 1").fetchone()[0])


# ---- who may see and manage whom ----------------------------------------------------------------
def _scope(me: ProfileRow) -> tuple[str, tuple[str, ...]]:
    return ("created_by IS NULL", ()) if me.is_owner else ("created_by = ?", (me.id,))


def list_people(conn: Any, me: ProfileRow) -> list[ProfileRow]:
    """The people ``me`` added (the owner: also themselves, first). Never anyone added by someone else."""
    where, args = _scope(me)
    rows = conn.execute(
        f"SELECT {COLS} FROM profiles WHERE {where} ORDER BY is_owner DESC, created_at, id",  # noqa: S608
        args,
    ).fetchall()
    return [row_to_profile(r) for r in rows]


def count_people(conn: Any, me: ProfileRow) -> int:
    """The people ``me`` added, for their limit: nobody who made their own account."""
    where, args = _scope(me)
    where += " AND self_created = 0"
    return int(conn.execute(f"SELECT count(*) FROM profiles WHERE {where}", args).fetchone()[0])  # noqa: S608


def get_person(conn: Any, me: ProfileRow, profile_id: str) -> ProfileRow | None:
    """None for someone added by another person too: to this request they do not exist (P-1)."""
    where, args = _scope(me)
    r = conn.execute(
        f"SELECT {COLS} FROM profiles WHERE id = ? AND {where}",  # noqa: S608
        (profile_id, *args),
    ).fetchone()
    return None if r is None else row_to_profile(r)


# ---- credentials --------------------------------------------------------------------------------
def credentials(conn: Any, username_key: str) -> tuple[str, str] | None:
    """(profile id, password hash) for a sign-in name; None when nobody has it."""
    r = conn.execute(
        "SELECT id, password_hash FROM profiles WHERE username_key = ? AND password_hash IS NOT NULL",
        (username_key,),
    ).fetchone()
    return None if r is None else (r["id"], r["password_hash"])


def own_credentials(conn: Any, profile_id: str) -> tuple[str | None, str | None]:
    r = conn.execute(
        "SELECT username_key, password_hash FROM profiles WHERE id = ?", (profile_id,)
    ).fetchone()
    return (None, None) if r is None else (r["username_key"], r["password_hash"])


def set_username(conn: Any, profile_id: str, username: str, username_key: str) -> None:
    """IntegrityError on a taken name is mapped to USERNAME_TAKEN by the service."""
    conn.execute(
        "UPDATE profiles SET username = ?, username_key = ?, updated_at = ? WHERE id = ?",
        (username, username_key, clock.now_iso(), profile_id),
    )


def set_password_hash(conn: Any, profile_id: str, password_hash: str, *, temp: bool) -> None:
    conn.execute(
        "UPDATE profiles SET password_hash = ?, password_temp = ?, updated_at = ? WHERE id = ?",
        (password_hash, 1 if temp else 0, clock.now_iso(), profile_id),
    )


def set_password_rehash(conn: Any, profile_id: str, old: str, new: str) -> None:
    """Same password, newer scrypt cost; never overwrites a password changed meanwhile."""
    conn.execute(
        "UPDATE profiles SET password_hash = ? WHERE id = ? AND password_hash = ?", (new, profile_id, old)
    )


def set_can_add_people(conn: Any, profile_id: str, value: bool) -> None:
    conn.execute(
        "UPDATE profiles SET can_add_people = ?, updated_at = ? WHERE id = ?",
        (1 if value else 0, clock.now_iso(), profile_id),
    )


def set_created_by(conn: Any, profile_id: str, creator_id: str) -> None:
    conn.execute("UPDATE profiles SET created_by = ? WHERE id = ?", (creator_id, profile_id))


# ---- devices ------------------------------------------------------------------------------------
def list_device(conn: Any, token_hash: str) -> list[ProfileRow]:
    """The accounts that signed in on this browser: all its picker may show."""
    rows = conn.execute(
        f"SELECT {COLS} FROM profiles WHERE id IN"  # noqa: S608
        " (SELECT profile_id FROM device_accounts WHERE token_hash = ?) ORDER BY is_owner DESC, created_at, id",
        (token_hash,),
    ).fetchall()
    return [row_to_profile(r) for r in rows]


def on_device(conn: Any, token_hash: str, profile_id: str) -> bool:
    return (
        conn.execute(
            "SELECT 1 FROM device_accounts WHERE token_hash = ? AND profile_id = ?", (token_hash, profile_id)
        ).fetchone()
        is not None
    )


def add_to_device(conn: Any, token_hash: str, profile_id: str) -> None:
    conn.execute(
        "INSERT OR IGNORE INTO device_accounts(token_hash, profile_id, added_at) VALUES (?,?,?)",
        (token_hash, profile_id, clock.now_iso()),
    )


def remove_from_device(conn: Any, token_hash: str, profile_id: str) -> None:
    conn.execute(
        "DELETE FROM device_accounts WHERE token_hash = ? AND profile_id = ?", (token_hash, profile_id)
    )
    conn.execute(
        "UPDATE sessions SET profile_id = NULL, pin_verified_at = NULL WHERE token_hash = ? AND profile_id = ?",
        (token_hash, profile_id),
    )


def remove_from_devices(conn: Any, profile_id: str, *, except_token_hash: str | None = None) -> None:
    """Signs a person out everywhere (but one browser): their password changed or was reset."""
    args = (profile_id, except_token_hash, except_token_hash)
    conn.execute("DELETE FROM device_accounts WHERE profile_id = ? AND (? IS NULL OR token_hash <> ?)", args)
    conn.execute(
        "UPDATE sessions SET profile_id = NULL, pin_verified_at = NULL"
        " WHERE profile_id = ? AND (? IS NULL OR token_hash <> ?)",
        args,
    )


def rotate_token(conn: Any, old_hash: str, new_hash: str) -> bool:
    """The browser keeps its accounts under a new token (device_accounts follows by ON UPDATE CASCADE)."""
    return bool(
        conn.execute("UPDATE sessions SET token_hash = ? WHERE token_hash = ?", (new_hash, old_hash)).rowcount
    )


def set_verified(conn: Any, token_hash: str, at: str) -> None:
    conn.execute("UPDATE sessions SET pin_verified_at = ? WHERE token_hash = ?", (at, token_hash))
