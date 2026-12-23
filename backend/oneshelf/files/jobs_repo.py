"""SQL for ``file_jobs`` (CONTRACT FILE; plan 4.3): the download queue and the import queue.

The table is household-wide with requester attribution, not per-profile: a member's queries filter
``requested_by = ?`` (P-1) and a manager's ``household_id = ?``. Every state change is one statement,
one commit; progress is never written here (it lives in memory, plan 0.1).
"""

from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass, field
from typing import Any, Literal

from oneshelf.core import clock
from oneshelf.core.ids import new_id
from oneshelf.files.types import JobKind, JobState, WaitReason

Scope = Literal["active", "finished"]
_ACTIVE = ("queued", "running", "waiting")
_COLUMNS = (
    "id, kind, unit_id, requested_by, household_id, state, wait_reason, attempts, next_attempt_at, error_code, import_json,"
    " created_at, updated_at"
)


@dataclass(frozen=True)
class JobRow:
    id: str
    kind: JobKind
    unit_id: str | None
    requested_by: str | None
    state: JobState
    wait_reason: WaitReason | None
    attempts: int
    next_attempt_at: str | None
    error_code: str | None
    created_at: str
    updated_at: str
    import_meta: dict[str, Any] = field(default_factory=dict)
    household_id: str | None = None  # of the requester, kept when the requesting profile is deleted

    @property
    def error_reason(self) -> str | None:
        """Why an import was refused (a stable token, kept in ``import_json``); None for downloads."""
        reason = self.import_meta.get("reason")
        return reason if isinstance(reason, str) else None


def _row(r: Any) -> JobRow:
    return JobRow(
        id=r["id"],
        kind=r["kind"],
        unit_id=r["unit_id"],
        requested_by=r["requested_by"],
        state=r["state"],
        wait_reason=r["wait_reason"],
        attempts=r["attempts"],
        next_attempt_at=r["next_attempt_at"],
        error_code=r["error_code"],
        created_at=r["created_at"],
        updated_at=r["updated_at"],
        import_meta=json.loads(r["import_json"]),
        household_id=r["household_id"],
    )


def get(conn: Any, job_id: str) -> JobRow | None:
    r = conn.execute(f"SELECT {_COLUMNS} FROM file_jobs WHERE id = ?", (job_id,)).fetchone()  # noqa: S608
    return _row(r) if r is not None else None


def insert_download(conn: Any, unit_id: str, requested_by: str | None) -> JobRow | None:
    """A queued download job, or None when the unit already has an active one (partial unique index)."""
    job_id, now = new_id(), clock.now_iso()
    try:
        conn.execute(
            "INSERT INTO file_jobs(id, kind, unit_id, requested_by, household_id, state, created_at, updated_at)"
            " VALUES (?, 'download', ?, ?, (SELECT household_id FROM profiles WHERE id = ?), 'queued', ?, ?)",
            (job_id, unit_id, requested_by, requested_by, now, now),
        )
    except sqlite3.IntegrityError as e:
        if "UNIQUE" in str(e):
            return None
        raise
    return get(conn, job_id)


def insert_import(conn: Any, requested_by: str | None, import_meta: dict[str, Any]) -> JobRow:
    job_id, now = new_id(), clock.now_iso()
    conn.execute(
        "INSERT INTO file_jobs(id, kind, requested_by, household_id, state, import_json, created_at, updated_at)"
        " VALUES (?, 'import', ?, (SELECT household_id FROM profiles WHERE id = ?), 'queued', ?, ?, ?)",
        (job_id, requested_by, requested_by, json.dumps(import_meta), now, now),
    )
    job = get(conn, job_id)
    if job is None:  # cannot happen: the row was just inserted on this connection
        raise RuntimeError("import job vanished after insert")
    return job


def transition(
    conn: Any,
    job_id: str,
    state: JobState,
    *,
    wait_reason: WaitReason | None = None,
    error_code: str | None = None,
    next_attempt_at: str | None = None,
    attempts: int | None = None,
    unit_id: str | None = None,
    error_reason: str | None = None,
) -> JobRow:
    """Move a job to ``state`` in one statement. ``wait_reason``, ``error_code`` and ``next_attempt_at`` are
    *replaced* (None clears them); ``attempts``, ``unit_id`` and ``error_reason`` (stored as ``reason`` in
    ``import_json``, no migration) only change when given."""
    conn.execute(
        "UPDATE file_jobs SET state = ?, wait_reason = ?, error_code = ?, next_attempt_at = ?,"
        " attempts = COALESCE(?, attempts), unit_id = COALESCE(?, unit_id), updated_at = ?,"
        " import_json = CASE WHEN ? IS NULL THEN import_json ELSE json_set(import_json, '$.reason', ?) END"
        " WHERE id = ?",
        (
            state,
            wait_reason,
            error_code,
            next_attempt_at,
            attempts,
            unit_id,
            clock.now_iso(),
            error_reason,
            error_reason,
            job_id,
        ),
    )
    job = get(conn, job_id)
    if job is None:
        raise KeyError(job_id)
    return job


def next_runnable(conn: Any, kind: JobKind, now: str) -> list[JobRow]:
    """FIFO by ``created_at``: queued jobs, and waiting jobs whose retry time has come. A waiting job with no
    retry time (storage, space, paused, source disabled) is returned too: the engine re-checks its condition."""
    rows = conn.execute(
        f"SELECT {_COLUMNS} FROM file_jobs WHERE kind = ? AND (state = 'queued'"  # noqa: S608
        " OR (state = 'waiting' AND (next_attempt_at IS NULL OR next_attempt_at <= ?)))"
        " ORDER BY created_at, rowid",
        (kind, now),
    ).fetchall()
    return [_row(r) for r in rows]


def list_household(conn: Any, household_id: str, scope: Scope) -> list[JobRow]:
    """Every job of one household: its manager's view. No view spans households (ARCHITECTURE 4.6)."""
    states = _ACTIVE if scope == "active" else ("done", "failed", "cancelled")
    marks = ",".join("?" * len(states))
    order = "created_at, rowid" if scope == "active" else "updated_at DESC, rowid DESC"
    rows = conn.execute(
        f"SELECT {_COLUMNS} FROM file_jobs WHERE household_id = ? AND state IN ({marks}) ORDER BY {order}",  # noqa: S608
        (household_id, *states),
    ).fetchall()
    return [_row(r) for r in rows]


def list_for(conn: Any, profile_id: str | None, scope: Scope) -> list[JobRow]:
    """``profile_id=None``: every job (upkeep and tests, never a request). Otherwise only that profile's own jobs (P-1)."""
    states = _ACTIVE if scope == "active" else ("done", "failed", "cancelled")
    marks = ",".join("?" * len(states))
    order = "created_at, rowid" if scope == "active" else "updated_at DESC, rowid DESC"
    if profile_id is None:
        rows = conn.execute(
            f"SELECT {_COLUMNS} FROM file_jobs WHERE state IN ({marks}) ORDER BY {order}",  # noqa: S608
            states,
        ).fetchall()
    else:
        rows = conn.execute(
            f"SELECT {_COLUMNS} FROM file_jobs WHERE requested_by = ? AND state IN ({marks}) ORDER BY {order}",  # noqa: S608
            (profile_id, *states),
        ).fetchall()
    return [_row(r) for r in rows]


def has_pending_op(conn: Any, unit_id: str) -> bool:
    """True while the commit journal holds an operation for ``unit_id``: recovery owns that unit's rows."""
    return conn.execute("SELECT 1 FROM file_ops WHERE unit_id = ? LIMIT 1", (unit_id,)).fetchone() is not None


def requeue_running(conn: Any) -> int:
    """Startup: a *download* job that was running when the process died is queued again (its staging folder resumes
    it). Import jobs are not touched here: a running import may be a half-received upload, which the importer
    settles itself (``importer.recover_interrupted``)."""
    cur = conn.execute(
        "UPDATE file_jobs SET state = 'queued', wait_reason = NULL, updated_at = ?"
        " WHERE state = 'running' AND kind = 'download'",
        (clock.now_iso(),),
    )
    return int(cur.rowcount)


def list_running(conn: Any, kind: JobKind) -> list[JobRow]:
    rows = conn.execute(
        f"SELECT {_COLUMNS} FROM file_jobs WHERE kind = ? AND state = 'running' ORDER BY created_at, rowid",  # noqa: S608
        (kind,),
    ).fetchall()
    return [_row(r) for r in rows]


def prune_finished(conn: Any, older_than: str) -> int:
    """Delete ``done`` and ``cancelled`` jobs last updated before ``older_than`` (failed jobs stay for retry)."""
    cur = conn.execute(
        "DELETE FROM file_jobs WHERE state IN ('done', 'cancelled') AND updated_at < ?", (older_than,)
    )
    return int(cur.rowcount)
