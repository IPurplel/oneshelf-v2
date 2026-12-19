"""P3-5 exit criterion: two profiles with shelves and progress -> backup -> restore into a scratch dir -> a
scratch instance serves both profiles' shelves and progress unchanged. Plus the CLI's refusals."""

from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from oneshelf import cli
from oneshelf.api.deps import SESSION_COOKIE
from oneshelf.app import create_app
from oneshelf.config import Config
from oneshelf.core import clock
from oneshelf.db.connection import connect
from oneshelf.files import backup as bk
from oneshelf.profiles.models import ProfileRow
from oneshelf.sources.fake import FakeAdapter
from oneshelf.sources.registry_core import SimpleRegistry
from tests import factories
from tests.unit.files.fake_roots import FakeRoots


def _progress_body(page: int) -> dict[str, Any]:
    return {
        "base_revision": 0,
        "locator": {"type": "pages", "page_index": page, "page_count": 6},
        "fraction": 0.5,
        "client_id": "t",
    }


def _view(
    client: TestClient, profile_ids: dict[str, ProfileRow], conn: Any, unit_of: dict[str, str]
) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for name, p in profile_ids.items():
        token = factories.make_session(conn, p.id, pin_verified_at=clock.now_iso())
        client.cookies.clear()
        client.cookies.set(SESSION_COOKIE, token)
        shelf = client.get("/api/shelf").json()
        prog = client.get(f"/api/progress/units/{unit_of[name]}").json()
        out[name] = (shelf, prog)
    return out


def test_restore_serves_both_profiles_unchanged(
    client: TestClient, conn: Any, config: Config, owner: ProfileRow, member: ProfileRow, tmp_path: Path
) -> None:
    work = factories.make_work(conn, title="Restorable")
    track = factories.make_track(conn, work.id)
    units = factories.make_units(conn, track.id, 2)
    unit_of = {"owner": units[0].id, "member": units[1].id}
    for p in (owner, member):
        conn.execute(
            "INSERT INTO shelf_entries(profile_id, work_id, added_at, updated_at) VALUES (?,?,?,?)",
            (p.id, work.id, clock.now_iso(), clock.now_iso()),
        )
        token = factories.make_session(conn, p.id, pin_verified_at=clock.now_iso())
        client.cookies.clear()
        client.cookies.set(SESSION_COOKIE, token)
        uid = unit_of["owner" if p.id == owner.id else "member"]
        assert client.put(f"/api/progress/units/{uid}", json=_progress_body(2)).status_code == 200
    profiles = {"owner": owner, "member": member}
    live = _view(client, profiles, conn, unit_of)

    roots = FakeRoots(tmp_path / "bk")
    item = bk.run_backup(config, roots)  # type: ignore[arg-type]
    scratch = tmp_path / "scratch"
    assert cli.restore_backup(config, roots.backup_dir / item.name, scratch) == scratch / "oneshelf.db"

    scratch_cfg = Config(data_dir=scratch, ram_cache_bytes=64 * 2**20)
    app = create_app(scratch_cfg, registry=SimpleRegistry([FakeAdapter()]))
    with TestClient(app, base_url="http://127.0.0.1", client=("127.0.0.1", 50000)) as c2:
        c = connect(scratch_cfg.db_path)
        try:
            assert c.execute("SELECT count(*) FROM sessions").fetchone()[0] == 0  # restored without sessions
            restored = _view(c2, profiles, c, unit_of)
        finally:
            c.close()
    assert restored == live
    assert live["owner"][0]["items"] and live["owner"][1]["fraction"] == 0.5


def test_restore_refuses_a_non_empty_dir_and_the_live_data_dir(
    conn: Any, config: Config, tmp_path: Path
) -> None:
    factories.make_profile(conn, name="Owner", is_owner=True)
    roots = FakeRoots(tmp_path / "bk")
    item = bk.run_backup(config, roots)  # type: ignore[arg-type]
    path = roots.backup_dir / item.name
    busy = tmp_path / "busy"
    busy.mkdir()
    (busy / "x").write_text("x")
    with pytest.raises(cli.CliError, match="not empty"):
        cli.restore_backup(config, path, busy)
    with pytest.raises(cli.CliError, match="live data"):
        cli.restore_backup(config, path, config.data_dir)
    empty_live = config.data_dir / "sub"
    with pytest.raises(cli.CliError, match="live data"):
        cli.restore_backup(config, path, empty_live)
    assert not (busy / "oneshelf.db").exists() and not empty_live.exists()
    ok = tmp_path / "fresh"
    ok.mkdir()
    cli.restore_backup(config, path, ok)  # an existing empty dir is fine
    assert (ok / "oneshelf.db").exists() and not list(ok.glob("*.part"))


def test_verify_reports_counts_and_refuses_bad_files(
    conn: Any, config: Config, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    factories.make_profile(conn, name="Owner", is_owner=True)
    roots = FakeRoots(tmp_path / "bk")
    item = bk.run_backup(config, roots)  # type: ignore[arg-type]
    path = roots.backup_dir / item.name
    assert cli.main(["verify-backup", str(path)]) == 0
    out = capsys.readouterr().out
    assert "integrity: ok" in out and "profiles: 1" in out
    assert "scrypt" not in out  # hashes are never printed

    garbage = tmp_path / "garbage.db"
    garbage.write_bytes(b"this is not sqlite" * 100)
    assert cli.main(["verify-backup", str(garbage)]) == 1
    assert cli.main(["verify-backup", str(tmp_path / "missing.db")]) == 1

    newer = tmp_path / "newer.db"
    c = sqlite3.connect(path)
    c.close()
    newer.write_bytes(path.read_bytes())
    n = sqlite3.connect(newer)
    n.execute("INSERT INTO schema_migrations(version, name, applied_at) VALUES (999, 'future', 'x')")
    n.commit()
    n.close()
    assert cli.main(["verify-backup", str(newer)]) == 1
    assert "newer than this code" in capsys.readouterr().out

    side = path.with_suffix(".json")
    side.write_text(side.read_text().replace(str(item.size_bytes), "1", 1))
    assert cli.main(["verify-backup", str(path)]) == 1  # sidecar mismatch


def test_main_restore_command_end_to_end(
    conn: Any, config: Config, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    factories.make_profile(conn, name="Owner", is_owner=True)
    roots = FakeRoots(tmp_path / "bk")
    item = bk.run_backup(config, roots)  # type: ignore[arg-type]
    monkeypatch.setenv("ONESHELF_DATA_DIR", str(config.data_dir))
    target = tmp_path / "out"
    assert cli.main(["restore-backup", str(roots.backup_dir / item.name), "--into", str(target)]) == 0
    assert (target / "oneshelf.db").exists()
    assert cli.main(["restore-backup", str(roots.backup_dir / item.name), "--into", str(target)]) == 1
