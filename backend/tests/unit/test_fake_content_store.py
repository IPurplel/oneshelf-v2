"""FakeContentStore: the in-memory stand-in P3-2/P3-3/P3-4 test against until the real store is merged."""

from __future__ import annotations

import hashlib
import sqlite3
from pathlib import Path

import pytest

from oneshelf.files.local_index import LocalIndex
from oneshelf.files.types import ContentStore, StagedFile, StorageFull, StorageUnavailable
from oneshelf.settings import defaults
from tests.fakes.content_store import FakeContentStore


def staged_file(
    store: FakeContentStore, job: str, name: str = "x.cbz", data: bytes = b"PK\x03\x04data"
) -> StagedFile:
    path = store.staging_dir(job) / name
    path.write_bytes(data)
    return StagedFile(path, "cbz", len(data), hashlib.sha256(data).hexdigest(), ("0001.jpg",), 1)


@pytest.fixture
def store(tmp_path: Path) -> FakeContentStore:
    return FakeContentStore(tmp_path / "content", LocalIndex())


def test_it_satisfies_the_content_store_protocol(store: FakeContentStore) -> None:
    as_protocol: ContentStore = store
    assert as_protocol.status().state == "ok"


def test_staging_dir_is_created_per_job_and_discarded(store: FakeContentStore) -> None:
    d = store.staging_dir("job1")
    assert d.is_dir() and d == store.staging_dir("job1") and d.parent.name == "staging"
    (d / "a").write_bytes(b"x")
    store.discard_staging("job1")
    assert not d.exists()
    store.discard_staging("job1")  # idempotent


def test_commit_puts_the_file_in_place_and_in_the_index(
    store: FakeContentStore, db: sqlite3.Connection
) -> None:
    staged = staged_file(store, "j")
    entry = store.commit(db, staged, unit_id="u1", target_rel="library/s/w/c.cbz", origin="download")
    assert entry.unit_id == "u1" and entry.format == "cbz" and entry.origin == "download"
    assert entry.sha256 == staged.sha256 and entry.page_names == ("0001.jpg",)
    assert store.path_of(entry).read_bytes() == b"PK\x03\x04data"
    assert not staged.path.exists()  # moved, not copied
    assert store.index.usable("u1") == entry
    assert store.commits == ["u1"]


def test_delete_removes_file_and_index_entry(store: FakeContentStore, db: sqlite3.Connection) -> None:
    entry = store.commit(
        db, staged_file(store, "j"), unit_id="u1", target_rel="library/c.cbz", origin="import"
    )
    assert store.delete(db, "u1") is True
    assert store.index.get("u1") is None and not store.path_of(entry).exists()
    assert store.delete(db, "u1") is False


def test_ensure_space_raises_below_the_floor(store: FakeContentStore) -> None:
    store.free_bytes = defaults.CONTENT_MIN_FREE_BYTES_DEFAULT + 1000
    store.ensure_space(1000)
    with pytest.raises(StorageFull):
        store.ensure_space(1001)


def test_an_unavailable_root_refuses_writes_and_hides_local_files(
    store: FakeContentStore, db: sqlite3.Connection
) -> None:
    store.commit(db, staged_file(store, "j"), unit_id="u1", target_rel="library/c.cbz", origin="download")
    store.set_state("unavailable")
    assert store.status().state == "unavailable"
    assert store.index.usable("u1") is None and store.index.get("u1") is not None  # nothing deleted (INV-18)
    with pytest.raises(StorageUnavailable):
        store.staging_dir("j2")
    with pytest.raises(StorageUnavailable):
        store.delete(db, "u1")
    store.set_state("ok")
    assert store.index.usable("u1") is not None


def test_recover_reports_nothing_to_do(store: FakeContentStore, db: sqlite3.Connection) -> None:
    report = store.recover(db)
    assert report.strays == () and report.requeued_units == ()
