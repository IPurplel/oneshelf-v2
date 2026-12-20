"""ContentStoreImpl: staging, space floor, target collisions, delete, paths (plan 4.3)."""

from __future__ import annotations

import hashlib
from collections.abc import Iterator
from pathlib import Path
from typing import NamedTuple

import pytest

from oneshelf.files.content import ContentStoreImpl
from oneshelf.files.local_index import LocalIndex
from oneshelf.files.types import ContentStore, StagedFile, StorageFull, StorageUnavailable
from oneshelf.settings import defaults
from tests import factories
from tests.unit.files.conftest import track
from tests.unit.files.test_storage import Env, build_env


class Stack(NamedTuple):
    env: Env
    index: LocalIndex
    store: ContentStoreImpl


def make_stack(env: Env) -> Stack:
    roots = env.roots()
    index = LocalIndex.load(env.conn, roots.status("content").state)
    return Stack(env, index, ContentStoreImpl(env.config, roots, index))


def stage(
    store: ContentStoreImpl, job: str, data: bytes = b"PK\x03\x04payload", name: str = "x.cbz"
) -> StagedFile:
    path = store.staging_dir(job) / name
    path.write_bytes(data)
    return StagedFile(path, "cbz", len(data), hashlib.sha256(data).hexdigest(), ("0001.jpg",), 1)


def make_unit_ids(env: Env, n: int = 2) -> list[str]:
    work = factories.make_work(env.conn)
    track = factories.make_track(env.conn, work.id)
    return [u.id for u in factories.make_units(env.conn, track.id, n)]


@pytest.fixture
def stack(tmp_path: Path) -> Iterator[Stack]:
    env = build_env(tmp_path)
    yield make_stack(env)
    env.conn.close()


def test_it_satisfies_the_content_store_protocol(stack: Stack) -> None:
    as_protocol: ContentStore = stack.store
    assert as_protocol.status().kind == "content"


def test_staging_dir_adopts_the_root_and_discard_is_idempotent(stack: Stack) -> None:
    d = stack.store.staging_dir("job1")
    assert d == stack.env.config.content_dir / defaults.CONTENT_STAGING_DIR / "job1" and d.is_dir()
    assert stack.store.status().state == "ok"
    stack.store.discard_staging("job1")
    assert not d.exists()
    stack.store.discard_staging("job1")


def test_staging_dir_refuses_a_job_id_that_escapes(stack: Stack) -> None:
    with pytest.raises(ValueError):
        stack.store.staging_dir("../x")


def test_staging_dir_raises_when_the_root_is_unavailable(stack: Stack) -> None:
    stack.store.staging_dir("j")
    marker = stack.env.config.content_dir / defaults.ROOT_MARKER_NAME
    marker.unlink()
    stack.store._roots.recheck()
    with pytest.raises(StorageUnavailable):
        stack.store.staging_dir("j2")
    assert not (stack.env.config.content_dir / defaults.CONTENT_STAGING_DIR / "j2").exists()


def test_ensure_space_raises_storage_full_under_the_floor(
    stack: Stack, monkeypatch: pytest.MonkeyPatch
) -> None:
    import shutil

    floor = defaults.CONTENT_MIN_FREE_BYTES_DEFAULT
    monkeypatch.setattr(
        "oneshelf.files.storage.shutil.disk_usage",
        lambda p: shutil._ntuple_diskusage(10 * floor, 10 * floor - floor, floor + 100),  # type: ignore[attr-defined]
    )
    stack.store.staging_dir("j")
    stack.store.ensure_space(100)
    with pytest.raises(StorageFull):
        stack.store.ensure_space(101)


def test_ensure_space_follows_the_owner_floor_setting(stack: Stack, monkeypatch: pytest.MonkeyPatch) -> None:
    import shutil

    from oneshelf.files import household_repo

    monkeypatch.setattr(
        "oneshelf.files.storage.shutil.disk_usage",
        lambda p: shutil._ntuple_diskusage(100 * defaults.GiB, 0, 5 * defaults.GiB),  # type: ignore[attr-defined]
    )
    stack.store.staging_dir("j")
    with pytest.raises(StorageFull):
        stack.store.ensure_space(1)  # default floor is 20 GiB, 5 GiB are free
    household_repo.put_files_settings(stack.env.conn, household_repo.FilesSettings(content_min_free_gib=1))
    stack.store.ensure_space(1)


def test_commit_lists_the_file_and_moves_it_into_place(stack: Stack) -> None:
    (uid,) = make_unit_ids(stack.env, 1)
    staged = stage(stack.store, "j")
    entry = stack.store.commit(
        stack.env.conn, staged, unit_id=uid, target_rel="library/s/w/c.cbz", origin="download"
    )
    assert entry.rel_path == "library/s/w/c.cbz" and entry.sha256 == staged.sha256
    assert stack.store.path_of(entry).read_bytes() == b"PK\x03\x04payload"
    assert not staged.path.exists()
    assert stack.index.usable(uid) == entry
    row = stack.env.conn.execute("SELECT rel_path, size_bytes, origin FROM local_files").fetchall()
    assert [tuple(r) for r in row] == [("library/s/w/c.cbz", staged.size_bytes, "download")]
    assert stack.env.conn.execute("SELECT count(*) FROM file_ops").fetchone()[0] == 0


def test_target_rel_collisions_get_a_distinct_name(stack: Stack) -> None:
    u1, u2 = make_unit_ids(stack.env, 2)
    a = stack.store.commit(
        stack.env.conn,
        stage(stack.store, "a", b"PK1"),
        unit_id=u1,
        target_rel="library/s/w/c.cbz",
        origin="download",
    )
    b = stack.store.commit(
        stack.env.conn,
        stage(stack.store, "b", b"PK22"),
        unit_id=u2,
        target_rel="library/s/w/c.cbz",
        origin="import",
    )
    assert a.rel_path == "library/s/w/c.cbz" and b.rel_path != a.rel_path
    assert b.rel_path.startswith("library/s/w/c") and b.rel_path.endswith(".cbz")
    assert stack.store.path_of(a).read_bytes() == b"PK1" and stack.store.path_of(b).read_bytes() == b"PK22"


def test_recommitting_a_unit_replaces_its_file(stack: Stack) -> None:
    (uid,) = make_unit_ids(stack.env, 1)
    stack.store.commit(
        stack.env.conn,
        stage(stack.store, "a", b"PKold"),
        unit_id=uid,
        target_rel="library/s/w/old.cbz",
        origin="download",
    )
    new = stack.store.commit(
        stack.env.conn,
        stage(stack.store, "b", b"PKnew!"),
        unit_id=uid,
        target_rel="library/s/w/new.cbz",
        origin="download",
    )
    assert stack.index.get(uid) == new
    assert not (stack.env.config.content_dir / "library/s/w/old.cbz").exists()
    assert stack.env.conn.execute("SELECT count(*) FROM local_files").fetchone()[0] == 1


@pytest.mark.parametrize("bad", ["/abs/x.cbz", "library/../../x.cbz", "other/x.cbz", ""])
def test_commit_refuses_a_target_outside_library(stack: Stack, bad: str) -> None:
    (uid,) = make_unit_ids(stack.env, 1)
    staged = stage(stack.store, "j")
    with pytest.raises(ValueError):
        stack.store.commit(stack.env.conn, staged, unit_id=uid, target_rel=bad, origin="download")
    assert staged.path.exists()


def test_commit_refuses_a_staged_file_outside_staging(stack: Stack, tmp_path: Path) -> None:
    (uid,) = make_unit_ids(stack.env, 1)
    stack.store.staging_dir("j")
    evil = tmp_path / "evil.cbz"
    evil.write_bytes(b"PK")
    staged = StagedFile(evil, "cbz", 2, hashlib.sha256(b"PK").hexdigest(), ("0001.jpg",), 1)
    with pytest.raises(ValueError):
        stack.store.commit(stack.env.conn, staged, unit_id=uid, target_rel="library/a.cbz", origin="import")


def test_delete_removes_file_row_and_index_entry(stack: Stack) -> None:
    (uid,) = make_unit_ids(stack.env, 1)
    entry = stack.store.commit(
        stack.env.conn,
        stage(stack.store, "j"),
        unit_id=uid,
        target_rel="library/s/w/c.cbz",
        origin="download",
    )
    assert stack.store.delete(stack.env.conn, uid) is True
    assert not stack.store.path_of(entry).exists() and stack.index.get(uid) is None
    assert stack.env.conn.execute("SELECT count(*) FROM local_files").fetchone()[0] == 0
    assert stack.env.conn.execute("SELECT count(*) FROM file_ops").fetchone()[0] == 0
    assert stack.store.delete(stack.env.conn, uid) is False


def test_delete_while_unavailable_touches_nothing(stack: Stack) -> None:
    (uid,) = make_unit_ids(stack.env, 1)
    entry = stack.store.commit(
        stack.env.conn,
        stage(stack.store, "j"),
        unit_id=uid,
        target_rel="library/s/w/c.cbz",
        origin="download",
    )
    (stack.env.config.content_dir / defaults.ROOT_MARKER_NAME).unlink()
    stack.store._roots.recheck()
    with pytest.raises(StorageUnavailable):
        stack.store.delete(stack.env.conn, uid)
    assert stack.index.get(uid) == entry
    assert stack.env.conn.execute("SELECT count(*) FROM local_files").fetchone()[0] == 1
    assert stack.env.conn.execute("SELECT count(*) FROM file_ops").fetchone()[0] == 0
    assert stack.store.path_of(entry).exists()


def test_commit_while_unavailable_raises_and_writes_nothing(stack: Stack) -> None:
    (uid,) = make_unit_ids(stack.env, 1)
    staged = stage(stack.store, "j")
    (stack.env.config.content_dir / defaults.ROOT_MARKER_NAME).unlink()
    stack.store._roots.recheck()
    with pytest.raises(StorageUnavailable):
        stack.store.commit(stack.env.conn, staged, unit_id=uid, target_rel="library/a.cbz", origin="download")
    assert stack.env.conn.execute("SELECT count(*) FROM file_ops").fetchone()[0] == 0
    assert staged.path.exists() and not (stack.env.config.content_dir / "library").exists()


def test_path_of_does_no_io(stack: Stack) -> None:
    (uid,) = make_unit_ids(stack.env, 1)
    entry = stack.store.commit(
        stack.env.conn, stage(stack.store, "j"), unit_id=uid, target_rel="library/s/c.cbz", origin="download"
    )
    assert stack.store.path_of(entry) == stack.env.config.content_dir / "library/s/c.cbz"


def test_delete_and_ensure_space_do_not_write_the_marker_of_an_unadopted_root(stack: Stack) -> None:
    marker = stack.env.config.content_dir / defaults.ROOT_MARKER_NAME
    assert stack.store.delete(stack.env.conn, "nope") is False
    assert not marker.exists()
    stack.store.ensure_space(1)
    assert not marker.exists()
    stack.store.staging_dir("j1")  # the first staging adopts the root
    assert marker.exists()


def test_recover_waits_for_a_commit_in_flight(stack: Stack) -> None:
    import threading

    done = threading.Event()
    with stack.store._lock:
        t = threading.Thread(
            target=lambda: (stack.store.recover(stack.env.conn.__class__ and _fresh(stack)), done.set())
        )
        t.start()
        assert not done.wait(0.3)
    t.join(2)
    assert done.is_set()


def _fresh(stack: Stack):  # type: ignore[no-untyped-def]
    from oneshelf.db.connection import connect

    return track(connect(stack.env.config.db_path))
