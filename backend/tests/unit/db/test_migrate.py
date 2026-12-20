import sqlite3
from collections.abc import Iterator
from pathlib import Path

import pytest

from oneshelf.db.connection import connect, transaction
from oneshelf.db.migrate import migrate, schema_version
from tests import factories
from tests.unit.db.migration_versions import latest_version
from tests.unit.db.test_migration_0006 import drop_organise

LATEST = latest_version()  # 0004 (phase 3), 0005 (phase 4) and 0006 (phase 5) merge in any order
PIN_HASH = "scrypt$15$8$1$salt$hash"


def now() -> str:
    return "2026-01-01T00:00:00.000Z"


@pytest.fixture(autouse=True)
def _close_connections(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    opened: list[sqlite3.Connection] = []
    real = connect

    def tracked(path: Path) -> sqlite3.Connection:
        c = real(path)
        opened.append(c)
        return c

    monkeypatch.setitem(globals(), "connect", tracked)
    yield
    for c in opened:
        c.close()


@pytest.fixture
def paths(tmp_path: Path) -> tuple[Path, Path]:
    return tmp_path / "db" / "oneshelf.db", tmp_path / "snapshots"


def insert_profile(conn: sqlite3.Connection, pid: str, name: str, *, owner: int, pin: str | None) -> None:
    conn.execute(
        "INSERT INTO profiles(id,name,avatar,color,is_owner,pin_hash,created_at,updated_at)"
        " VALUES (?,?,?,?,?,?,?,?)",
        (pid, name, "A", "forest", owner, pin, now(), now()),
    )


def test_fresh_db_reaches_latest_version_and_pragmas(paths: tuple[Path, Path]) -> None:
    db, snaps = paths
    assert migrate(db, snaps) == LATEST
    conn = connect(db)
    assert schema_version(conn) == LATEST
    assert conn.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
    assert conn.execute("PRAGMA foreign_keys").fetchone()[0] == 1
    assert conn.execute("PRAGMA synchronous").fetchone()[0] == 2
    conn.close()


def test_running_twice_is_noop_and_makes_no_snapshot(paths: tuple[Path, Path]) -> None:
    db, snaps = paths
    migrate(db, snaps)
    assert migrate(db, snaps) == LATEST
    assert not snaps.exists() or not list(snaps.iterdir())


def test_database_newer_than_code_is_refused(paths: tuple[Path, Path]) -> None:
    db, snaps = paths
    migrate(db, snaps)
    conn = connect(db)
    conn.execute("INSERT INTO schema_migrations(version,name,applied_at) VALUES (99,'future',?)", (now(),))
    conn.close()
    with pytest.raises(RuntimeError, match="newer"):
        migrate(db, snaps)


def test_snapshot_written_before_migrating_non_empty_db(paths: tuple[Path, Path], tmp_path: Path) -> None:
    db, snaps = paths
    db.parent.mkdir(parents=True)
    legacy = sqlite3.connect(db)
    legacy.execute("CREATE TABLE something(x)")
    legacy.execute("INSERT INTO something VALUES (1)")
    legacy.commit()
    legacy.close()
    migrate(db, snaps)
    files = list(snaps.iterdir())
    assert len(files) == 1
    snap = sqlite3.connect(files[0])
    assert snap.execute("SELECT x FROM something").fetchone()[0] == 1
    snap.close()


def test_second_owner_rejected(paths: tuple[Path, Path]) -> None:
    db, snaps = paths
    migrate(db, snaps)
    conn = connect(db)
    insert_profile(conn, "1", "Owner", owner=1, pin=PIN_HASH)
    with pytest.raises(sqlite3.IntegrityError):
        insert_profile(conn, "2", "Owner2", owner=1, pin=PIN_HASH)


def test_owner_without_pin_rejected(paths: tuple[Path, Path]) -> None:
    db, snaps = paths
    migrate(db, snaps)
    conn = connect(db)
    with pytest.raises(sqlite3.IntegrityError):
        insert_profile(conn, "1", "Owner", owner=1, pin=None)


def test_pin_hash_must_start_with_scrypt(paths: tuple[Path, Path]) -> None:
    db, snaps = paths
    migrate(db, snaps)
    conn = connect(db)
    with pytest.raises(sqlite3.IntegrityError):
        insert_profile(conn, "1", "Owner", owner=1, pin=factories.random_pin(4))


def test_member_without_pin_accepted(paths: tuple[Path, Path]) -> None:
    db, snaps = paths
    migrate(db, snaps)
    conn = connect(db)
    insert_profile(conn, "m", "Member", owner=0, pin=None)
    assert conn.execute("SELECT count(*) FROM profiles").fetchone()[0] == 1


def test_content_rating_check(paths: tuple[Path, Path]) -> None:
    db, snaps = paths
    migrate(db, snaps)
    conn = connect(db)
    sql = "INSERT INTO works(id,title,content_rating,search_key,created_at,updated_at) VALUES (?,?,?,?,?,?)"
    conn.execute(sql, ("w1", "T", "safe", "t", now(), now()))
    conn.execute(sql, ("w2", "T", None, "t", now(), now()))
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(sql, ("w3", "T", "adult", "t", now(), now()))


def test_transaction_commits_and_rolls_back(paths: tuple[Path, Path]) -> None:
    db, snaps = paths
    migrate(db, snaps)
    conn = connect(db)
    with transaction(conn):
        insert_profile(conn, "m1", "One", owner=0, pin=None)
    with pytest.raises(ValueError, match="boom"), transaction(conn):
        insert_profile(conn, "m2", "Two", owner=0, pin=None)
        raise ValueError("boom")
    assert [r[0] for r in conn.execute("SELECT id FROM profiles")] == ["m1"]


def test_0002_turns_legacy_reader_defaults_into_auto_and_keeps_explicit_choices(
    paths: tuple[Path, Path],
) -> None:
    db, snaps = paths
    migrate(db, snaps)
    conn = connect(db)
    for pid, value in (
        ("p1", '{"mode":"vertical","direction":"rtl","fit":"width"}'),  # the old defaults, stored whole
        ("p2", '{"mode":"paged","direction":"auto","fit":"height"}'),  # explicit choices
        ("p3", '{"mode":"auto","direction":"auto","fit":"auto"}'),  # already new
        ("p4", '{"direction":"rtl"}'),  # no mode/fit key: must stay without one (never "mode": null)
        ("p5", '{"fit":"width"}'),  # only the key that exists is rewritten
    ):
        insert_profile(conn, pid, pid, owner=0, pin=None)
        conn.execute(
            "INSERT INTO profile_settings(profile_id,key,value_json,updated_at) VALUES (?,?,?,?)",
            (pid, "reader_pages", value, now()),
        )
    conn.execute(
        "INSERT INTO profile_settings VALUES ('p1','reader_book','{\"theme\":\"dark\"}',?)", (now(),)
    )
    drop_organise(conn)  # phase 5 (0006) first, then
    conn.execute("DROP TABLE track_preferences")  # back to a version-1 database
    for table in (
        "notifications",
        "release_units",
        "release_batches",
        "catalog_trust",
        "track_watch",
        "follows",
    ):
        conn.execute(f"DROP TABLE {table}")  # the 0005 tables
    for table in ("household_settings", "file_jobs", "file_ops", "local_files", "storage_roots"):
        conn.execute(f"DROP TABLE {table}")  # the 0004 tables (file_jobs and local_files reference units)
    conn.execute("DELETE FROM schema_migrations WHERE version >= 2")
    conn.commit()
    conn.close()
    assert migrate(db, snaps) == LATEST
    conn = connect(db)
    rows = dict(conn.execute("SELECT profile_id, value_json FROM profile_settings WHERE key='reader_pages'"))
    import json

    assert json.loads(rows["p1"]) == {"mode": "auto", "direction": "rtl", "fit": "auto"}
    assert json.loads(rows["p2"]) == {"mode": "paged", "direction": "auto", "fit": "height"}
    assert json.loads(rows["p3"]) == {"mode": "auto", "direction": "auto", "fit": "auto"}
    assert json.loads(rows["p4"]) == {"direction": "rtl"}
    assert json.loads(rows["p5"]) == {"fit": "auto"}
    assert conn.execute("SELECT value_json FROM profile_settings WHERE key='reader_book'").fetchone()[0] == (
        '{"theme":"dark"}'
    )
    conn.close()
