"""DiskCache.get(promote=False): the download engine reads cached pages without flushing the RAM tier."""

from __future__ import annotations

from pathlib import Path

from oneshelf.core.diskcache import DiskCache
from oneshelf.core.memcache import MemCache

PNG = Path(__file__).parents[2].joinpath("fixtures/images/valid.png").read_bytes()


def make(tmp_path: Path) -> tuple[DiskCache, MemCache]:
    mem = MemCache(10_000_000)
    return DiskCache(tmp_path / "c", 10_000_000, mem=mem, ns="pages", min_age_s=0), mem


def test_default_get_promotes_a_disk_hit_into_ram(tmp_path: Path) -> None:
    cache, mem = make(tmp_path)
    cache.put_bytes("k", PNG, "image/png")
    mem.discard("pages", "k")
    assert not mem.contains("pages", "k")
    got = cache.get("k")
    assert got is not None and got.tier == "disk" and mem.contains("pages", "k")


def test_promote_false_serves_from_disk_and_leaves_ram_alone(tmp_path: Path) -> None:
    cache, mem = make(tmp_path)
    cache.put_bytes("k", PNG, "image/png")
    mem.discard("pages", "k")
    got = cache.get("k", promote=False)
    assert got is not None and got.data == PNG and got.media_type == "image/png"
    assert not mem.contains("pages", "k")


def test_promote_false_on_a_ram_hit_still_answers(tmp_path: Path) -> None:
    cache, mem = make(tmp_path)
    cache.put_bytes("k", PNG, "image/png")
    assert mem.contains("pages", "k")
    got = cache.get("k", promote=False)
    assert got is not None and got.tier == "ram" and got.data == PNG


def test_promote_false_does_not_refresh_recency(tmp_path: Path) -> None:
    cache, _ = make(tmp_path)
    cache.put_bytes("old", PNG, "image/png")
    cache.put_bytes("new", PNG, "image/png")
    cache.get("old", promote=False)
    assert list(cache._index)[0] == cache._hash("old")  # still the least recently used
    cache.get("old")
    assert list(cache._index)[-1] == cache._hash("old")


def test_a_miss_is_none(tmp_path: Path) -> None:
    cache, _ = make(tmp_path)
    assert cache.get("nope", promote=False) is None
