"""0006_organise: phase-5 per-profile tables (docs/plan/phase-5.md 4.2).

The migration must apply on a phase-2 database (schema 3) and must not depend on phase 3's 0004 or phase 4's 0005,
which merge first in production (merge order 3 -> 4 -> 5).
"""

from __future__ import annotations

import re
import sqlite3
from collections.abc import Iterator
from pathlib import Path

import pytest

from oneshelf.db.connection import connect
from oneshelf.db.migrate import MIGRATIONS_DIR, migrate
from tests.unit.db.migration_versions import latest_version
from tests.unit.db.test_migration_0007 import drop_accounts

NOW = "2026-01-01T00:00:00.000Z"
LATER = "2026-01-02T00:00:00.000Z"
SCRIPT = MIGRATIONS_DIR / "0006_organise.sql"

PHASE5_TABLES = (
    "collections",
    "collection_items",
    "tags",
    "work_tags",
    "work_notes",
    "bookmarks",
    "highlights",
    "reading_history",
    "work_corrections",
    "smart_shelves",
)
PHASE1_TABLES = {"profiles", "works", "units", "tracks", "sources"}


@pytest.fixture
def conn(tmp_path: Path) -> Iterator[sqlite3.Connection]:
    db = tmp_path / "db" / "oneshelf.db"
    migrate(db, tmp_path / "snaps")
    c = connect(db)
    _seed(c)
    yield c
    c.close()


def _seed(conn: sqlite3.Connection) -> None:
    for pid, name in (("p1", "A"), ("p2", "B")):
        conn.execute(
            "INSERT INTO profiles(id,name,avatar,color,is_owner,pin_hash,created_at,updated_at)"
            " VALUES (?,?,'A','forest',0,NULL,?,?)",
            (pid, name, NOW, NOW),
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
    conn.execute(
        "INSERT INTO units(id,track_id,source_key,unit_type,source_order,first_seen_at,last_seen_at)"
        " VALUES ('u','t','c1','chapter',0,?,?)",
        (NOW, NOW),
    )


def _fill(conn: sqlite3.Connection, pid: str) -> None:
    """One row in every phase-5 table for profile ``pid``."""
    conn.execute(
        "INSERT INTO collections(profile_id,id,name,name_key,description,position,op_id,created_at,updated_at)"
        " VALUES (?,?,'Shounen','shounen',NULL,0,?,?,?)",
        (pid, f"c-{pid}", f"op-c-{pid}", NOW, NOW),
    )
    conn.execute(
        "INSERT INTO collection_items(profile_id,collection_id,work_id,position,added_at) VALUES (?,?,'w',0,?)",
        (pid, f"c-{pid}", NOW),
    )
    conn.execute(
        "INSERT INTO tags(profile_id,id,name,name_key,op_id,created_at,updated_at) VALUES (?,?,'Re-read','re-read',NULL,?,?)",
        (pid, f"t-{pid}", NOW, NOW),
    )
    conn.execute(
        "INSERT INTO work_tags(profile_id,tag_id,work_id,added_at) VALUES (?,?,'w',?)", (pid, f"t-{pid}", NOW)
    )
    conn.execute(
        "INSERT INTO work_notes(profile_id,work_id,body,revision,created_at,updated_at) VALUES (?,'w','note',1,?,?)",
        (pid, NOW, NOW),
    )
    conn.execute(
        "INSERT INTO bookmarks(profile_id,id,op_id,unit_id,work_id,locator_json,sort_key,label,created_at,updated_at)"
        ' VALUES (?,?,?,\'u\',\'w\',\'{"type":"pages","page_index":0,"page_count":4}\',0,NULL,?,?)',
        (pid, f"b-{pid}", f"op-b-{pid}", NOW, NOW),
    )
    conn.execute(
        "INSERT INTO highlights(profile_id,id,op_id,unit_id,work_id,anchor_json,sort_key,quote,note,created_at,updated_at)"
        " VALUES (?,?,?,'u','w','{}',0,'q',NULL,?,?)",
        (pid, f"h-{pid}", f"op-h-{pid}", NOW, NOW),
    )
    conn.execute(
        "INSERT INTO reading_history(profile_id,id,unit_id,work_id,started_at,ended_at,active_s,fraction_start,"
        "fraction_end,completed) VALUES (?,?,'u','w',?,?,60,0,0.5,0)",
        (pid, f"r-{pid}", NOW, LATER),
    )
    conn.execute(
        "INSERT INTO work_corrections(profile_id,work_id,title,title_key,content_type,reading_direction,updated_at)"
        " VALUES (?,'w','Fixed','fixed',NULL,NULL,?)",
        (pid, NOW),
    )
    conn.execute(
        "INSERT INTO smart_shelves(profile_id,id,op_id,name,name_key,query_json,position,created_at,updated_at)"
        " VALUES (?,?,?,'Unread','unread','{\"v\":1}',0,?,?)",
        (pid, f"s-{pid}", f"op-s-{pid}", NOW, NOW),
    )


def _count(conn: sqlite3.Connection, table: str, pid: str) -> int:
    return int(conn.execute(f"SELECT count(*) FROM {table} WHERE profile_id = ?", (pid,)).fetchone()[0])  # noqa: S608


def test_every_table_is_strict_and_keyed_by_profile_first(conn: sqlite3.Connection) -> None:
    for table in PHASE5_TABLES:
        sql = conn.execute(
            "SELECT sql FROM sqlite_master WHERE type='table' AND name=?", (table,)
        ).fetchone()[0]
        assert "STRICT" in sql, table
        pk = [r["name"] for r in conn.execute(f"PRAGMA table_info({table})") if r["pk"] == 1]  # noqa: S608
        assert pk == ["profile_id"], table  # profile_id is the first PK column (ARCHITECTURE 5.4 rule 1)


def test_two_profiles_hold_rows_on_the_same_work(conn: sqlite3.Connection) -> None:
    _fill(conn, "p1")
    _fill(conn, "p2")
    for table in PHASE5_TABLES:
        assert _count(conn, table, "p1") == 1 and _count(conn, table, "p2") == 1, table


def test_deleting_a_profile_cascades_only_its_rows(conn: sqlite3.Connection) -> None:
    _fill(conn, "p1")
    _fill(conn, "p2")
    conn.execute("DELETE FROM profiles WHERE id='p1'")
    for table in PHASE5_TABLES:
        assert _count(conn, table, "p1") == 0, table
        assert _count(conn, table, "p2") == 1, table
    assert conn.execute("SELECT count(*) FROM works").fetchone()[0] == 1  # shared rows stay (5.4 rule 4)


def test_deleting_a_collection_removes_its_items_not_the_work(conn: sqlite3.Connection) -> None:
    _fill(conn, "p1")
    conn.execute("DELETE FROM collections WHERE profile_id='p1' AND id='c-p1'")
    assert _count(conn, "collection_items", "p1") == 0
    assert conn.execute("SELECT count(*) FROM works").fetchone()[0] == 1


def test_deleting_a_tag_removes_its_links(conn: sqlite3.Connection) -> None:
    _fill(conn, "p1")
    conn.execute("DELETE FROM tags WHERE profile_id='p1' AND id='t-p1'")
    assert _count(conn, "work_tags", "p1") == 0


def test_clearing_history_touches_no_other_table(conn: sqlite3.Connection) -> None:
    """INV-23 at the schema level: no table references reading_history, so deleting it cascades nowhere."""
    _fill(conn, "p1")
    conn.execute("DELETE FROM reading_history WHERE profile_id='p1'")
    for table in PHASE5_TABLES:
        if table != "reading_history":
            assert _count(conn, table, "p1") == 1, table


def test_a_collection_item_cannot_point_at_another_profiles_collection(conn: sqlite3.Connection) -> None:
    _fill(conn, "p1")
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(
            "INSERT INTO collection_items(profile_id,collection_id,work_id,position,added_at)"
            " VALUES ('p2','c-p1','w',0,?)",
            (NOW,),
        )


def test_names_are_unique_per_profile_by_key(conn: sqlite3.Connection) -> None:
    _fill(conn, "p1")
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(
            "INSERT INTO tags(profile_id,id,name,name_key,created_at,updated_at)"
            " VALUES ('p1','t2','RE-READ','re-read',?,?)",
            (NOW, NOW),
        )
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(
            "INSERT INTO collections(profile_id,id,name,name_key,position,op_id,created_at,updated_at)"
            " VALUES ('p1','c2','shounen','shounen',1,'op-new',?,?)",
            (NOW, NOW),
        )


def test_operation_ids_are_unique_per_profile(conn: sqlite3.Connection) -> None:
    _fill(conn, "p1")
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(
            "INSERT INTO bookmarks(profile_id,id,op_id,unit_id,work_id,locator_json,sort_key,created_at,updated_at)"
            " VALUES ('p1','b2','op-b-p1','u','w','{}',0,?,?)",
            (NOW, NOW),
        )
    # another profile may reuse the same op id (they are client-generated)
    conn.execute(
        "INSERT INTO bookmarks(profile_id,id,op_id,unit_id,work_id,locator_json,sort_key,created_at,updated_at)"
        " VALUES ('p2','b3','op-b-p1','u','w','{}',0,?,?)",
        (NOW, NOW),
    )


@pytest.mark.parametrize(
    ("sql", "args"),
    [
        (
            "INSERT INTO work_corrections(profile_id,work_id,updated_at) VALUES ('p1','w',?)",
            (NOW,),
        ),  # a correction must correct something
        (
            "INSERT INTO work_corrections(profile_id,work_id,content_type,updated_at) VALUES ('p1','w','unknown',?)",
            (NOW,),
        ),
        (
            "INSERT INTO work_corrections(profile_id,work_id,title,title_key,updated_at) VALUES ('p1','w','X',NULL,?)",
            (NOW,),
        ),
        (
            "INSERT INTO reading_history(profile_id,id,unit_id,work_id,started_at,ended_at,active_s,completed)"
            " VALUES ('p1','r','u','w',?,?,0,0)",
            (LATER, NOW),
        ),  # ends before it starts
        (
            "INSERT INTO work_notes(profile_id,work_id,body,revision,created_at,updated_at) VALUES ('p1','w','',1,?,?)",
            (NOW, NOW),
        ),  # an empty note is no row
        (
            "INSERT INTO smart_shelves(profile_id,id,op_id,name,name_key,query_json,position,created_at,updated_at)"
            " VALUES ('p1','s','o','N','n','not json',0,?,?)",
            (NOW, NOW),
        ),
    ],
)
def test_checks_refuse_bad_rows(conn: sqlite3.Connection, sql: str, args: tuple[str, ...]) -> None:
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(sql, args)


def test_script_names_only_phase_1_tables_and_its_own() -> None:
    """Self-contained: references nothing from phase 3 (0004) or phase 4 (0005)."""
    text = SCRIPT.read_text(encoding="utf-8")
    code = "\n".join(line.split("--", 1)[0] for line in text.splitlines())
    referenced = set(re.findall(r"REFERENCES\s+(\w+)", code))
    assert referenced <= PHASE1_TABLES | set(PHASE5_TABLES)
    created = set(re.findall(r"CREATE TABLE (\w+)", code))
    assert created == set(PHASE5_TABLES)


def drop_organise(conn: sqlite3.Connection) -> None:
    """Back to a pre-phase-5 database (used by the older migration tests that rewind the schema)."""
    drop_accounts(conn)  # 0007 came after
    for table in PHASE5_TABLES:
        conn.execute(f"DROP TABLE IF EXISTS {table}")  # noqa: S608
    conn.execute("DELETE FROM schema_migrations WHERE version = 6")


def test_applies_on_a_phase_2_database(tmp_path: Path) -> None:
    db, snaps = tmp_path / "db" / "oneshelf.db", tmp_path / "snaps"
    migrate(db, snaps)
    c = connect(db)
    drop_organise(c)
    c.commit()
    c.close()
    assert migrate(db, snaps) == latest_version()
    c = connect(db)
    for table in PHASE5_TABLES:
        assert c.execute(f"SELECT count(*) FROM {table}").fetchone()[0] == 0  # noqa: S608
    c.close()
