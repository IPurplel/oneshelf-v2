"""SQLite connections (ARCHITECTURE 5.2): WAL, synchronous=FULL (kept on the HDD), FK on, pragmas read back."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any


def connect(db_path: Path) -> sqlite3.Connection:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db_path, isolation_level=None, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA busy_timeout=5000")
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA synchronous=FULL")
    conn.execute("PRAGMA foreign_keys=ON")
    expected = {"journal_mode": "wal", "synchronous": 2, "foreign_keys": 1, "busy_timeout": 5000}
    for name, want in expected.items():
        got = conn.execute(f"PRAGMA {name}").fetchone()[0]  # noqa: S608  (fixed names)
        if got != want:
            conn.close()
            raise RuntimeError(f"SQLite pragma {name} did not apply (wanted {want!r}, got {got!r})")
    return conn


class LazyConnection:
    """What ``get_conn`` yields: connects on first attribute use, so a request answered from the SessionStore
    memo and the RAM tier opens no connection at all (P-7)."""

    def __init__(self, db_path: Path) -> None:
        self._db_path = db_path
        self._conn: sqlite3.Connection | None = None

    @property
    def connected(self) -> bool:
        return self._conn is not None

    def _get(self) -> sqlite3.Connection:
        if self._conn is None:
            self._conn = connect(self._db_path)
        return self._conn

    def __getattr__(self, name: str) -> Any:
        return getattr(self._get(), name)

    def close(self) -> None:
        if self._conn is not None:
            self._conn.close()
            self._conn = None


@contextmanager
def transaction(conn: sqlite3.Connection | LazyConnection) -> Iterator[Any]:
    """BEGIN IMMEDIATE / COMMIT / ROLLBACK. One user action = one commit."""
    conn.execute("BEGIN IMMEDIATE")
    try:
        yield conn
    except BaseException:
        if conn.in_transaction:  # SQLite may have rolled back by itself (disk full, I/O error)
            conn.execute("ROLLBACK")
        raise
    else:
        conn.execute("COMMIT")
