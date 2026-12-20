"""INV-23 (plan 0.2 item 3): clearing reading history deletes nothing else, for this profile or any other."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from fastapi.testclient import TestClient

from tests.integration.organise.conftest import Library
from tests.integration.organise.seed import OTHER_PER_PROFILE, dump, organise, rows_of
from tests.unit.db.test_migration_0006 import PHASE5_TABLES

Who = Callable[[], TestClient]
NOT_HISTORY = tuple(t for t in PHASE5_TABLES if t != "reading_history") + OTHER_PER_PROFILE


def _history_of(conn: Any, profile_id: str) -> list[tuple[Any, ...]]:
    rows = conn.execute("SELECT * FROM reading_history WHERE profile_id = ?", (profile_id,))
    return sorted(tuple(r) for r in rows)


def test_clearing_history_deletes_nothing_else(
    conn: Any, library: Library, alice: Any, bob: Any, as_alice: Who, as_bob: Who
) -> None:
    organise(as_alice(), library, "Alice", 0)
    organise(as_bob(), library, "Bob", 100)
    for pid in (alice.id, bob.id):  # every table is filled for both profiles
        assert all(n > 0 for n in rows_of(conn, pid).values()), rows_of(conn, pid)
        assert all(n > 0 for n in rows_of(conn, pid, ("shelf_entries", "reading_state")).values())
    others = dump(conn, NOT_HISTORY)
    bobs_history = _history_of(conn, bob.id)
    c = as_alice()

    # by work first, then everything
    assert c.delete(f"/api/history?work_id={library.work.id}").status_code == 204
    assert _history_of(conn, alice.id) == []
    assert c.delete("/api/history").status_code == 204
    c.app.state.history.flush()  # type: ignore[attr-defined]  # a later flush writes nothing back

    assert _history_of(conn, alice.id) == []
    assert c.get("/api/history").json()["items"] == []
    assert _history_of(conn, bob.id) == bobs_history
    assert dump(conn, NOT_HISTORY) == others  # progress, shelf, settings and the nine other tables untouched
    assert as_bob().get("/api/history").json()["items"] != []
