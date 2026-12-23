"""0007_accounts: nothing of anyone's is lost, and nothing changes until the owner turns accounts on."""

from __future__ import annotations

import sqlite3
from pathlib import Path

from oneshelf.db.connection import connect
from oneshelf.db.migrate import MIGRATIONS_DIR, migrate
from tests import factories

SCRIPT = MIGRATIONS_DIR / "0007_accounts.sql"
COLUMNS = ("username", "username_key", "password_hash", "password_temp", "can_add_people", "created_by")


def drop_accounts(conn: sqlite3.Connection) -> None:
    """Back to a version-6 database (used by the older migration tests that rewind the schema)."""
    conn.execute("DROP TABLE IF EXISTS device_accounts")
    for index in ("profiles_username_uq", "profiles_created_by", "profiles_name_uq"):
        conn.execute(f"DROP INDEX {index}")
    for column in COLUMNS:
        conn.execute(f"ALTER TABLE profiles DROP COLUMN {column}")  # noqa: S608
    conn.execute("CREATE UNIQUE INDEX profiles_name_uq ON profiles(lower(name))")
    conn.execute("DELETE FROM schema_migrations WHERE version = 7")


def _dump(conn: sqlite3.Connection, tables: list[str]) -> dict[str, list[tuple[object, ...]]]:
    return {t: sorted(map(tuple, conn.execute(f"SELECT * FROM {t}")), key=repr) for t in tables}  # noqa: S608


def test_a_version_6_library_survives_unchanged(tmp_path: Path) -> None:
    db, snaps = tmp_path / "db" / "oneshelf.db", tmp_path / "snaps"
    migrate(db, snaps)
    c = connect(db)
    drop_accounts(c)
    owner, _ = factories.make_owner(c)
    brother = factories.make_profile(c, name="Brother")
    factories.make_session(c, brother.id)
    factories.make_session(c, None)
    work = factories.make_work(c)
    unit = factories.make_units(c, factories.make_track(c, work.id).id, 1)[0]
    now = "2026-12-01T00:00:00.000Z"
    c.execute(
        "INSERT INTO shelf_entries(profile_id,work_id,added_at,updated_at) VALUES (?,?,?,?)",
        (brother.id, work.id, now, now),
    )
    c.execute(
        "INSERT INTO reading_state(profile_id,unit_id,work_id,state,fraction,revision,updated_at) VALUES (?,?,?,'partial',0.4,3,?)",
        (brother.id, unit.id, work.id, now),
    )
    tables = [
        r[0]
        for r in c.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")
        if r[0] not in ("profiles", "schema_migrations")
    ]
    before, people = (
        _dump(c, tables),
        sorted(map(tuple, c.execute("SELECT id, name, pin_hash FROM profiles"))),
    )
    c.commit()
    c.close()

    migrate(db, snaps)

    c = connect(db)
    assert _dump(c, tables) == before
    assert sorted(map(tuple, c.execute("SELECT id, name, pin_hash FROM profiles"))) == people
    row = c.execute(
        "SELECT count(*) FROM profiles WHERE password_hash IS NULL AND created_by IS NULL"
    ).fetchone()
    assert row[0] == 2
    assert [r[0] for r in c.execute("SELECT profile_id FROM device_accounts")] == [brother.id]
    assert c.execute("PRAGMA foreign_key_check").fetchall() == []
    c.close()
    assert any(snaps.iterdir()), "a snapshot is taken before the migration"


def test_the_script_neither_rebuilds_nor_deletes() -> None:
    code = "\n".join(
        line.split("--", 1)[0] for line in SCRIPT.read_text(encoding="utf-8").splitlines()
    ).upper()
    for word in ("DROP TABLE", "DELETE FROM", "RENAME", "UPDATE PROFILES"):
        assert word not in code
