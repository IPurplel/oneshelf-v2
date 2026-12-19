from __future__ import annotations

import json
from typing import Any

import pytest

from oneshelf.api.schemas import EpubLocator, PagesLocator, ProgressWrite
from oneshelf.config import Config
from oneshelf.core.diskcache import DiskCache
from oneshelf.progress import service as progress
from oneshelf.reader.epub import manifest_key, spine_key
from oneshelf.reader.fetcher import ReaderFetcher, UnitRef, page_key
from oneshelf.reader.warm import warm_on_start
from oneshelf.settings import defaults
from oneshelf.sources.base import Priority
from oneshelf.sources.fake import FakeAdapter
from oneshelf.sources.registry_core import SimpleRegistry
from tests import factories
from tests.unit.reader.conftest import Rig


def read_progress(conn: Any, pid: str, unit_id: str, page: int, count: int = 6) -> None:
    progress.write(
        conn,
        pid,
        unit_id,
        ProgressWrite(
            base_revision=0,
            locator=PagesLocator(type="pages", page_index=page, page_count=count),
            fraction=0.4,
            client_id="c",
        ),
    )


def fill_chapter(rig: Rig, unit: UnitRef) -> None:
    fake = FakeAdapter()
    f = ReaderFetcher(SimpleRegistry([fake]), rig.caches, workers=2)
    desc = f.descriptor(unit, Priority.VIEW)
    for i in range(desc.count):
        f.page(unit, desc, i, Priority.VIEW, timeout_s=5)
    f.close()
    rig.caches.mem._data.clear()  # type: ignore[attr-defined]  # a restart: disk keeps it, RAM is empty


def test_warm_promotes_descriptor_and_page_window_without_network(
    rig: Rig, conn: Any, config: Config
) -> None:
    profile = factories.make_profile(conn, name="W")
    work, track, units = factories.seed_fake(conn)[0:3]
    u = units[0]
    ref = UnitRef(u.id, "fake", u.source_key, "orig")
    fill_chapter(rig, ref)
    read_progress(conn, profile.id, u.id, 3)

    reads: list[str] = []
    real_get = DiskCache.get

    def spy(self: DiskCache, key: str):  # type: ignore[no-untyped-def]
        reads.append(key)
        return real_get(self, key)

    DiskCache.get = spy  # type: ignore[method-assign]
    try:
        warm_on_start(config.db_path, rig.caches).join(10)
    finally:
        DiskCache.get = real_get  # type: ignore[method-assign]

    mem = rig.caches.mem
    assert mem.contains("descriptors", f"desc:{u.id}:orig")
    from oneshelf.sources.base import PageDescriptor

    desc = PageDescriptor.from_json(json.loads(rig.caches.descriptors.get(f"desc:{u.id}:orig").data))  # type: ignore[union-attr]
    for i in range(6):  # 6 pages, saved page 3: window 1..5
        assert mem.contains("pages", page_key(ref, desc, i)) == (1 <= i <= 5)
    page_reads = [k for k in reads if k.startswith("page:")]
    assert page_reads == sorted(page_reads, key=rig.caches.pages._hash)  # type: ignore[attr-defined]  # path order


def test_warm_stops_at_the_byte_budget(
    rig: Rig, conn: Any, config: Config, monkeypatch: pytest.MonkeyPatch
) -> None:
    profile = factories.make_profile(conn, name="W")
    units = factories.seed_fake(conn)[2]
    ref = UnitRef(units[0].id, "fake", units[0].source_key, "orig")
    fill_chapter(rig, ref)
    read_progress(conn, profile.id, units[0].id, 2)
    monkeypatch.setattr(defaults, "RAM_WARM_MAX_BYTES", 1500)
    warm_on_start(config.db_path, rig.caches).join(10)
    pages = [k for k in range(6) if rig.caches.mem.contains("pages", f"page:{ref.unit_id}:v1:orig:{k}")]
    assert 0 < len(pages) < 5


def test_warm_epub_manifest_and_saved_spine_item(rig: Rig, conn: Any, config: Config) -> None:
    profile = factories.make_profile(conn, name="W")
    u = factories.make_units(conn, factories.make_track(conn, factories.make_work(conn).id).id, 1)[0]
    rig.caches.book_html.put_json(manifest_key(u.id), {"spine": []})
    rig.caches.book_html.put_bytes(spine_key(u.id, 1), b"<!doctype html><p>x", "text/html; charset=utf-8")
    rig.caches.book_html.put_bytes(spine_key(u.id, 0), b"<!doctype html><p>y", "text/html; charset=utf-8")
    rig.caches.mem._data.clear()  # type: ignore[attr-defined]
    progress.write(
        conn,
        profile.id,
        u.id,
        ProgressWrite(
            base_revision=0,
            locator=EpubLocator(type="epub", spine_index=1, progression=0.2, spine_count=3),
            fraction=0.1,
            client_id="c",
        ),
    )
    warm_on_start(config.db_path, rig.caches).join(10)
    assert rig.caches.mem.contains("book_html", manifest_key(u.id))
    assert rig.caches.mem.contains("book_html", spine_key(u.id, 1))
    assert not rig.caches.mem.contains("book_html", spine_key(u.id, 0))


def test_warm_returns_at_once_and_survives_an_empty_database(rig: Rig, config: Config) -> None:
    th = warm_on_start(config.db_path.with_name("missing.db"), rig.caches)
    th.join(10)
    assert not th.is_alive()
