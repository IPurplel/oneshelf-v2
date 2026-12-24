import hashlib
import os
import threading
import time
from pathlib import Path

import pytest

from oneshelf.core.diskcache import CACHEABLE_MEDIA_TYPES, DiskCache
from oneshelf.core.memcache import MemCache


def blob(n: int) -> bytes:
    """n bytes that sniff as PNG."""
    return (b"\x89PNG\r\n\x1a\n" + b"x" * n)[:n]


PNG = Path(__file__).parents[2].joinpath("fixtures/images/valid.png").read_bytes()


class Clock:
    def __init__(self) -> None:
        self.t = 1_000_000.0

    def __call__(self) -> float:
        return self.t


def make(
    tmp_path: Path,
    max_bytes: int = 10_000,
    *,
    mem: MemCache | None = None,
    ns: str = "pages",
    min_age_s: int = 0,
    clock: Clock | None = None,
) -> DiskCache:
    return DiskCache(tmp_path / "c", max_bytes, mem=mem, ns=ns, min_age_s=min_age_s, clock=clock or time.time)


def test_put_get_roundtrip_and_sharded_layout(tmp_path: Path) -> None:
    c = make(tmp_path)
    c.put_bytes("k1", PNG, "image/png")
    h = hashlib.sha256(b"k1").hexdigest()
    assert (tmp_path / "c" / h[:2] / h[2:4] / h).is_file()
    got = c.get("k1")
    assert got is not None and got.data is None and got.path.read_bytes() == PNG
    assert got.media_type == "image/png" and got.tier == "disk" and got.size == len(PNG)
    assert c.get("missing") is None


def test_lru_eviction_order(tmp_path: Path) -> None:
    clk = Clock()
    c = make(tmp_path, 300, clock=clk)
    for k in ("a", "b", "c"):
        c.put_bytes(k, blob(100), "image/png")
        clk.t += 1
    clk.t += 1
    c.get("a")  # a becomes most recent
    c.put_bytes("d", blob(100), "image/png")
    freed = c.sweep()
    assert freed == 100
    assert c.get("b") is None  # least recently used went first
    assert c.get("a") is not None and c.get("c") is not None and c.get("d") is not None


def test_min_age_protects_recent_entries(tmp_path: Path) -> None:
    clk = Clock()
    c = make(tmp_path, 100, min_age_s=600, clock=clk)
    c.put_bytes("a", blob(100), "image/png")
    c.put_bytes("b", blob(100), "image/png")
    assert c.sweep() == 0  # everything younger than min_age
    clk.t += 601
    assert c.sweep() == 100


def test_index_rebuild_and_get_works_before_scan(tmp_path: Path) -> None:
    c1 = make(tmp_path)
    c1.put_bytes("k", blob(14), "image/png")
    c1.put_bytes("k2", blob(50), "image/png")
    c2 = make(tmp_path)  # fresh process: index empty, scan not run
    assert c2.get("k") is not None  # lookup by path works before the scan
    c2.start_index_scan().join(5)
    assert c2.index_size() == 2
    assert c2.total_bytes() == 14 + 50


def test_concurrent_puts_same_key(tmp_path: Path) -> None:
    c = make(tmp_path)
    errs: list[Exception] = []

    def go() -> None:
        try:
            for _ in range(20):
                c.put_bytes("same", PNG, "image/png")
        except Exception as e:  # noqa: BLE001
            errs.append(e)

    ts = [threading.Thread(target=go) for _ in range(8)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert not errs
    got = c.get("same")
    assert got is not None and got.path.read_bytes() == PNG
    assert c.total_bytes() == len(PNG)


def test_write_through_and_ram_hit_opens_no_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    mem = MemCache(1_000_000)
    c = make(tmp_path, mem=mem)
    c.put_bytes("k", PNG, "image/png")
    assert mem.get("pages", "k") is not None  # write-through
    assert (tmp_path / "c").is_dir()

    def boom(*a: object, **k: object) -> None:
        raise AssertionError("disk touched")

    monkeypatch.setattr(Path, "read_bytes", boom)
    monkeypatch.setattr("builtins.open", boom)
    got = c.get("k")
    assert got is not None and got.tier == "ram" and got.data == PNG


def test_disk_hit_promotes_to_ram(tmp_path: Path) -> None:
    mem = MemCache(1_000_000)
    c = make(tmp_path, mem=mem)
    c.put_bytes("k", PNG, "image/png")
    mem.discard("pages", "k")
    first = c.get("k")
    assert first is not None and first.tier == "disk" and first.data == PNG and first.disk_ms >= 0
    second = c.get("k")
    assert second is not None and second.tier == "ram"


def test_evict_removes_from_both_tiers(tmp_path: Path) -> None:
    mem = MemCache(1_000_000)
    c = make(tmp_path, mem=mem)
    c.put_bytes("k", PNG, "image/png")
    c.evict("k")
    assert c.get("k") is None and mem.get("pages", "k") is None
    assert c.total_bytes() == 0


def test_no_mem_namespace_never_touches_ram(tmp_path: Path) -> None:
    mem = MemCache(1_000_000)
    c = make(tmp_path, mem=None)
    c.put_bytes("k", PNG, "image/png")
    assert mem.stats().total.items == 0
    got = c.get("k")
    assert got is not None and got.tier == "disk"


def test_get_performs_no_write_io(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    c = make(tmp_path)
    c.put_bytes("k", PNG, "image/png")

    def boom(*a: object, **k: object) -> None:
        raise AssertionError("write attempted on a read path")

    monkeypatch.setattr(os, "utime", boom)
    monkeypatch.setattr(os, "replace", boom)
    monkeypatch.setattr(Path, "write_bytes", boom)
    assert c.get("k") is not None
    assert c.contains("k")


def test_sweep_flushes_mtimes_only_for_touched_in_path_order(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    clk = Clock()
    c = make(tmp_path, 10**6, clock=clk)
    for k in ("a", "b", "c", "d"):
        c.put_bytes(k, blob(10), "image/png")
    c.sweep()  # flush the put-time touches
    calls: list[str] = []
    real = os.utime
    monkeypatch.setattr(
        os, "utime", lambda p, times=None, **kw: (calls.append(str(p)), real(p, times, **kw))[1]
    )
    clk.t += 100
    c.get("c")
    c.get("a")
    c.sweep()
    assert len(calls) == 2
    assert calls == sorted(calls)
    calls.clear()
    c.sweep()
    assert calls == []  # nothing touched since


def test_contains_does_not_touch_or_read(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    mem = MemCache(1_000_000)
    c = make(tmp_path, mem=mem)
    c.put_bytes("k", PNG, "image/png")
    before = mem.stats().total
    hits = (before.hits, before.misses)
    monkeypatch.setattr(Path, "read_bytes", lambda *a, **k: (_ for _ in ()).throw(AssertionError("read")))
    assert c.contains("k") and not c.contains("nope")
    after = mem.stats().total
    assert (after.hits, after.misses) == hits


def test_json_roundtrip(tmp_path: Path) -> None:
    c = make(tmp_path, ns="descriptors")
    c.put_json("d", {"a": [1, 2], "b": "ع"})
    assert c.get_json("d") == {"a": [1, 2], "b": "ع"}
    assert c.get_json("none") is None


def test_put_file_moves_source_in(tmp_path: Path) -> None:
    c = make(tmp_path, mem=None, ns="books")
    tmp = c.path_for_new("book")
    assert tmp.parent.is_relative_to(tmp_path / "c")
    tmp.write_bytes(b"%PDF-1.4 fake")
    got = c.put_file("book", tmp, "application/pdf")
    assert not tmp.exists()
    assert got.path.is_file() and got.size == len(b"%PDF-1.4 fake")
    again = c.get("book")
    assert again is not None and again.media_type == "application/pdf"


def test_put_file_small_goes_to_ram_when_mem(tmp_path: Path) -> None:
    mem = MemCache(1_000_000, max_item_bytes=1000)
    c = make(tmp_path, mem=mem)
    src = c.path_for_new("k")
    src.write_bytes(PNG)
    c.put_file("k", src, "image/png")
    assert mem.get("pages", "k") is not None


def test_cache_dir_override_honoured_by_config(tmp_path: Path) -> None:
    from oneshelf.config import Config

    cfg = Config(data_dir=tmp_path / "d", cache_dir_override=tmp_path / "hdd2")
    assert cfg.cache_dir == tmp_path / "hdd2"
    assert Config(data_dir=tmp_path / "d").cache_dir == tmp_path / "d" / "cache"


def test_books_namespace_get_does_not_read_the_body(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    c = make(tmp_path, 10**7, ns="books")  # mem=None
    body = b"%PDF-1.7\n" + b"x" * 5000
    c.put_bytes("b", body, "application/pdf")
    monkeypatch.setattr(Path, "read_bytes", lambda *a, **k: (_ for _ in ()).throw(AssertionError("read")))
    got = c.get("b")
    assert got is not None and got.data is None
    assert got.size == len(body) and got.media_type == "application/pdf" and got.tier == "disk"
    assert got.path.is_file()
    assert c.get("missing") is None


def test_books_namespace_put_file_has_no_data(tmp_path: Path) -> None:
    c = make(tmp_path, 10**7, ns="books")
    src = tmp_path / "in.epub"
    src.write_bytes(b"PK\x03\x04" + b"z" * 100)
    got = c.put_file("e", src, "application/epub+zip")
    assert got.data is None and got.size == 104


SAMPLES = {
    "image/jpeg": b"\xff\xd8\xff\xe0" + b"j" * 20,
    "image/png": b"\x89PNG\r\n\x1a\n" + b"p" * 20,
    "image/gif": b"GIF89a" + b"g" * 20,
    "image/webp": b"RIFF\x00\x00\x00\x00WEBP" + b"w" * 20,
    "application/pdf": b"%PDF-1.4\n" + b"d" * 20,
    "application/epub+zip": b"PK\x03\x04" + b"e" * 20,
    "application/json": b'{"a": 1}',
    "text/html; charset=utf-8": b"<html><body>x</body></html>",
}


def test_cacheable_media_types_are_the_eight_sniffable_ones() -> None:
    assert set(SAMPLES) == set(CACHEABLE_MEDIA_TYPES) and len(CACHEABLE_MEDIA_TYPES) == 8


@pytest.mark.parametrize("media", sorted(SAMPLES))
def test_media_type_identical_from_ram_and_disk_tier(tmp_path: Path, media: str) -> None:
    mem = MemCache(1_000_000)
    c = make(tmp_path, mem=mem)
    c.put_bytes("k", SAMPLES[media], media)
    ram = c.get("k")
    assert ram is not None and ram.tier == "ram" and ram.media_type == media
    mem.discard("pages", "k")
    disk = c.get("k")
    assert disk is not None and disk.tier == "disk" and disk.media_type == media


def test_put_bytes_rejects_mismatched_media_type(tmp_path: Path) -> None:
    c = make(tmp_path)
    with pytest.raises(ValueError):
        c.put_bytes("k", b"<html></html>", "application/xhtml+xml")
    with pytest.raises(ValueError):
        c.put_bytes("k2", PNG, "image/jpeg")
    assert not c.contains("k") and not c.contains("k2")


def test_put_file_rejects_mismatched_media_type_and_keeps_source(tmp_path: Path) -> None:
    c = make(tmp_path)
    src = tmp_path / "in.bin"
    src.write_bytes(PNG)
    with pytest.raises(ValueError):
        c.put_file("k", src, "image/jpeg")
    assert src.is_file() and not c.contains("k")


def test_put_json_always_passes(tmp_path: Path) -> None:
    c = make(tmp_path)
    assert c.put_json("j", [1, 2]).media_type == "application/json"


def test_contains_answers_from_index_after_scan_without_stat(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    c = make(tmp_path)
    c.put_bytes("k", PNG, "image/png")
    c2 = make(tmp_path)  # fresh process over the same dir
    c2.start_index_scan().join()
    monkeypatch.setattr(Path, "is_file", lambda *a, **k: (_ for _ in ()).throw(AssertionError("stat")))
    assert c2.contains("k") and not c2.contains("nope")


def test_contains_falls_back_to_stat_while_scan_runs(tmp_path: Path) -> None:
    c = make(tmp_path)
    c.put_bytes("k", PNG, "image/png")
    c2 = make(tmp_path)  # scan not started
    assert c2.contains("k") and not c2.contains("nope")


def test_contains_false_after_evict_post_scan(tmp_path: Path) -> None:
    c = make(tmp_path)
    c.put_bytes("k", PNG, "image/png")
    c.start_index_scan().join()
    c.evict("k")
    assert not c.contains("k")


def test_contains_known_never_touches_the_disk_and_is_none_before_the_scan(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    c = make(tmp_path)
    c.put_bytes("a", PNG, "image/png")  # written this run: known to the index
    other = make(tmp_path)  # same directory, scan not run: "a" is on disk but unknown to this index
    monkeypatch.setattr(Path, "is_file", lambda self: (_ for _ in ()).throw(AssertionError("stat")))
    assert c.contains_known("a") is True
    assert other.contains_known("a") is None and other.contains_known("zzz") is None
    other.start_index_scan().join(5)
    assert other.contains_known("a") is True and other.contains_known("zzz") is False


@pytest.mark.parametrize("with_ram", [False, True])
def test_a_file_removed_from_disk_is_forgotten_so_it_is_fetched_again(tmp_path: Path, with_ram: bool) -> None:
    # live 2026-12-22: cached books deleted while the app ran kept answering contains() == True from the index,
    # so the reader served 503 and never downloaded them again until a restart
    mem = MemCache(1_000_000) if with_ram else None
    c = make(tmp_path, mem=mem, ns="books")
    c.start_index_scan().join(5)
    c.put_bytes("k", PNG, "image/png")
    if mem is not None:
        mem.discard("books", "k")  # only the disk copy is left, as after a RAM eviction
    before = c.total_bytes()
    h = hashlib.sha256(b"k").hexdigest()
    (tmp_path / "c" / h[:2] / h[2:4] / h).unlink()
    assert c.get("k") is None
    assert c.contains("k") is False
    assert c.contains_known("k") is False
    assert c.total_bytes() == before - len(PNG)


def test_half_written_files_of_a_killed_run_are_removed_at_the_next_start(tmp_path: Path) -> None:
    first = DiskCache(tmp_path / "books", 10_000)
    left = first.path_for_new("killed in the middle")
    left.write_bytes(b"%PDF-" + b"x" * 500)
    os.utime(left, (time.time() - 3600, time.time() - 3600))
    second = DiskCache(tmp_path / "books", 10_000)
    running = second.path_for_new("being written now")
    running.write_bytes(b"%PDF-")
    second.start_index_scan().join(5)
    assert not left.exists()
    assert running.exists()
