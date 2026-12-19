"""Forward-only numbered SQL migrations (ARCHITECTURE 5.2). A published migration is never edited."""

from __future__ import annotations

import re
import sqlite3
from pathlib import Path

from oneshelf.core import clock
from oneshelf.db.connection import connect

MIGRATIONS_DIR = Path(__file__).parent / "migrations"
_NAME = re.compile(r"^(\d{4})_(.+)\.sql$")


def _available() -> list[tuple[int, str, Path]]:
    found = []
    for p in sorted(MIGRATIONS_DIR.glob("*.sql")):
        m = _NAME.match(p.name)
        if m:
            found.append((int(m.group(1)), m.group(2), p))
    return found


def schema_version(conn: sqlite3.Connection) -> int:
    exists = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='schema_migrations'"
    ).fetchone()
    if not exists:
        return 0
    return int(conn.execute("SELECT COALESCE(MAX(version), 0) FROM schema_migrations").fetchone()[0])


def _has_user_tables(conn: sqlite3.Connection) -> bool:
    return (
        conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'").fetchone()
        is not None
    )


def _snapshot(conn: sqlite3.Connection, snapshots_dir: Path, version: int) -> Path:
    snapshots_dir.mkdir(parents=True, exist_ok=True)
    stamp = clock.now_iso().replace(":", "").replace("-", "").replace(".", "")
    dest = snapshots_dir / f"oneshelf-v{version}-{stamp}.db"
    target = sqlite3.connect(dest)
    try:
        conn.backup(target)
    finally:
        target.close()
    return dest


def migrate(db_path: Path, snapshots_dir: Path) -> int:
    """Apply pending migrations; returns the schema version. Snapshots a non-empty DB first."""
    migrations = _available()
    latest = migrations[-1][0] if migrations else 0
    conn = connect(db_path)
    try:
        current = schema_version(conn)
        if current > latest:
            raise RuntimeError(f"database schema version {current} is newer than this code ({latest})")
        pending = [m for m in migrations if m[0] > current]
        if not pending:
            return current
        if _has_user_tables(conn):
            _snapshot(conn, snapshots_dir, current)
        conn.execute(
            "CREATE TABLE IF NOT EXISTS schema_migrations("
            "version INTEGER PRIMARY KEY, name TEXT NOT NULL, applied_at TEXT NOT NULL)"
        )
        for version, name, path in pending:
            script = path.read_text(encoding="utf-8")
            try:
                conn.executescript("BEGIN IMMEDIATE;\n" + script)
                conn.execute(
                    "INSERT INTO schema_migrations(version, name, applied_at) VALUES (?,?,?)",
                    (version, name, clock.now_iso()),
                )
                conn.execute("COMMIT")
            except BaseException:
                if conn.in_transaction:
                    conn.execute("ROLLBACK")
                raise
        return schema_version(conn)
    finally:
        conn.close()
