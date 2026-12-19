"""M4: while the disk tier is off (cache root unavailable) nothing is ever written under that root; downloaded
books live in a bounded offline folder on the data disk."""

from __future__ import annotations

from pathlib import Path

from oneshelf.core.diskcache import DiskCache

PDF = b"%PDF-1.4\n" + b"x" * 1000


def make(tmp_path: Path, max_bytes: int = 10_000) -> tuple[DiskCache, Path, Path]:
    root, off = tmp_path / "cache" / "books", tmp_path / "data" / "tmp" / "off"
    c = DiskCache(root, 10**9, mem=None, ns="books", offline_dir=off, offline_max_bytes=max_bytes)
    c.set_disk_enabled(False)
    return c, root, off


def put(c: DiskCache, key: str, body: bytes = PDF) -> Path:
    p = c.path_for_new(key)
    p.write_bytes(body)
    return c.put_file(key, p, "application/pdf").path


def test_book_put_while_disk_off_is_readable_and_never_written_under_the_root(tmp_path: Path) -> None:
    c, root, off = make(tmp_path)
    path = put(c, "k1")
    assert path.parent == off
    got = c.get("k1")
    assert got is not None and got.path == path and got.media_type == "application/pdf"
    assert c.contains("k1") and c.contains_known("k1")
    assert list(root.rglob("*")) == []  # not even a .tmp folder
    c.set_disk_enabled(True)  # re-enable empties the offline folder
    assert not off.exists() or list(off.iterdir()) == []
    assert c.get("k1") is None


def test_offline_books_are_bounded_and_deleted_on_eviction(tmp_path: Path) -> None:
    c, _, off = make(tmp_path, max_bytes=2500)
    p1, p2, p3 = (put(c, f"k{i}") for i in (1, 2, 3))  # ~1 KB each
    assert not p1.exists() and p2.exists() and p3.exists()
    assert c.get("k1") is None and c.get("k3") is not None
    c.evict("k3")
    assert not p3.exists() and c.get("k3") is None


def test_offline_folder_is_emptied_at_startup(tmp_path: Path) -> None:
    off = tmp_path / "off"
    off.mkdir()
    (off / "stale").write_bytes(b"x")
    DiskCache(tmp_path / "r", 10, mem=None, ns="b", offline_dir=off)
    assert not (off / "stale").exists()
