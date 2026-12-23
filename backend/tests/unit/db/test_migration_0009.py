"""0009_account_limits.sql: two new tables, nothing existing changed, and what is known about old downloads kept."""

from __future__ import annotations

from pathlib import Path

from oneshelf.db.connection import connect
from oneshelf.db.migrate import MIGRATIONS_DIR, migrate
from oneshelf.files import limits_repo
from tests import factories

NOW = "2026-12-01T00:00:00.000Z"


def test_a_version_8_library_survives_and_known_downloads_are_attributed(tmp_path: Path) -> None:
    db, snaps = tmp_path / "db" / "oneshelf.db", tmp_path / "snaps"
    migrate(db, snaps)
    c = connect(db)
    c.execute("DROP TABLE download_accounts")
    c.execute("DROP TABLE account_limits")
    c.execute("DELETE FROM schema_migrations WHERE version = 9")
    factories.make_owner(c)
    friend = factories.make_profile(c, name="Friend")
    child = factories.make_profile(c, name="Child")
    c.execute("UPDATE profiles SET created_by = ? WHERE id = ?", (friend.id, child.id))
    work = factories.make_work(c)
    units = factories.make_units(c, factories.make_track(c, work.id).id, 2)
    for n, u in enumerate(units):
        c.execute(
            "INSERT INTO local_files(unit_id, rel_path, format, size_bytes, sha256, origin, created_at)"
            " VALUES (?, ?, 'cbz', 100, ?, 'download', ?)",
            (u.id, f"f{n}.cbz", "0" * 64, NOW),
        )
    c.execute(
        "INSERT INTO file_jobs(id, kind, unit_id, requested_by, state, created_at, updated_at)"
        " VALUES ('j', 'download', ?, ?, 'done', ?, ?)",
        (units[0].id, child.id, NOW, NOW),
    )
    c.commit()
    c.close()

    migrate(db, snaps)

    c = connect(db)
    rows = {r[0]: r[1] for r in c.execute("SELECT unit_id, account_id FROM download_accounts")}
    assert rows == {
        units[0].id: friend.id
    }  # the child's file counts with the friend; the other's job is gone
    assert limits_repo.used(c, friend.id) == (1, 100)
    assert c.execute("SELECT count(*) FROM local_files").fetchone()[0] == 2
    assert c.execute("SELECT count(*) FROM account_limits").fetchone()[0] == 0
    assert c.execute("PRAGMA foreign_key_check").fetchall() == []
    c.close()


def test_the_script_only_adds() -> None:
    script = next(MIGRATIONS_DIR.glob("0009_*.sql")).read_text(encoding="utf-8")
    code = "\n".join(line.split("--", 1)[0] for line in script.splitlines()).upper()
    for word in ("DROP ", "DELETE FROM", "ALTER ", "RENAME", "UPDATE "):
        assert word not in code
