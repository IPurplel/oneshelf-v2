from __future__ import annotations

from collections.abc import Callable, Iterator
from pathlib import Path

import pytest

from oneshelf.config import Config
from oneshelf.core.caches import Caches, build_caches
from oneshelf.reader.fetcher import ReaderFetcher, UnitRef
from oneshelf.sources.base import HostClass
from oneshelf.sources.fake import FakeAdapter
from oneshelf.sources.registry_core import SimpleRegistry


def fake_classes(concurrency: int = 2) -> tuple[HostClass, ...]:
    return (HostClass("fake", ("fake.test",), rate_per_s=1000.0, burst=1000, concurrency=concurrency),)


class Rig:
    def __init__(self, tmp: Path) -> None:
        self.tmp = tmp
        self.caches: Caches = build_caches(Config(data_dir=tmp / "data", ram_cache_bytes=64 * 2**20))
        self.fakes: list[FakeAdapter] = []
        self.fetchers: list[ReaderFetcher] = []

    def make(
        self, *, latency_s: float = 0.0, concurrency: int = 2, workers: int = 8, **kw: object
    ) -> tuple[FakeAdapter, ReaderFetcher]:
        fake = FakeAdapter(latency_s=latency_s, host_classes=fake_classes(concurrency))
        fetcher = ReaderFetcher(SimpleRegistry([fake]), self.caches, workers=workers, **kw)  # type: ignore[arg-type]
        self.fakes.append(fake)
        self.fetchers.append(fetcher)
        return fake, fetcher


@pytest.fixture
def rig(tmp_path: Path) -> Iterator[Rig]:
    r = Rig(tmp_path)
    yield r
    for f in r.fetchers:
        f.close()


@pytest.fixture
def make_unit() -> Callable[..., UnitRef]:
    def make(key: str = "fm-1", uid: str | None = None) -> UnitRef:
        return UnitRef(uid or f"unit-{key}", "fake", key, "orig")

    return make
