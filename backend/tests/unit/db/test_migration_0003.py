"""0003_track_preferences: per-profile preferred scanlation groups (phase-2 plan 4.4)."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from pathlib import Path

import pytest

from oneshelf.db.connection import connect
from oneshelf.db.migrate import migrate
from tests.unit.db.migration_versions import latest_version
from tests.unit.db.test_migration_0006 import drop_organise

NOW = "2026-01-01T00:00:00.000Z"


@pytest.fixture
def conn(tmp_path: Path) -> Iterator[sqlite3.Connection]:
    db = tmp_path / "db" / "oneshelf.db"
    migrate(db, tmp_path / "snaps")
    c = connect(db)
    yield c
    c.close()


def _seed(conn: sqlite3.Connection) -> None:
    conn.execute(
        "INSERT INTO profiles(id,name,avatar,color,is_owner,pin_hash,created_at,updated_at)"
        " VALUES ('p1','A','A','forest',0,NULL,?,?)",
        (NOW, NOW),
    )
    conn.execute("INSERT INTO sources(id,enabled,settings_json,updated_at) VALUES ('s',1,'{}',?)", (NOW,))
    conn.execute(
        "INSERT INTO works(id,title,content_type,search_key,created_at,updated_at)"
        " VALUES ('w','T','manga','t',?,?)",
        (NOW, NOW),
    )
    conn.execute(
        "INSERT INTO tracks(id,work_id,source_id,source_key,language,title,created_at,updated_at)"
        " VALUES ('t','w','s','k','en','T',?,?)",
        (NOW, NOW),
    )


def test_table_exists_with_defaults(conn: sqlite3.Connection) -> None:
    _seed(conn)
    conn.execute("INSERT INTO track_preferences(profile_id,track_id,updated_at) VALUES ('p1','t',?)", (NOW,))
    row = conn.execute("SELECT preferred_groups_json FROM track_preferences").fetchone()
    assert row[0] == "[]"


def test_invalid_json_is_rejected(conn: sqlite3.Connection) -> None:
    _seed(conn)
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(
            "INSERT INTO track_preferences VALUES ('p1','t','not json',?)",
            (NOW,),
        )


def test_deleting_a_profile_cascades(conn: sqlite3.Connection) -> None:
    _seed(conn)
    conn.execute("INSERT INTO track_preferences VALUES ('p1','t','[\"A\"]',?)", (NOW,))
    conn.execute("DELETE FROM profiles WHERE id='p1'")
    assert conn.execute("SELECT count(*) FROM track_preferences").fetchone()[0] == 0


def test_applies_on_a_phase_1_database(tmp_path: Path) -> None:
    db, snaps = tmp_path / "db" / "oneshelf.db", tmp_path / "snaps"
    migrate(db, snaps)
    c = connect(db)
    drop_organise(c)  # phase 5 (0006) rewound first
    for table in (
        "notifications",
        "release_units",
        "release_batches",
        "catalog_trust",
        "track_watch",
        "follows",
    ):
        c.execute(f"DROP TABLE {table}")  # the 0005 tables
    for table in ("household_settings", "file_jobs", "file_ops", "local_files", "storage_roots"):
        c.execute(f"DROP TABLE {table}")  # the 0004 tables
    c.execute("DROP TABLE track_preferences")  # a phase-1 (version 2) database
    c.execute("DELETE FROM schema_migrations WHERE version >= 3")
    c.commit()
    c.close()
    assert migrate(db, snaps) == latest_version()  # later migrations re-apply on top
    c = connect(db)
    assert c.execute("SELECT count(*) FROM track_preferences").fetchone()[0] == 0
    c.close()
