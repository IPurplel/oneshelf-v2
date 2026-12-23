"""The transaction helper keeps the first error."""

from __future__ import annotations

import sqlite3

import pytest

from oneshelf.db.connection import transaction


def test_an_error_after_sqlite_already_rolled_back_is_not_hidden(db: sqlite3.Connection) -> None:
    """SQLite itself rolls back on a full disk or an I/O error; a second ROLLBACK then hid the real cause."""
    with pytest.raises(ValueError, match="the real cause"), transaction(db) as conn:
        conn.execute("ROLLBACK")
        raise ValueError("the real cause")
