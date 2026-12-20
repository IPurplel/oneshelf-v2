"""0004_files: storage roots, local files, the commit journal, download/import jobs, household settings."""

from __future__ import annotations

import shutil
import sqlite3
from collections.abc import Iterator
from pathlib import Path

import pytest

from oneshelf.db import migrate as migrate_mod
from oneshelf.db.connection import connect
from oneshelf.db.migrate import migrate, schema_version
from tests import factories
from tests.unit.db.migration_versions import latest_version

NOW = "2026-01-01T00:00:00.000Z"


@pytest.fixture
def conn(tmp_path: Path) -> Iterator[sqlite3.Connection]:
    db = tmp_path / "db" / "oneshelf.db"
    migrate(db, tmp_path / "snaps")
    c = connect(db)
    yield c
    c.close()


def _unit(conn: sqlite3.Connection) -> str:
    work = factories.make_work(conn)
    track = factories.make_track(conn, work.id)
    return factories.make_units(conn, track.id, 1)[0].id


def _job(
    conn: sqlite3.Connection, jid: str, unit_id: str | None, state: str, requested_by: str | None = None
) -> None:
    conn.execute(
        "INSERT INTO file_jobs(id,kind,unit_id,requested_by,state,created_at,updated_at)"
        " VALUES (?,'download',?,?,?,?,?)",
        (jid, unit_id, requested_by, state, NOW, NOW),
    )


def test_applies_on_a_phase_2_database_after_a_snapshot(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    phase2 = tmp_path / "phase2-migrations"
    phase2.mkdir()
    for p in migrate_mod.MIGRATIONS_DIR.glob("000[123]_*.sql"):
        shutil.copy(p, phase2 / p.name)
    db, snaps = tmp_path / "db" / "oneshelf.db", tmp_path / "snaps"
    with monkeypatch.context() as m:
        m.setattr(migrate_mod, "MIGRATIONS_DIR", phase2)
        assert migrate(db, snaps) == 3
    c = connect(db)
    c.execute(
        "INSERT INTO profiles(id,name,avatar,color,is_owner,created_at,updated_at) VALUES ('p','A','A','forest',0,?,?)",
        (NOW, NOW),
    )
    c.close()
    assert migrate(db, snaps) == latest_version()  # 0004 and every later migration
    assert [p.name for p in snaps.glob("oneshelf-v3-*.db")] != []  # snapshot of the phase-2 database first
    c = connect(db)
    assert schema_version(c) == latest_version()
    assert c.execute("SELECT COUNT(*) FROM profiles").fetchone()[0] == 1
    tables = {r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert {"storage_roots", "local_files", "file_ops", "file_jobs", "household_settings"} <= tables
    c.close()


def test_one_active_download_per_unit_until_done(conn: sqlite3.Connection) -> None:
    unit = _unit(conn)
    _job(conn, "j1", unit, "queued")
    with pytest.raises(sqlite3.IntegrityError):
        _job(conn, "j2", unit, "running")
    conn.execute("UPDATE file_jobs SET state='waiting' WHERE id='j1'")
    with pytest.raises(sqlite3.IntegrityError):
        _job(conn, "j2", unit, "queued")
    conn.execute("UPDATE file_jobs SET state='done' WHERE id='j1'")
    _job(conn, "j2", unit, "queued")  # allowed once the first is done
    _job(conn, "j3", unit, "failed")  # finished states never collide


def test_imports_are_not_limited_by_the_unique_index(conn: sqlite3.Connection) -> None:
    for i in range(3):
        conn.execute(
            "INSERT INTO file_jobs(id,kind,state,created_at,updated_at) VALUES (?, 'import','queued',?,?)",
            (f"i{i}", NOW, NOW),
        )


def test_deleting_a_profile_nulls_requested_by(conn: sqlite3.Connection) -> None:
    pid = factories.make_profile(conn).id
    _job(conn, "j1", _unit(conn), "done", requested_by=pid)
    conn.execute("DELETE FROM profiles WHERE id = ?", (pid,))
    assert conn.execute("SELECT requested_by FROM file_jobs WHERE id='j1'").fetchone()[0] is None


@pytest.mark.parametrize(
    "sql",
    [
        "INSERT INTO storage_roots VALUES ('elsewhere','x','t')",
        "INSERT INTO file_jobs(id,kind,state,created_at,updated_at) VALUES ('a','sync','queued','t','t')",
        "INSERT INTO file_jobs(id,kind,state,created_at,updated_at) VALUES ('a','download','paused','t','t')",
        "INSERT INTO file_jobs(id,kind,state,wait_reason,created_at,updated_at) VALUES ('a','download','waiting','nap','t','t')",
        "INSERT INTO file_ops(id,op,unit_id,rel_path,created_at) VALUES ('a','move','u','p','t')",
        "INSERT INTO household_settings VALUES ('k','not json','t')",
    ],
)
def test_checks_reject_bad_values(conn: sqlite3.Connection, sql: str) -> None:
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(sql)


def test_local_files_constraints(conn: sqlite3.Connection) -> None:
    unit = _unit(conn)
    good = (unit, "library/a.cbz", "cbz", 10, "a" * 64, 3, "{}", "download", NOW)
    ins = (
        "INSERT INTO local_files(unit_id,rel_path,format,size_bytes,sha256,page_count,meta_json,origin,created_at)"
        " VALUES (?,?,?,?,?,?,?,?,?)"
    )
    for bad in (
        (unit, "library/a.cbz", "rar", 10, "a" * 64, 3, "{}", "download", NOW),
        (unit, "library/a.cbz", "cbz", 0, "a" * 64, 3, "{}", "download", NOW),
        (unit, "library/a.cbz", "cbz", 10, "short", 3, "{}", "download", NOW),
        (unit, "library/a.cbz", "cbz", 10, "a" * 64, 0, "{}", "download", NOW),
        (unit, "library/a.cbz", "cbz", 10, "a" * 64, 3, "{", "download", NOW),
        (unit, "library/a.cbz", "cbz", 10, "a" * 64, 3, "{}", "scan", NOW),
        ("no-such-unit", "library/a.cbz", "cbz", 10, "a" * 64, 3, "{}", "download", NOW),
    ):
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(ins, bad)
    conn.execute(ins, good)
    other = _unit(conn)
    with pytest.raises(sqlite3.IntegrityError):  # rel_path is unique
        conn.execute(ins, (other, *good[1:]))
