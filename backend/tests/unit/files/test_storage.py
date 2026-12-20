"""Storage roots: markers, unavailable-not-deleted (INV-18), the data-root guard, adopt (plan 4.3 "Roots")."""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

import pytest

from oneshelf.config import Config
from oneshelf.db.connection import connect
from oneshelf.db.migrate import migrate
from oneshelf.files import content_repo
from oneshelf.files.local_index import LocalIndex
from oneshelf.files.storage import AdoptRefused, StorageRoots
from oneshelf.files.types import LocalFile
from oneshelf.settings import defaults
from tests import factories
from tests.unit.files.conftest import track


@dataclass
class Env:
    config: Config
    conn: sqlite3.Connection
    root: Path

    def roots(self) -> StorageRoots:
        return StorageRoots.open(self.config, self.conn)


def build_env(tmp_path: Path) -> Env:
    config = Config(data_dir=tmp_path / "data", content_dir_override=tmp_path / "disk3" / "content")
    migrate(config.db_path, config.snapshots_dir)
    return Env(config, track(connect(config.db_path)), tmp_path)


@pytest.fixture
def env(tmp_path: Path) -> Iterator[Env]:
    e = build_env(tmp_path)
    yield e
    e.conn.close()


def marker_of(path: Path) -> dict[str, str]:
    return json.loads((path / defaults.ROOT_MARKER_NAME).read_text())


def test_first_start_writes_markers_for_data_and_cache(env: Env) -> None:
    roots = env.roots()
    for kind, path in (("data", env.config.data_dir), ("cache", env.config.cache_dir)):
        m = marker_of(path)
        assert m["kind"] == kind and m["root_id"] and m["install_id"]
        assert roots.status(kind).state == "ok" and roots.status(kind).root_id == m["root_id"]  # type: ignore[arg-type]
    rows = {r["kind"]: r["root_id"] for r in env.conn.execute("SELECT kind, root_id FROM storage_roots")}
    assert set(rows) == {"data", "cache"}
    # content and backup are written at first use, not at startup
    assert roots.status("content").state == "unadopted"
    assert not (env.config.content_dir / defaults.ROOT_MARKER_NAME).exists()
    install = env.conn.execute("SELECT value FROM app_meta WHERE key = 'install_id'").fetchone()[0]
    assert install == marker_of(env.config.data_dir)["install_id"]


def test_second_start_keeps_the_same_ids(env: Env) -> None:
    first = env.roots()
    ids = {k: first.status(k).root_id for k in ("data", "cache")}  # type: ignore[arg-type]
    second = env.roots()
    assert {k: second.status(k).root_id for k in ("data", "cache")} == ids  # type: ignore[arg-type]


def test_content_marker_is_written_at_first_use(env: Env) -> None:
    roots = env.roots()
    roots.ensure_marker("content")
    assert roots.status("content").state == "ok"
    assert marker_of(env.config.content_dir)["kind"] == "content"
    assert roots.status("content").root_id == marker_of(env.config.content_dir)["root_id"]


def _local_row(env: Env, unit_id: str) -> LocalFile:
    entry = LocalFile(
        unit_id, "library/s/w [aaaaaaaa]/c [bbbbbbbb].cbz", "cbz", 10, "ab" * 32, ("0001.jpg",), 1, "download",
        "2026-01-01T00:00:00.000Z",
    )  # fmt: skip
    content_repo.insert_local_file(env.conn, entry)
    return entry


def test_unmounted_content_root_is_unavailable_not_deleted(env: Env) -> None:
    """Review focus 1 / INV-18: the disk disappears, its mount point is an empty folder."""
    roots = env.roots()
    roots.ensure_marker("content")
    work = factories.make_work(env.conn)
    unit = factories.make_units(env.conn, factories.make_track(env.conn, work.id).id, 1)[0]
    entry = _local_row(env, unit.id)
    book = env.config.content_dir / entry.rel_path
    book.parent.mkdir(parents=True)
    book.write_bytes(b"x" * 10)
    env.conn.execute(
        "INSERT INTO file_ops(id, op, unit_id, rel_path, created_at) VALUES ('op1','delete',?,?,'t')",
        (unit.id, entry.rel_path),
    )
    index = LocalIndex.load(env.conn)
    states: list[str] = []
    roots.start_recheck(lambda s: (states.append(s), index.set_root_state(s)))  # type: ignore[func-returns-value]
    assert index.usable(unit.id) is not None

    # unmount: the folder is emptied (marker gone), our test keeps the bytes aside
    saved = env.config.content_dir.with_name("saved")
    env.config.content_dir.rename(saved)
    env.config.content_dir.mkdir()
    roots.recheck()
    assert roots.status("content").state == "unavailable"
    assert index.root_state == "unavailable" and index.usable(unit.id) is None
    assert index.get(unit.id) is not None  # remembered, not forgotten
    # nothing written to the empty mount point, nothing touched in the database
    assert list(env.config.content_dir.iterdir()) == []
    assert env.conn.execute("SELECT count(*) FROM local_files").fetchone()[0] == 1
    assert env.conn.execute("SELECT count(*) FROM file_ops").fetchone()[0] == 1
    roots.close()

    # the disk comes back: ok again after one recheck
    env.config.content_dir.rmdir()
    saved.rename(env.config.content_dir)
    roots.recheck()
    assert roots.status("content").state == "ok"
    assert (env.config.content_dir / entry.rel_path).read_bytes() == b"x" * 10


def test_recheck_thread_pushes_the_content_state(env: Env, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(defaults, "ROOT_RECHECK_S", 0.02)
    roots = env.roots()
    roots.ensure_marker("content")
    states: list[str] = []
    roots.start_recheck(states.append)  # type: ignore[arg-type]
    marker = env.config.content_dir / defaults.ROOT_MARKER_NAME
    saved = marker.read_text()
    marker.unlink()
    import time

    deadline = time.monotonic() + 3
    while "unavailable" not in states and time.monotonic() < deadline:
        time.sleep(0.01)
    assert "unavailable" in states
    marker.write_text(saved)
    deadline = time.monotonic() + 3
    while states[-1] != "ok" and time.monotonic() < deadline:
        time.sleep(0.01)
    assert states[-1] == "ok"
    roots.close()


def test_a_mount_point_with_a_foreign_marker_is_unavailable(env: Env) -> None:
    roots = env.roots()
    roots.ensure_marker("content")
    marker = env.config.content_dir / defaults.ROOT_MARKER_NAME
    data = json.loads(marker.read_text())
    data["root_id"] = "someone-else"
    marker.write_text(json.dumps(data))
    roots.recheck()
    assert roots.status("content").state == "unavailable"


def test_status_reports_disk_usage_without_writing(env: Env) -> None:
    roots = env.roots()
    s = roots.status("data")
    assert s.free_bytes and s.total_bytes and s.free_bytes <= s.total_bytes
    assert roots.status("content").free_bytes is not None  # nearest existing parent


def test_data_root_guard_refuses_a_fresh_library_next_to_old_content(tmp_path: Path) -> None:
    """A missing /data mount must never start as a new empty library."""
    old = build_env(tmp_path / "old")
    old_roots = old.roots()
    old_roots.ensure_marker("content")
    old.conn.close()
    # new empty data disk, same content disk
    config = Config(data_dir=tmp_path / "newdata", content_dir_override=old.config.content_dir)
    migrate(config.db_path, config.snapshots_dir)
    conn = connect(config.db_path)
    try:
        roots = StorageRoots.open(config, conn)
        assert roots.blocked_reason is not None and "adopt-root data" in roots.blocked_reason
        assert not (
            config.data_dir / defaults.ROOT_MARKER_NAME
        ).exists()  # nothing adopted behind the owner's back
        roots.adopt("data")
        assert roots.blocked_reason is None
        assert roots.status("data").state == "ok"
        assert roots.status("content").state == "ok"
    finally:
        conn.close()


def test_guard_does_not_block_an_existing_library_or_a_restart(env: Env) -> None:
    roots = env.roots()
    roots.ensure_marker("content")
    assert roots.blocked_reason is None
    assert env.roots().blocked_reason is None  # restart before any profile exists
    factories.make_profile(env.conn, is_owner=True)
    assert env.roots().blocked_reason is None


def test_phase2_upgrade_adopts_non_empty_data_and_cache(env: Env) -> None:
    env.config.cache_dir.mkdir(parents=True)
    (env.config.cache_dir / "old.bin").write_bytes(b"x")
    roots = env.roots()
    assert roots.status("cache").state == "ok"


def test_adopt_replaces_a_lost_content_disk_only_when_empty(env: Env) -> None:
    roots = env.roots()
    roots.ensure_marker("content")
    old_id = roots.status("content").root_id
    (env.config.content_dir / defaults.ROOT_MARKER_NAME).unlink()
    (env.config.content_dir / "junk.txt").write_text("not ours")
    roots.recheck()
    with pytest.raises(AdoptRefused):
        roots.adopt("content")  # not empty
    (env.config.content_dir / "junk.txt").unlink()
    st = roots.adopt("content")
    assert st.state == "ok" and st.root_id != old_id
    assert marker_of(env.config.content_dir)["root_id"] == st.root_id
    row = env.conn.execute("SELECT root_id FROM storage_roots WHERE kind='content'").fetchone()
    assert row[0] == st.root_id


def test_adopt_refuses_a_root_that_is_ok(env: Env) -> None:
    roots = env.roots()
    with pytest.raises(AdoptRefused):
        roots.adopt("data")


def test_adopt_unadopted_content_writes_the_marker(env: Env) -> None:
    roots = env.roots()
    assert roots.status("content").state == "unadopted"
    assert roots.adopt("content").state == "ok"


def test_backup_inside_content_never_creates_folders_while_content_is_gone(env: Env) -> None:
    from oneshelf.files.types import StorageUnavailable

    roots = env.roots()
    roots.ensure_marker("content")
    roots.ensure_marker("backup")
    assert roots.status("backup").state == "ok"
    saved = env.config.content_dir.with_name("saved")
    env.config.content_dir.rename(saved)
    env.config.content_dir.mkdir()
    roots.recheck()
    assert roots.status("backup").state == "unavailable"
    with pytest.raises(StorageUnavailable):
        roots.ensure_marker("backup")
    assert list(env.config.content_dir.iterdir()) == []


# ---- python -m oneshelf.cli adopt-root <kind> -----------------------------------------------------
def test_cli_adopt_root_data_after_the_guard_blocked(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    from oneshelf import cli

    old = build_env(tmp_path / "old")
    old.roots().ensure_marker("content")
    old.conn.close()
    config = Config(data_dir=tmp_path / "newdata", content_dir_override=old.config.content_dir)
    answers: list[str] = []

    def confirm(prompt: str) -> str:
        answers.append(prompt)
        return "yes"

    cli.adopt_root(config, "data", confirm=confirm, is_tty=lambda: True)
    out = capsys.readouterr().out
    assert "data" in out and str(config.data_dir) in out and answers  # says what will change, then asks
    conn = connect(config.db_path)
    try:
        roots = StorageRoots.open(config, conn)
        assert roots.blocked_reason is None and roots.status("data").state == "ok"
        assert roots.status("content").state == "ok"
    finally:
        conn.close()


def test_cli_adopt_root_declined_changes_nothing(env: Env) -> None:
    from oneshelf import cli

    roots = env.roots()
    roots.ensure_marker("content")
    (env.config.content_dir / defaults.ROOT_MARKER_NAME).unlink()
    with pytest.raises(cli.CliError):
        cli.adopt_root(env.config, "content", confirm=lambda p: "no", is_tty=lambda: True)
    assert not (env.config.content_dir / defaults.ROOT_MARKER_NAME).exists()


def test_cli_adopt_root_refuses_a_non_empty_folder_and_a_non_tty(env: Env) -> None:
    from oneshelf import cli

    roots = env.roots()
    roots.ensure_marker("content")
    (env.config.content_dir / defaults.ROOT_MARKER_NAME).unlink()
    (env.config.content_dir / "x").write_text("y")
    with pytest.raises(cli.CliError, match="not empty"):
        cli.adopt_root(env.config, "content", confirm=lambda p: "yes", is_tty=lambda: True)
    with pytest.raises(cli.CliError, match="terminal"):
        cli.adopt_root(env.config, "content", confirm=lambda p: "yes", is_tty=lambda: False)


def test_cli_main_wires_the_sub_command(env: Env, monkeypatch: pytest.MonkeyPatch) -> None:
    from oneshelf import cli

    seen: list[tuple[str, str]] = []
    monkeypatch.setattr(
        cli, "adopt_root", lambda config, kind, **kw: seen.append((str(config.data_dir), kind))
    )
    monkeypatch.setenv("ONESHELF_DATA_DIR", str(env.config.data_dir))
    assert cli.main(["adopt-root", "content"]) == 0
    assert seen == [(str(env.config.data_dir), "content")]
    assert cli._parser()  # reset-owner-pin is still there
    with pytest.raises(SystemExit):
        cli.main(["adopt-root", "floppy"])


def _make_foreign_content(tmp_path: Path) -> Path:
    other = build_env(tmp_path / "other")
    other.roots().ensure_marker("content")
    other.conn.close()
    return other.config.content_dir


def test_guard_also_trips_on_a_foreign_backup_marker(tmp_path: Path) -> None:
    other = build_env(tmp_path / "other")
    other.roots().ensure_marker("backup")
    other.conn.close()
    config = Config(
        data_dir=tmp_path / "data",
        content_dir_override=tmp_path / "content",
        backup_dir_override=other.config.backup_dir,
    )
    migrate(config.db_path, config.snapshots_dir)
    conn = connect(config.db_path)
    assert StorageRoots.open(config, conn).blocked_reason is not None
    conn.close()


def _unmount_content(env: Env, roots: StorageRoots) -> Path:
    import shutil

    roots.ensure_marker("content")
    content = env.config.content_dir
    (content / "library").mkdir(exist_ok=True)
    (content / "library" / "a.cbz").write_bytes(b"PK")
    real = env.root / "real-disk"
    shutil.move(str(content), real)
    content.mkdir()
    roots.recheck()
    assert roots.status("content").state == "unavailable"
    return real


def test_adopt_refuses_an_empty_mount_point_while_files_are_recorded(tmp_path: Path) -> None:
    env = build_env(tmp_path)
    roots = env.roots()
    from oneshelf.files.content import ContentStoreImpl
    from tests.unit.files.test_content import make_unit_ids, stage

    index = LocalIndex.load(env.conn, "unadopted")
    store = ContentStoreImpl(env.config, roots, index)
    (uid,) = make_unit_ids(env, 1)
    store.commit(env.conn, stage(store, "j"), unit_id=uid, target_rel="library/s/w.cbz", origin="download")
    _unmount_content(env, roots)
    with pytest.raises(AdoptRefused) as e:
        roots.adopt("content")
    assert e.value.reason == "files_on_missing_disk"
    env.conn.close()


def test_the_original_disk_can_be_readopted_after_a_wrong_adopt(tmp_path: Path) -> None:
    import shutil

    env = build_env(tmp_path)
    roots = env.roots()
    real = _unmount_content(env, roots)  # nothing recorded in the database, so the empty folder is adoptable
    content = env.config.content_dir
    assert roots.adopt("content").state == "ok"
    shutil.rmtree(content)
    shutil.move(str(real), content)  # the real disk is back; its marker has the old root id
    roots.recheck()
    assert roots.status("content").state == "unavailable"
    assert roots.adopt("content").state == "ok"  # same install and kind: adoptable although not empty
    assert (content / "library" / "a.cbz").exists()
    env.conn.close()


def test_adopt_refuses_another_installs_non_empty_disk(tmp_path: Path) -> None:
    env = build_env(tmp_path)
    roots = env.roots()
    roots.ensure_marker("content")
    other = _make_foreign_content(tmp_path)
    import shutil

    shutil.rmtree(env.config.content_dir)
    shutil.copytree(other, env.config.content_dir)
    roots.recheck()
    with pytest.raises(AdoptRefused) as e:
        roots.adopt("content")
    assert e.value.reason == "not_empty"
    env.conn.close()


def test_a_cache_folder_without_a_marker_is_adoptable(tmp_path: Path) -> None:
    env = build_env(tmp_path)
    roots = env.roots()
    cache = env.config.cache_dir
    (cache / defaults.ROOT_MARKER_NAME).unlink()
    (cache / "stale.bin").write_bytes(b"x")  # the real cache disk, from before this install wrote markers
    roots.recheck()
    assert roots.status("cache").state == "unavailable"
    assert roots.adopt("cache").state == "ok"
    env.conn.close()
