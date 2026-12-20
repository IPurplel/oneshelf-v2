"""The commit journal: crash at each step, restart, recover (twice) (review focus 2, INV-16/17)."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from pathlib import Path

import pytest

from oneshelf.core import clock
from oneshelf.db.connection import connect
from oneshelf.files import jobs_repo
from oneshelf.files.journal import SimulatedCrash
from oneshelf.settings import defaults
from tests import factories
from tests.unit.files.conftest import track
from tests.unit.files.test_content import Stack, make_stack, make_unit_ids, stage
from tests.unit.files.test_storage import build_env


@pytest.fixture
def stack(tmp_path: Path) -> Iterator[Stack]:
    env = build_env(tmp_path)
    yield make_stack(env)
    env.conn.close()


def restart(old: Stack) -> tuple[Stack, sqlite3.Connection]:
    """A new process over the same disks: fresh roots, index, store, connection."""
    conn = track(connect(old.env.config.db_path))
    new_env = type(old.env)(old.env.config, conn, old.env.root)
    return make_stack(new_env), conn


def snapshot(conn: sqlite3.Connection, root: Path) -> tuple[object, ...]:
    rows = [
        tuple(r) for r in conn.execute("SELECT unit_id, rel_path, size_bytes FROM local_files ORDER BY 1")
    ]
    ops = conn.execute("SELECT count(*) FROM file_ops").fetchone()[0]
    files = sorted(str(p.relative_to(root)) for p in (root / "library").rglob("*") if p.is_file())
    return rows, ops, files


def running_job(conn: sqlite3.Connection, unit_id: str) -> str:
    owner = factories.make_profile(conn, is_owner=True)
    job = jobs_repo.insert_download(conn, unit_id, owner.id)
    assert job is not None
    jobs_repo.transition(conn, job.id, "running")
    return job.id


def test_a_clean_commit_leaves_no_op_and_no_staging_file(stack: Stack) -> None:
    (uid,) = make_unit_ids(stack.env, 1)
    stack.store.commit(
        stack.env.conn, stage(stack.store, "j"), unit_id=uid, target_rel="library/a/b.cbz", origin="download"
    )
    assert snapshot(stack.env.conn, stack.env.config.content_dir) == (
        [(uid, "library/a/b.cbz", len(b"PK\x03\x04payload"))],
        0,
        ["library/a/b.cbz"],
    )


@pytest.mark.parametrize(
    ("point", "listed"),
    [("after_fsync", False), ("after_op_row", True), ("after_rename", True), ("after_db", True)],
)
def test_crash_at_each_commit_point_recovers_idempotently(stack: Stack, point: str, listed: bool) -> None:
    (uid,) = make_unit_ids(stack.env, 1)
    job = running_job(stack.env.conn, uid)
    staged = stage(stack.store, job)
    stack.store._crash_at = point
    with pytest.raises(SimulatedCrash):
        stack.store.commit(
            stack.env.conn, staged, unit_id=uid, target_rel="library/a/b.cbz", origin="download"
        )
    # --- the process is gone; a new one starts ---
    s2, c2 = restart(stack)
    root = s2.env.config.content_dir
    jobs_repo.requeue_running(
        c2
    )  # what the engine does after recover; the job must survive recovery either way
    first = s2.store.recover(c2, sync_strays=True)
    after_first = snapshot(c2, root)
    second = s2.store.recover(c2, sync_strays=True)
    assert snapshot(c2, root) == after_first  # idempotent
    assert second.completed_adds == 0 and second.requeued_units == ()
    rows, ops, files = after_first
    assert ops == 0
    if listed:
        assert rows == [(uid, "library/a/b.cbz", staged.size_bytes)] and files == ["library/a/b.cbz"]
    else:
        assert rows == [] and files == []
    assert first.strays == () and second.strays == ()
    s2.index.reload(c2)
    assert (s2.index.get(uid) is not None) is listed
    c2.close()


def test_recovery_completes_the_add_by_moving_the_staged_file(stack: Stack) -> None:
    (uid,) = make_unit_ids(stack.env, 1)
    staged = stage(stack.store, "j")
    stack.store._crash_at = "after_op_row"
    with pytest.raises(SimulatedCrash):
        stack.store.commit(stack.env.conn, staged, unit_id=uid, target_rel="library/a/b.cbz", origin="import")
    assert staged.path.exists()
    s2, c2 = restart(stack)
    report = s2.store.recover(c2)
    assert report.completed_adds == 1 and not staged.path.exists()
    s2.index.reload(c2)
    entry = s2.index.get(uid)
    assert entry is not None and entry.origin == "import" and entry.page_names == ("0001.jpg",)
    c2.close()


def test_recovery_after_rename_finishes_with_the_target_in_place(stack: Stack) -> None:
    (uid,) = make_unit_ids(stack.env, 1)
    stack.store._crash_at = "after_rename"
    with pytest.raises(SimulatedCrash):
        stack.store.commit(
            stack.env.conn,
            stage(stack.store, "j"),
            unit_id=uid,
            target_rel="library/a/b.cbz",
            origin="download",
        )
    s2, c2 = restart(stack)
    assert s2.store.recover(c2).completed_adds == 1
    c2.close()


def test_add_whose_file_vanished_is_dropped_and_its_job_requeued(stack: Stack) -> None:
    (uid,) = make_unit_ids(stack.env, 1)
    job = running_job(stack.env.conn, uid)
    staged = stage(stack.store, job)
    stack.store._crash_at = "after_op_row"
    with pytest.raises(SimulatedCrash):
        stack.store.commit(
            stack.env.conn, staged, unit_id=uid, target_rel="library/a/b.cbz", origin="download"
        )
    staged.path.unlink()
    s2, c2 = restart(stack)
    report = s2.store.recover(c2)
    assert report.requeued_units == (uid,) and report.completed_adds == 0
    assert c2.execute("SELECT count(*) FROM file_ops").fetchone()[0] == 0
    assert c2.execute("SELECT count(*) FROM local_files").fetchone()[0] == 0
    row = jobs_repo.get(c2, job)
    assert row is not None and row.state == "queued"
    again = s2.store.recover(c2)
    assert again.requeued_units == ()
    c2.close()


@pytest.mark.parametrize("point", ["delete_after_op_row", "delete_after_unlink", "delete_after_db"])
def test_crash_during_delete_recovers_idempotently(stack: Stack, point: str) -> None:
    (uid,) = make_unit_ids(stack.env, 1)
    stack.store.commit(
        stack.env.conn, stage(stack.store, "j"), unit_id=uid, target_rel="library/a/b.cbz", origin="download"
    )
    stack.store._crash_at = point
    with pytest.raises(SimulatedCrash):
        stack.store.delete(stack.env.conn, uid)
    s2, c2 = restart(stack)
    s2.store.recover(c2)
    first = snapshot(c2, s2.env.config.content_dir)
    report = s2.store.recover(c2)
    assert snapshot(c2, s2.env.config.content_dir) == first == ([], 0, [])
    assert report.completed_deletes == 0
    s2.index.reload(c2)
    assert s2.index.get(uid) is None
    c2.close()


def test_pending_ops_stay_untouched_while_the_root_is_unavailable(stack: Stack) -> None:
    (uid,) = make_unit_ids(stack.env, 1)
    stack.store._crash_at = "after_op_row"
    with pytest.raises(SimulatedCrash):
        stack.store.commit(
            stack.env.conn,
            stage(stack.store, "j"),
            unit_id=uid,
            target_rel="library/a/b.cbz",
            origin="download",
        )
    (stack.env.config.content_dir / defaults.ROOT_MARKER_NAME).unlink()  # the disk is gone
    s2, c2 = restart(stack)
    assert s2.store.status().state == "unavailable"
    report = s2.store.recover(c2)
    assert report.completed_adds == 0 and report.requeued_units == ()
    assert c2.execute("SELECT count(*) FROM file_ops").fetchone()[0] == 1
    c2.close()


def test_orphan_staging_folders_are_removed_but_active_jobs_keep_theirs(stack: Stack) -> None:
    (uid,) = make_unit_ids(stack.env, 1)
    job = running_job(stack.env.conn, uid)
    keep = stack.store.staging_dir(job)
    (keep / "part").write_bytes(b"x")
    orphan = stack.store.staging_dir("orphan-job")
    (orphan / "part").write_bytes(b"x")
    s2, c2 = restart(stack)
    s2.store.recover(c2)
    assert keep.exists() and not orphan.exists()
    c2.close()


def test_strays_are_reported_never_deleted(stack: Stack) -> None:
    (uid,) = make_unit_ids(stack.env, 1)
    stack.store.commit(
        stack.env.conn, stage(stack.store, "j"), unit_id=uid, target_rel="library/a/b.cbz", origin="download"
    )
    stray = stack.env.config.content_dir / "library" / "x" / "lost.cbz"
    stray.parent.mkdir(parents=True)
    stray.write_bytes(b"PKlost")
    s2, c2 = restart(stack)
    report = s2.store.recover(c2, sync_strays=True)
    assert report.strays == ("library/x/lost.cbz",) and stray.exists()
    assert s2.store.strays == ("library/x/lost.cbz",)
    c2.close()


def test_background_stray_scan_does_not_run_inside_recover(stack: Stack) -> None:
    stack.store.staging_dir("x")  # adopts the content root
    stray = stack.env.config.content_dir / "library" / "lost.cbz"
    stray.parent.mkdir(parents=True)
    stray.write_bytes(b"PK")
    s2, c2 = restart(stack)
    report = s2.store.recover(c2)
    assert report.strays == ()  # S-14: the scan is a background job
    s2.store.wait_for_scan(5)
    assert s2.store.strays == ("library/lost.cbz",)
    c2.close()


def test_every_fsync_happens_before_the_op_row(stack: Stack, monkeypatch: pytest.MonkeyPatch) -> None:
    """Step order: fsync(file), fsync(staging dir), then the journal row (plan 4.3)."""
    (uid,) = make_unit_ids(stack.env, 1)
    staged = stage(stack.store, "j")  # creates the staging folder (and the root marker) first
    events: list[str] = []
    real_fsync = __import__("os").fsync
    monkeypatch.setattr(
        "oneshelf.files.journal.os.fsync", lambda fd: (events.append("fsync"), real_fsync(fd))[1]
    )
    stack.env.conn.set_trace_callback(
        lambda sql: events.append("sql:" + sql.split()[0]) if "file_ops" in sql and "INSERT" in sql else None
    )
    stack.store.commit(stack.env.conn, staged, unit_id=uid, target_rel="library/a/b.cbz", origin="download")
    assert events.index("sql:INSERT") >= 2 and events[:2] == ["fsync", "fsync"]


def test_clock_is_used_for_created_at(stack: Stack, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(clock, "now_iso", lambda: "2030-01-01T00:00:00.000Z")
    (uid,) = make_unit_ids(stack.env, 1)
    entry = stack.store.commit(
        stack.env.conn, stage(stack.store, "j"), unit_id=uid, target_rel="library/a.cbz", origin="download"
    )
    assert entry.created_at == "2030-01-01T00:00:00.000Z"


def test_recovery_runs_again_when_the_disk_comes_back(stack: Stack) -> None:
    (uid,) = make_unit_ids(stack.env, 1)
    stack.store._crash_at = "after_op_row"
    with pytest.raises(SimulatedCrash):
        stack.store.commit(
            stack.env.conn,
            stage(stack.store, "j"),
            unit_id=uid,
            target_rel="library/a/b.cbz",
            origin="download",
        )
    marker = stack.env.config.content_dir / defaults.ROOT_MARKER_NAME
    saved = marker.read_text()
    marker.unlink()
    s2, c2 = restart(stack)
    s2.store.recover(c2)  # unavailable: nothing happens
    assert c2.execute("SELECT count(*) FROM file_ops").fetchone()[0] == 1
    marker.write_text(saved)
    s2.store._roots.recheck()  # the disk is back: the store finishes the journal by itself
    assert c2.execute("SELECT count(*) FROM file_ops").fetchone()[0] == 0
    assert s2.index.get(uid) is not None
    c2.close()


def test_an_op_for_a_vanished_unit_never_blocks_startup(tmp_path: Path) -> None:
    stack = make_stack(build_env(tmp_path))
    (uid,) = make_unit_ids(stack.env, 1)
    staged = stage(stack.store, "j")
    stack.store._crash_at = "after_rename"
    with pytest.raises(SimulatedCrash):
        stack.store.commit(stack.env.conn, staged, unit_id=uid, target_rel="library/a/b.cbz", origin="import")
    stack.env.conn.execute("DELETE FROM units WHERE id = ?", (uid,))  # what importer._undo does
    s2, c2 = restart(stack)
    report = s2.store.recover(c2, sync_strays=True)  # must not raise
    assert c2.execute("SELECT count(*) FROM file_ops").fetchone()[0] == 0  # the op is dropped
    assert "library/a/b.cbz" in report.strays  # the file stays, reported, never deleted
    assert (stack.env.config.content_dir / "library/a/b.cbz").exists()


def test_another_failing_op_stays_pending_and_is_counted(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    stack = make_stack(build_env(tmp_path))
    (uid,) = make_unit_ids(stack.env, 1)
    stack.store._crash_at = "after_op_row"
    with pytest.raises(SimulatedCrash):
        stack.store.commit(
            stack.env.conn,
            stage(stack.store, "j"),
            unit_id=uid,
            target_rel="library/a/b.cbz",
            origin="import",
        )
    s2, c2 = restart(stack)

    def boom(*_a: object, **_k: object) -> None:
        raise PermissionError("denied")

    monkeypatch.setattr(s2.store._journal, "place", boom)
    report = s2.store.recover(c2, sync_strays=True)
    assert report.failed == 1
    assert c2.execute("SELECT count(*) FROM file_ops").fetchone()[0] == 1


def test_place_fsyncs_every_folder_it_created_from_the_top_down(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from oneshelf.files import journal as jmod

    root = tmp_path / "content"
    (root / "library").mkdir(parents=True)
    staged = root / "staging" / "j" / "x.cbz"
    staged.parent.mkdir(parents=True)
    staged.write_bytes(b"PK")
    synced: list[Path] = []
    real = jmod.fsync_dir
    monkeypatch.setattr(jmod, "fsync_dir", lambda p: (synced.append(p), real(p))[1])
    jmod.Journal().place(staged, root / "library" / "src" / "work" / "x.cbz")
    assert synced == [root / "library", root / "library" / "src", root / "library" / "src" / "work"]
