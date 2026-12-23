"""SQL for ``local_files`` (plan 3: P3-0 owns ``list_local_files``; P3-1 adds the rest). Parameterized only."""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any

from oneshelf.core import clock
from oneshelf.db.connection import transaction
from oneshelf.files import limits_repo
from oneshelf.files.types import LazyNames, LocalFile

_COLUMNS = "unit_id, rel_path, format, size_bytes, sha256, page_count, meta_json, origin, created_at"


def row_to_local_file(row: Any) -> LocalFile:
    return LocalFile(
        unit_id=row["unit_id"],
        rel_path=row["rel_path"],
        format=row["format"],
        size_bytes=row["size_bytes"],
        sha256=row["sha256"],
        page_names=LazyNames(row["meta_json"]),
        page_count=row["page_count"],
        origin=row["origin"],
        created_at=row["created_at"],
    )


def list_local_files(conn: Any) -> list[LocalFile]:
    """Every row, one SELECT: the whole ``LocalIndex`` is built from this at startup."""
    return [row_to_local_file(r) for r in conn.execute(f"SELECT {_COLUMNS} FROM local_files")]  # noqa: S608


def insert_local_file(conn: Any, entry: LocalFile) -> None:
    """INSERT OR REPLACE by ``unit_id`` (idempotent: journal recovery may run step 4 twice)."""
    conn.execute(
        "INSERT INTO local_files(unit_id, rel_path, format, size_bytes, sha256, page_count, meta_json, origin,"
        " created_at) VALUES (?,?,?,?,?,?,?,?,?)"
        " ON CONFLICT(unit_id) DO UPDATE SET rel_path = excluded.rel_path, format = excluded.format,"
        " size_bytes = excluded.size_bytes, sha256 = excluded.sha256, page_count = excluded.page_count,"
        " meta_json = excluded.meta_json, origin = excluded.origin, created_at = excluded.created_at",
        (
            entry.unit_id,
            entry.rel_path,
            entry.format,
            entry.size_bytes,
            entry.sha256,
            entry.page_count,
            json.dumps({"pages": list(entry.page_names)}),
            entry.origin,
            entry.created_at,
        ),
    )


# ---- the commit journal (``file_ops``) and the units/jobs it touches --------------------------------------
@dataclass(frozen=True)
class OpRow:
    id: str
    op: str
    unit_id: str
    rel_path: str
    staged_path: str | None
    entry: dict[str, Any]


def _entry_json(entry: LocalFile) -> str:
    return json.dumps(
        {
            "format": entry.format,
            "size_bytes": entry.size_bytes,
            "sha256": entry.sha256,
            "page_count": entry.page_count,
            "pages": list(entry.page_names),
            "origin": entry.origin,
            "created_at": entry.created_at,
        }
    )


def entry_of_op(op: OpRow) -> LocalFile:
    e = op.entry
    return LocalFile(
        unit_id=op.unit_id,
        rel_path=op.rel_path,
        format=e["format"],
        size_bytes=e["size_bytes"],
        sha256=e["sha256"],
        page_names=tuple(e.get("pages", ())),
        page_count=e.get("page_count"),
        origin=e["origin"],
        created_at=e["created_at"],
    )


def insert_add_op(conn: Any, op_id: str, entry: LocalFile, staged_rel: str) -> None:
    """Journal step 2 (add): one transaction, one commit."""
    with transaction(conn):
        conn.execute(
            "INSERT INTO file_ops(id, op, unit_id, rel_path, staged_path, entry_json, created_at)"
            " VALUES (?, 'add', ?, ?, ?, ?, ?)",
            (op_id, entry.unit_id, entry.rel_path, staged_rel, _entry_json(entry), clock.now_iso()),
        )


def insert_delete_op(conn: Any, op_id: str, unit_id: str, rel_path: str) -> None:
    with transaction(conn):
        conn.execute(
            "INSERT INTO file_ops(id, op, unit_id, rel_path, created_at) VALUES (?, 'delete', ?, ?, ?)",
            (op_id, unit_id, rel_path, clock.now_iso()),
        )


def finish_add(conn: Any, op_id: str, entry: LocalFile) -> None:
    """Journal step 4 (add): the row and the op's removal in ONE transaction (idempotent)."""
    with transaction(conn):
        insert_local_file(conn, entry)
        if entry.origin == "download":
            limits_repo.record_download(conn, entry.unit_id)
        conn.execute("DELETE FROM file_ops WHERE id = ?", (op_id,))


def finish_delete(conn: Any, op_id: str, unit_id: str, rel_path: str) -> None:
    """Journal step 3 (delete). Only the row of *that* file goes (a newer file of the unit keeps its row)."""
    with transaction(conn):
        conn.execute("DELETE FROM local_files WHERE unit_id = ? AND rel_path = ?", (unit_id, rel_path))
        conn.execute("DELETE FROM file_ops WHERE id = ?", (op_id,))


def drop_op(conn: Any, op_id: str) -> None:
    with transaction(conn):
        conn.execute("DELETE FROM file_ops WHERE id = ?", (op_id,))


def list_ops(conn: Any) -> list[OpRow]:
    rows = conn.execute(
        "SELECT id, op, unit_id, rel_path, staged_path, entry_json FROM file_ops ORDER BY created_at, rowid"
    ).fetchall()
    return [
        OpRow(r["id"], r["op"], r["unit_id"], r["rel_path"], r["staged_path"], json.loads(r["entry_json"]))
        for r in rows
    ]


def rel_path_owner(conn: Any, rel_path: str) -> str | None:
    row = conn.execute("SELECT unit_id FROM local_files WHERE rel_path = ?", (rel_path,)).fetchone()
    return row["unit_id"] if row else None


def all_rel_paths(conn: Any) -> set[str]:
    return {r[0] for r in conn.execute("SELECT rel_path FROM local_files")}


def requeue_download_jobs(conn: Any, unit_id: str) -> None:
    """An add whose file vanished: the unit's running/waiting download job runs again."""
    conn.execute(
        "UPDATE file_jobs SET state = 'queued', wait_reason = NULL, updated_at = ?"
        " WHERE unit_id = ? AND kind = 'download' AND state IN ('running', 'waiting')",
        (clock.now_iso(), unit_id),
    )


def active_job_ids(conn: Any) -> set[str]:
    return {
        r[0] for r in conn.execute("SELECT id FROM file_jobs WHERE state IN ('queued','running','waiting')")
    }


def content_summary(conn: Any) -> tuple[int, int]:
    """(file count, total bytes) of ``local_files`` for E50."""
    row = conn.execute("SELECT count(*), COALESCE(sum(size_bytes), 0) FROM local_files").fetchone()
    return int(row[0]), int(row[1])


def work_exists(conn: Any, work_id: str) -> bool:
    return conn.execute("SELECT 1 FROM works WHERE id = ?", (work_id,)).fetchone() is not None


def local_unit_ids_for_work(conn: Any, work_id: str) -> list[str]:
    """Units of the work that have a local file (any track), in catalogue order."""
    rows = conn.execute(
        "SELECT u.id FROM local_files l JOIN units u ON u.id = l.unit_id JOIN tracks t ON t.id = u.track_id"
        " WHERE t.work_id = ? ORDER BY t.id, u.source_order",
        (work_id,),
    ).fetchall()
    return [r[0] for r in rows]


def neutralise_restored_copy(conn: Any, install_id: str) -> None:
    """``restore-backup --into``: a scratch copy gets a new install id and no remembered roots, no pending file
    ops and no active jobs, so it never replays, cleans, resumes or prunes anything on the live disks."""
    with transaction(conn):
        conn.execute(
            "INSERT INTO app_meta(key, value) VALUES ('install_id', ?)"
            " ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (install_id,),
        )
        conn.execute("DELETE FROM storage_roots")
        conn.execute("DELETE FROM file_ops")
        conn.execute(
            "UPDATE file_jobs SET state = 'cancelled', wait_reason = NULL, error_code = 'RESTORED_COPY',"
            " updated_at = ? WHERE state IN ('queued', 'running', 'waiting')",
            (clock.now_iso(),),
        )
