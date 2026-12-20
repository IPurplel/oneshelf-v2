"""P5-4 history_repo: keyset paging, deletes and stats aggregates over reading_history."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from oneshelf.db.connection import connect
from oneshelf.db.migrate import migrate
from oneshelf.history import history_repo
from oneshelf.history.types import HistorySession
from tests import factories


@pytest.fixture
def db(tmp_path: Path) -> Iterator[tuple[Any, str, str, str, str, str]]:
    path = tmp_path / "d" / "o.db"
    migrate(path, tmp_path / "s")
    conn = connect(path)
    p = factories.make_profile(conn, name="A")
    q = factories.make_profile(conn, name="B")
    w = factories.make_work(conn)
    u = factories.make_units(conn, factories.make_track(conn, w.id).id, 1)[0]
    w2 = factories.make_work(conn)
    u2 = factories.make_units(conn, factories.make_track(conn, w2.id).id, 1)[0]
    conn.commit()
    yield conn, p.id, q.id, w.id, u.id, w2.id + "|" + u2.id
    conn.close()


def sess(i: str, pid: str, uid: str, wid: str, started: str, active: int = 30) -> HistorySession:
    return HistorySession(i, pid, uid, wid, started, started, active, 0.0, 0.5, False)


def test_history_page_keyset_is_stable(db: Any) -> None:
    conn, p, q, w, u, _ = db
    same = "2026-12-20T10:00:00.000Z"
    history_repo.upsert_sessions(
        conn,
        [sess("a", p, u, w, same), sess("b", p, u, w, same), sess("c", p, u, w, "2026-12-19T10:00:00.000Z")]
        + [sess("z", q, u, w, same)],
    )
    first = history_repo.page(conn, p, None, 2)
    assert [s.id for s in first] == ["a", "b"]  # started_at DESC, id ASC
    # a session inserted after the first page does not shift the second page
    history_repo.upsert_sessions(conn, [sess("new", p, u, w, "2026-12-21T10:00:00.000Z")])
    second = history_repo.page(conn, p, (first[-1].started_at, first[-1].id), 2)
    assert [s.id for s in second] == ["c"]


def test_deletes_are_scoped(db: Any) -> None:
    conn, p, q, w, u, other = db
    w2, u2 = other.split("|")
    t = "2026-12-20T10:00:00.000Z"
    history_repo.upsert_sessions(
        conn, [sess("a", p, u, w, t), sess("b", p, u2, w2, t), sess("c", q, u, w, t)]
    )
    assert history_repo.delete_by_id(conn, p, "c") == 0  # another profile's row
    assert history_repo.delete_by_work(conn, p, w) == 1
    assert [s.id for s in history_repo.page(conn, p, None, 10)] == ["b"]
    assert history_repo.delete_all(conn, p) == 1
    assert [s.id for s in history_repo.page(conn, q, None, 10)] == ["c"]


def test_history_enabled_setting_round_trips(db: Any) -> None:
    conn, p, q, *_ = db
    assert history_repo.history_enabled(conn, p) is True
    history_repo.set_history_enabled(conn, p, False)
    assert history_repo.history_enabled(conn, p) is False
    assert history_repo.history_enabled(conn, q) is True
    assert history_repo.enabled_map(conn, [p, q]) == {p: False, q: True}
