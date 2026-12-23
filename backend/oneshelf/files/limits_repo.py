"""SQL for limits per account and what each account uses (ARCHITECTURE 4.7).

An account is a person the owner added or who signed up (``created_by`` NULL); the people they added count with them.
Nothing here returns a title, a unit or the name of someone added by another person.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, fields
from typing import Any

from oneshelf.core import clock
from oneshelf.settings import defaults

_KEY = "account_limits"
_ACTIVE = "('queued','running','waiting')"


@dataclass(frozen=True)
class AccountLimits:
    storage_gib: int | None = None  # None = the default
    downloads_per_day: int | None = None
    downloads_blocked: bool = False
    suspended: bool = False


@dataclass(frozen=True)
class LimitDefaults:
    storage_gib: int = defaults.ACCOUNT_STORAGE_GIB_DEFAULT
    downloads_per_day: int = defaults.ACCOUNT_DOWNLOADS_PER_DAY_DEFAULT
    others_total_gib: int = defaults.OTHERS_TOTAL_GIB_DEFAULT  # everyone but the owner, together


@dataclass(frozen=True)
class AccountRow:
    id: str
    name: str
    avatar: str
    color: str
    username: str | None
    is_owner: bool
    created_at: str
    added_people: int
    devices: int
    files: int
    used_bytes: int
    saved_recently: int
    active_downloads: int
    limits: AccountLimits


# ---- the defaults ---------------------------------------------------------------------------------
def get_defaults(conn: Any) -> LimitDefaults:
    row = conn.execute("SELECT value_json FROM household_settings WHERE key = ?", (_KEY,)).fetchone()
    try:
        stored = json.loads(row["value_json"]) if row is not None else {}
    except ValueError:
        stored = {}
    known = {f.name for f in fields(LimitDefaults)}
    if not isinstance(stored, dict):
        return LimitDefaults()
    return LimitDefaults(**{k: v for k, v in stored.items() if k in known and type(v) is int and v >= 0})


def put_defaults(conn: Any, value: LimitDefaults) -> None:
    conn.execute(
        "INSERT INTO household_settings(key, value_json, updated_at) VALUES (?,?,?)"
        " ON CONFLICT(key) DO UPDATE SET value_json = excluded.value_json, updated_at = excluded.updated_at",
        (_KEY, json.dumps(asdict(value)), clock.now_iso()),
    )


# ---- one account ------------------------------------------------------------------------------------
def account_of(conn: Any, profile_id: str) -> tuple[str, bool] | None:
    """(the account ``profile_id`` counts with, whether that is the owner's); None for nobody."""
    r = conn.execute(
        "SELECT COALESCE(created_by, id) AS account_id, is_owner FROM profiles WHERE id = ?", (profile_id,)
    ).fetchone()
    return None if r is None else (r["account_id"], bool(r["is_owner"]))


def is_limitable(conn: Any, account_id: str) -> bool:
    """An account of its own that is not the owner's. Someone added by another person is not one."""
    return (
        conn.execute(
            "SELECT 1 FROM profiles WHERE id = ? AND created_by IS NULL AND is_owner = 0", (account_id,)
        ).fetchone()
        is not None
    )


def _limits(r: Any) -> AccountLimits:
    return AccountLimits(
        r["storage_gib"], r["downloads_per_day"], bool(r["downloads_blocked"]), bool(r["suspended"])
    )


def get(conn: Any, account_id: str) -> AccountLimits:
    r = conn.execute("SELECT * FROM account_limits WHERE profile_id = ?", (account_id,)).fetchone()
    return AccountLimits() if r is None else _limits(r)


def put(conn: Any, account_id: str, value: AccountLimits) -> None:
    conn.execute(
        "INSERT INTO account_limits(profile_id, storage_gib, downloads_per_day, downloads_blocked, suspended,"
        " updated_at) VALUES (?,?,?,?,?,?) ON CONFLICT(profile_id) DO UPDATE SET storage_gib = excluded.storage_gib,"
        " downloads_per_day = excluded.downloads_per_day, downloads_blocked = excluded.downloads_blocked,"
        " suspended = excluded.suspended, updated_at = excluded.updated_at",
        (
            account_id,
            value.storage_gib,
            value.downloads_per_day,
            int(value.downloads_blocked),
            int(value.suspended),
            clock.now_iso(),
        ),
    )


def is_suspended(conn: Any, profile_id: str) -> bool:
    return (
        conn.execute(
            "SELECT 1 FROM profiles p JOIN account_limits l ON l.profile_id = COALESCE(p.created_by, p.id)"
            " WHERE p.id = ? AND l.suspended = 1",
            (profile_id,),
        ).fetchone()
        is not None
    )


# ---- what is used -------------------------------------------------------------------------------------
def used(conn: Any, account_id: str | None) -> tuple[int, int]:
    """(files, bytes) saved for the account; ``None`` = by accounts deleted since."""
    r = conn.execute(
        "SELECT count(*), COALESCE(sum(l.size_bytes), 0) FROM download_accounts d"
        " JOIN local_files l ON l.unit_id = d.unit_id WHERE d.account_id IS ?",
        (account_id,),
    ).fetchone()
    return int(r[0]), int(r[1])


def others_bytes(conn: Any) -> int:
    """Saved for everyone but the owner, deleted accounts included."""
    return int(
        conn.execute(
            "SELECT COALESCE(sum(l.size_bytes), 0) FROM download_accounts d"
            " JOIN local_files l ON l.unit_id = d.unit_id"
            " WHERE d.account_id IS NULL OR d.account_id NOT IN (SELECT id FROM profiles WHERE is_owner = 1)"
        ).fetchone()[0]
    )


def saved_since(conn: Any, account_id: str, since: str) -> int:
    return int(
        conn.execute(
            "SELECT count(*) FROM download_accounts d JOIN local_files l ON l.unit_id = d.unit_id"
            " WHERE d.account_id = ? AND l.created_at >= ?",
            (account_id, since),
        ).fetchone()[0]
    )


def active_job_ids(conn: Any, account_id: str) -> list[str]:
    rows = conn.execute(
        "SELECT j.id FROM file_jobs j JOIN profiles p ON p.id = j.requested_by"  # noqa: S608  (fixed text)
        f" WHERE j.kind = 'download' AND j.state IN {_ACTIVE} AND COALESCE(p.created_by, p.id) = ?"
        " ORDER BY j.created_at, j.rowid",
        (account_id,),
    )
    return [r["id"] for r in rows]


def active_jobs(conn: Any, account_id: str) -> int:
    return len(active_job_ids(conn, account_id))


def unit_ids(conn: Any, account_id: str | None, limit: int) -> list[str]:
    rows = conn.execute(
        "SELECT unit_id FROM download_accounts WHERE account_id IS ? ORDER BY unit_id LIMIT ?",
        (account_id, limit),
    )
    return [r["unit_id"] for r in rows]


def record_download(conn: Any, unit_id: str) -> None:
    """The file that was just listed counts against whoever's active job it is. Same transaction as its row."""
    conn.execute(
        "INSERT INTO download_accounts(unit_id, account_id)"  # noqa: S608  (fixed text)
        " SELECT j.unit_id, COALESCE(p.created_by, p.id) FROM file_jobs j LEFT JOIN profiles p ON p.id = j.requested_by"
        f" WHERE j.unit_id = ? AND j.kind = 'download' AND j.state IN {_ACTIVE} LIMIT 1"
        " ON CONFLICT(unit_id) DO UPDATE SET account_id = excluded.account_id",
        (unit_id,),
    )


# ---- the owner's page -----------------------------------------------------------------------------------
def list_accounts(conn: Any, since: str) -> list[AccountRow]:
    """The owner first, then by space used. The people someone added are a number, never a name."""
    rows = conn.execute(
        "WITH saved AS (SELECT d.account_id AS id, count(*) AS files, sum(l.size_bytes) AS bytes,"  # noqa: S608
        "   sum(l.created_at >= ?) AS recent FROM download_accounts d JOIN local_files l ON l.unit_id = d.unit_id"
        "   GROUP BY d.account_id),"
        " waiting AS (SELECT COALESCE(p.created_by, p.id) AS id, count(*) AS n FROM file_jobs j"
        f"   JOIN profiles p ON p.id = j.requested_by WHERE j.kind = 'download' AND j.state IN {_ACTIVE} GROUP BY 1),"
        " added AS (SELECT created_by AS id, count(*) AS n FROM profiles WHERE created_by IS NOT NULL GROUP BY 1),"
        " devices AS (SELECT COALESCE(p.created_by, p.id) AS id, count(DISTINCT a.token_hash) AS n"
        "   FROM device_accounts a JOIN profiles p ON p.id = a.profile_id GROUP BY 1)"
        " SELECT p.id, p.name, p.avatar, p.color, p.username, p.is_owner, p.created_at,"
        "   COALESCE(added.n, 0) AS added_people, COALESCE(devices.n, 0) AS devices,"
        "   COALESCE(saved.files, 0) AS files, COALESCE(saved.bytes, 0) AS bytes,"
        "   COALESCE(saved.recent, 0) AS recent, COALESCE(waiting.n, 0) AS active,"
        "   l.storage_gib, l.downloads_per_day, COALESCE(l.downloads_blocked, 0) AS downloads_blocked,"
        "   COALESCE(l.suspended, 0) AS suspended"
        " FROM profiles p LEFT JOIN saved ON saved.id = p.id LEFT JOIN waiting ON waiting.id = p.id"
        " LEFT JOIN added ON added.id = p.id LEFT JOIN devices ON devices.id = p.id"
        " LEFT JOIN account_limits l ON l.profile_id = p.id WHERE p.created_by IS NULL"
        " ORDER BY p.is_owner DESC, bytes DESC, p.created_at, p.id",
        (since,),
    ).fetchall()
    return [
        AccountRow(
            id=r["id"],
            name=r["name"],
            avatar=r["avatar"],
            color=r["color"],
            username=r["username"],
            is_owner=bool(r["is_owner"]),
            created_at=r["created_at"],
            added_people=r["added_people"],
            devices=r["devices"],
            files=r["files"],
            used_bytes=r["bytes"],
            saved_recently=r["recent"],
            active_downloads=r["active"],
            limits=_limits(r),
        )
        for r in rows
    ]


def last_seen(conn: Any) -> list[tuple[str, str, str]]:
    """(account, session, when). The session's own time may be newer in memory; ``SessionStore`` knows."""
    rows = conn.execute(
        "SELECT COALESCE(p.created_by, p.id) AS account_id, s.token_hash, s.last_seen_at"
        " FROM sessions s JOIN profiles p ON p.id = s.profile_id"
    )
    return [(r["account_id"], r["token_hash"], r["last_seen_at"]) for r in rows]


def last_progress(conn: Any) -> dict[str, str]:
    """When each account last saved a reading position (a time only): a browser now used by someone else no longer
    says who was on it before."""
    rows = conn.execute(
        "SELECT COALESCE(p.created_by, p.id) AS account_id, max(r.updated_at) AS at"
        " FROM reading_state r JOIN profiles p ON p.id = r.profile_id GROUP BY 1"
    )
    return {r["account_id"]: r["at"] for r in rows}
