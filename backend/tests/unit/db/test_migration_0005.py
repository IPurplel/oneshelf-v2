"""0005_follows: follows, track watch, release batches, catalogue trust, notifications (phase-4 plan §4.4)."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from pathlib import Path

import pytest

from oneshelf.db.connection import connect
from oneshelf.db.migrate import migrate, schema_version

NOW = "2026-01-01T00:00:00.000Z"


@pytest.fixture
def conn(tmp_path: Path) -> Iterator[sqlite3.Connection]:
    db = tmp_path / "db" / "oneshelf.db"
    migrate(db, tmp_path / "snaps")
    c = connect(db)
    yield c
    c.close()


def _seed(conn: sqlite3.Connection) -> None:
    for pid in ("p1", "p2"):
        conn.execute(
            "INSERT INTO profiles(id,name,avatar,color,is_owner,pin_hash,created_at,updated_at)"
            " VALUES (?,?,'A','forest',0,NULL,?,?)",
            (pid, pid, NOW, NOW),
        )
    conn.execute("INSERT INTO sources(id,enabled,settings_json,updated_at) VALUES ('s',1,'{}',?)", (NOW,))
    conn.execute(
        "INSERT INTO works(id,title,content_type,search_key,created_at,updated_at) VALUES ('w','T','manga','t',?,?)",
        (NOW, NOW),
    )
    conn.execute(
        "INSERT INTO tracks(id,work_id,source_id,source_key,language,title,created_at,updated_at)"
        " VALUES ('t','w','s','k','en','T',?,?)",
        (NOW, NOW),
    )
    for uid in ("u1", "u2"):
        conn.execute(
            "INSERT INTO units(id,track_id,source_key,source_order,first_seen_at,last_seen_at)"
            " VALUES (?,'t',?,0,?,?)",
            (uid, uid, NOW, NOW),
        )


def _follow(conn: sqlite3.Connection, pid: str = "p1") -> None:
    conn.execute(
        "INSERT INTO follows(profile_id,track_id,work_id,created_at,updated_at) VALUES (?,'t','w',?,?)",
        (pid, NOW, NOW),
    )


def _batch(conn: sqlite3.Connection, bid: str = "b1") -> None:
    conn.execute(
        "INSERT INTO release_batches(id,track_id,detected_at,unit_count) VALUES (?,'t',?,1)", (bid, NOW)
    )


def _notification(conn: sqlite3.Connection, nid: str, key: str, pid: str = "p1") -> None:
    conn.execute(
        "INSERT INTO notifications(profile_id,id,kind,dedupe_key,work_id,track_id,batch_id,unit_ids_json,"
        "unit_count,created_at) VALUES (?,?,'release',?,'w','t','b1','[\"u1\"]',1,?)",
        (pid, nid, key, NOW),
    )


def test_schema_version_is_at_least_five(conn: sqlite3.Connection) -> None:
    assert schema_version(conn) >= 5


def test_follow_defaults_notify_on_and_download_off(conn: sqlite3.Connection) -> None:
    """INV-9: following never auto-downloads unless the profile opts in."""
    _seed(conn)
    _follow(conn)
    row = conn.execute("SELECT notify, download_new, removed_at FROM follows").fetchone()
    assert tuple(row) == (1, 0, None)


def test_deleting_a_profile_cascades_its_follows_and_notifications(conn: sqlite3.Connection) -> None:
    _seed(conn)
    _follow(conn, "p1")
    _follow(conn, "p2")
    _batch(conn)
    _notification(conn, "n1", "release:b1", "p1")
    _notification(conn, "n2", "release:b1", "p2")
    conn.execute("DELETE FROM profiles WHERE id = 'p1'")
    assert [r[0] for r in conn.execute("SELECT profile_id FROM follows")] == ["p2"]
    assert [r[0] for r in conn.execute("SELECT profile_id FROM notifications")] == ["p2"]


def test_dedupe_key_is_unique_per_profile_only(conn: sqlite3.Connection) -> None:
    _seed(conn)
    _batch(conn)
    _notification(conn, "n1", "release:b1", "p1")
    _notification(conn, "n2", "release:b1", "p2")  # another profile: allowed
    with pytest.raises(sqlite3.IntegrityError):
        _notification(conn, "n3", "release:b1", "p1")


def test_a_unit_is_released_at_most_once(conn: sqlite3.Connection) -> None:
    _seed(conn)
    _batch(conn, "b1")
    _batch(conn, "b2")
    conn.execute("INSERT INTO release_units(unit_id,batch_id,track_id) VALUES ('u1','b1','t')")
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute("INSERT INTO release_units(unit_id,batch_id,track_id) VALUES ('u1','b2','t')")


@pytest.mark.parametrize(
    ("sql", "args"),
    [
        (
            "INSERT INTO follows(profile_id,track_id,work_id,notify,created_at,updated_at) VALUES ('p1','t','w',2,?,?)",
            (NOW, NOW),
        ),
        (
            "INSERT INTO track_watch(track_id,next_check_at,last_result,updated_at) VALUES ('t',?,'great',?)",
            (NOW, NOW),
        ),
        ("INSERT INTO catalog_trust(track_id,state,updated_at) VALUES ('t','unsure',?)", (NOW,)),
        ("INSERT INTO release_batches(id,track_id,detected_at,unit_count) VALUES ('bx','t',?,0)", (NOW,)),
    ],
)
def test_check_constraints(conn: sqlite3.Connection, sql: str, args: tuple[str, ...]) -> None:
    _seed(conn)
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(sql, args)


def test_shared_tables_carry_no_profile_id(conn: sqlite3.Connection) -> None:
    for table in ("track_watch", "release_batches", "release_units", "catalog_trust"):
        cols = {r[1] for r in conn.execute(f"PRAGMA table_info({table})")}
        assert "profile_id" not in cols, table
