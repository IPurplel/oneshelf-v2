from __future__ import annotations

import json
import sqlite3
import threading
import time

import pytest

from oneshelf.files import content_repo
from oneshelf.files.local_index import LocalIndex
from oneshelf.files.types import LocalFile
from oneshelf.settings import defaults
from tests import factories


def entry(unit_id: str, *, pages: tuple[str, ...] = ("0001.jpg", "0002.jpg"), fmt: str = "cbz") -> LocalFile:
    return LocalFile(
        unit_id=unit_id,
        rel_path=f"library/s/w [aaaaaaaa]/{unit_id} [bbbbbbbb].{fmt}",
        format=fmt,  # type: ignore[arg-type]
        size_bytes=1234,
        sha256="ab" * 32,
        page_names=pages,
        page_count=len(pages) or None,
        origin="download",
        created_at="2026-01-01T00:00:00.000Z",
    )


def test_version_is_the_hash_prefix() -> None:
    assert entry("u").version == "abababababab"


def test_get_put_remove_count() -> None:
    idx = LocalIndex()
    e = entry("u1")
    assert idx.get("u1") is None and idx.count(["u1", "u2"]) == 0
    idx.put(e)
    assert idx.get("u1") == e and idx.count(["u1", "u2", "u1"]) == 2
    idx.remove("u1")
    idx.remove("u1")  # idempotent
    assert idx.get("u1") is None


def test_usable_is_none_unless_the_root_is_ok() -> None:
    idx = LocalIndex()
    idx.put(entry("u1"))
    assert idx.usable("u1") is not None
    for state in ("unavailable", "unadopted"):
        idx.set_root_state(state)  # type: ignore[arg-type]
        assert idx.usable("u1") is None
        assert idx.get("u1") is not None  # the record stays: nothing is deleted (INV-18)
    idx.set_root_state("ok")
    assert idx.usable("u1") is not None
    assert idx.usable("missing") is None


def test_writes_are_visible_to_readers_in_other_threads() -> None:
    idx = LocalIndex()
    seen: list[object] = []
    ready, go = threading.Event(), threading.Event()

    def reader() -> None:
        ready.set()
        go.wait(2)
        seen.append(idx.usable("u1"))

    t = threading.Thread(target=reader)
    t.start()
    ready.wait(2)
    idx.put(entry("u1"))
    go.set()
    t.join(2)
    assert seen and seen[0] is not None


def test_load_reads_the_rows_written_by_the_repo(db: sqlite3.Connection, unit_ids: list[str]) -> None:
    db.execute(
        "INSERT INTO local_files(unit_id,rel_path,format,size_bytes,sha256,page_count,meta_json,origin,created_at)"
        " VALUES (?,?,?,?,?,?,?,?,?)",
        (
            unit_ids[0],
            "library/a.cbz",
            "cbz",
            10,
            "cd" * 32,
            2,
            json.dumps({"pages": ["1.jpg", "2.jpg"]}),
            "import",
            "t",
        ),
    )
    idx = LocalIndex.load(db)
    got = idx.get(unit_ids[0])
    assert got is not None and got.page_names == ("1.jpg", "2.jpg") and got.origin == "import"
    assert [f.unit_id for f in content_repo.list_local_files(db)] == [unit_ids[0]]


@pytest.mark.parametrize("pages", [30])
def test_load_20000_rows_is_fast_when_warm(db: sqlite3.Connection, pages: int) -> None:
    work = factories.make_work(db)
    track = factories.make_track(db, work.id)
    now = "2026-01-01T00:00:00.000Z"
    n = 20_000
    db.execute("BEGIN")
    db.executemany(
        "INSERT INTO units(id,track_id,source_key,source_order,first_seen_at,last_seen_at) VALUES (?,?,?,?,?,?)",
        [(f"u{i}", track.id, f"k{i}", float(i), now, now) for i in range(n)],
    )
    meta = json.dumps({"pages": [f"{p:04d}.jpg" for p in range(1, pages + 1)]})
    db.executemany(
        "INSERT INTO local_files(unit_id,rel_path,format,size_bytes,sha256,page_count,meta_json,origin,created_at)"
        " VALUES (?,?,?,?,?,?,?,?,?)",
        [
            (f"u{i}", f"library/s/w/{i}.cbz", "cbz", 10, "ef" * 32, pages, meta, "download", now)
            for i in range(n)
        ],
    )
    db.execute("COMMIT")
    LocalIndex.load(db)  # warm the page cache
    best = min(_timed(lambda: LocalIndex.load(db)) for _ in range(7))
    assert best * 1000 <= defaults.TARGET_LOCAL_INDEX_LOAD_MS, f"{best * 1000:.0f} ms"
    assert LocalIndex.load(db).count([f"u{i}" for i in range(n)]) == n


def _timed(fn: object) -> float:
    """CPU seconds the call used (``process_time``): a loaded CI box descheduling the thread adds wall time that
    is not the load's cost, while the 150 ms target is about the work done. Best of 7 drops GC/cache noise."""
    t0 = time.process_time()
    fn()  # type: ignore[operator]
    return time.process_time() - t0


def test_page_names_from_the_database_behave_like_the_tuple(
    db: sqlite3.Connection, unit_ids: list[str]
) -> None:
    db.execute(
        "INSERT INTO local_files(unit_id,rel_path,format,size_bytes,sha256,page_count,meta_json,origin,created_at)"
        " VALUES (?,?,?,?,?,?,?,?,?)",
        (
            unit_ids[0],
            "library/a.cbz",
            "cbz",
            10,
            "cd" * 32,
            2,
            json.dumps({"pages": ["1.jpg", "2.jpg"]}),
            "import",
            "t",
        ),
    )
    db.execute(
        "INSERT INTO local_files(unit_id,rel_path,format,size_bytes,sha256,page_count,meta_json,origin,created_at)"
        " VALUES (?,?,?,?,?,?,?,?,?)",
        (unit_ids[1], "library/b.epub", "epub", 10, "cd" * 32, None, "{}", "download", "t"),
    )
    idx = LocalIndex.load(db)
    cbz_entry, epub_entry = idx.get(unit_ids[0]), idx.get(unit_ids[1])
    assert cbz_entry is not None and epub_entry is not None
    names = cbz_entry.page_names
    assert (
        len(names) == 2 and names[0] == "1.jpg" and names[-1] == "2.jpg" and list(names) == ["1.jpg", "2.jpg"]
    )
    assert tuple(names) == ("1.jpg", "2.jpg") and "2.jpg" in names
    assert epub_entry.page_names == () and len(epub_entry.page_names) == 0
