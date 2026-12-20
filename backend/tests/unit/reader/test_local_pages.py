"""reader.local.LocalPages: CBZ pages into the RAM tier through a bounded zip-handle cache (plan P3-3 item 2)."""

from __future__ import annotations

from pathlib import Path

import pytest

from oneshelf.core.memcache import MemCache
from oneshelf.files import cbz
from oneshelf.files.local_index import LocalIndex
from oneshelf.files.types import LocalFile
from oneshelf.reader.local import LocalPages
from oneshelf.settings import defaults
from tests.fakes.content_store import FakeContentStore

IMAGES = Path(__file__).resolve().parents[2] / "fixtures" / "images"


def make_cbz(store: FakeContentStore, unit_id: str, n: int = 3, rel: str | None = None) -> LocalFile:
    src = [IMAGES / ("valid.jpg" if i % 2 == 0 else "valid.png") for i in range(n)]
    staged = cbz.write_cbz(store.root / f"{unit_id}.stage.cbz", src, info=None)
    return store.commit(
        None, staged, unit_id=unit_id, target_rel=rel or f"library/{unit_id}.cbz", origin="download"
    )


@pytest.fixture
def mem() -> MemCache:
    return MemCache(64 * 2**20)


@pytest.fixture
def store(tmp_path: Path) -> FakeContentStore:
    return FakeContentStore(tmp_path / "content", LocalIndex())


def test_descriptor_lists_members_in_order_with_local_quality(store: FakeContentStore, mem: MemCache) -> None:
    entry = make_cbz(store, "u1", 3)
    desc = LocalPages(store, mem).descriptor(entry)
    assert desc.items == tuple(entry.page_names)
    assert desc.count == 3
    assert desc.version == entry.version
    assert desc.quality == "local"


def test_page_reads_member_then_hits_ram(store: FakeContentStore, mem: MemCache) -> None:
    entry = make_cbz(store, "u1")
    lp = LocalPages(store, mem)
    assert lp.cached(entry, 1) is False
    first = lp.page(entry, 1)
    assert first.media_type == "image/png"
    assert first.data and first.data[:4] == b"\x89PNG"
    assert lp.cached(entry, 1) is True
    store.path_of(entry).unlink()  # the second read can only come from RAM
    again = lp.page(entry, 1)
    assert again.tier == "ram" and again.data == first.data


def test_page_key_is_namespaced_by_version(store: FakeContentStore, mem: MemCache) -> None:
    entry = make_cbz(store, "u1")
    LocalPages(store, mem).page(entry, 0)
    assert mem.contains("local_pages", f"lpage:u1:{entry.version}:0")


def test_oversized_member_is_refused(
    store: FakeContentStore, mem: MemCache, monkeypatch: pytest.MonkeyPatch
) -> None:
    entry = make_cbz(store, "u1")
    monkeypatch.setattr(defaults, "PAGE_MAX_BYTES", 10)
    with pytest.raises(cbz.CbzInvalid):
        LocalPages(store, mem).page(entry, 0)


def test_index_out_of_range_is_an_error(store: FakeContentStore, mem: MemCache) -> None:
    entry = make_cbz(store, "u1", 2)
    with pytest.raises(IndexError):
        LocalPages(store, mem).page(entry, 2)


def test_open_handles_are_bounded(store: FakeContentStore, mem: MemCache) -> None:
    lp = LocalPages(store, mem)
    entries = [make_cbz(store, f"u{i}") for i in range(defaults.LOCAL_OPEN_HANDLES + 4)]
    for e in entries:
        lp.page(e, 0)
        assert lp.open_handles() <= defaults.LOCAL_OPEN_HANDLES
    assert lp.open_handles() == defaults.LOCAL_OPEN_HANDLES
    lp.page(entries[0], 1)  # an evicted archive reopens transparently
    lp.close()
    assert lp.open_handles() == 0


# ---- prefetch and warm-up of local units (plan P3-3 item 4) ------------------------------------------------
from collections.abc import Callable  # noqa: E402

from oneshelf.reader import prefetch  # noqa: E402
from oneshelf.reader.fetcher import UnitRef  # noqa: E402
from oneshelf.sources.base import Priority  # noqa: E402
from tests.unit.reader.conftest import Rig  # noqa: E402


def local_ref(entry: LocalFile) -> UnitRef:
    return UnitRef(entry.unit_id, "fake", "fm-1", "local", "images", entry)


def test_ahead_window_of_a_local_unit_is_bounded(store: FakeContentStore, mem: MemCache) -> None:
    entry = make_cbz(store, "big", 40)
    ref = local_ref(entry)
    desc = LocalPages(store, mem).descriptor(entry)
    jobs = prefetch.on_page_list(ref, desc, set(), None)
    assert [j.index for j in jobs] == list(range(defaults.PDF_AHEAD_PAGES))
    assert all(j.priority is Priority.AHEAD for j in jobs)
    view = prefetch.on_view(ref, desc, 20, set())
    assert max(j.index for j in view if j.index is not None) < 20 + defaults.PDF_AHEAD_PAGES  # type: ignore[type-var]
    assert not any(
        j.index < 19 for j in view if j.index is not None and j.priority is Priority.AHEAD
    )  # no wrap


def test_scheduling_local_units_reads_the_cbz_and_never_calls_the_adapter(
    rig: Rig, store: FakeContentStore, make_unit: Callable[..., UnitRef]
) -> None:
    fake, fetcher = rig.make()
    fetcher.attach_local(store.index, store)
    cur, nxt = make_cbz(store, "cur", 12), make_cbz(store, "nxt", 12)
    ref, nref = local_ref(cur), local_ref(nxt)
    desc = fetcher.descriptor(ref, Priority.VIEW)
    assert desc.quality == "local"
    jobs = prefetch.on_page_list(ref, desc, set(), nref)
    fetcher.schedule(ref, jobs)
    assert fetcher.wait_idle(10)
    lp = fetcher.local_pages
    assert lp is not None
    assert all(lp.cached(cur, i) for i in range(defaults.PDF_AHEAD_PAGES))
    assert all(lp.cached(nxt, i) for i in range(defaults.NEXT_UNIT_WARM_PAGES))
    assert not lp.cached(nxt, defaults.NEXT_UNIT_WARM_PAGES)
    assert fake.calls == []


def test_warm_promotes_local_pages_from_the_content_disk(
    rig: Rig, store: FakeContentStore, config: object, tmp_path: Path
) -> None:
    import sqlite3

    from oneshelf.api.schemas import PagesLocator, ProgressWrite
    from oneshelf.config import Config
    from oneshelf.db.connection import connect
    from oneshelf.db.migrate import migrate
    from oneshelf.progress import service as progress
    from oneshelf.reader.warm import warm_on_start
    from tests import factories

    cfg = Config(data_dir=tmp_path / "wdata", ram_cache_bytes=64 * 2**20)
    cfg.data_dir.mkdir(parents=True)
    migrate(cfg.db_path, cfg.snapshots_dir)
    conn: sqlite3.Connection = connect(cfg.db_path)
    profile = factories.make_profile(conn, name="W")
    unit = factories.seed_fake(conn)[2][0]
    entry = make_cbz(store, unit.id, 12)
    progress.write(
        conn,
        profile.id,
        unit.id,
        ProgressWrite(
            base_revision=0,
            locator=PagesLocator(type="pages", page_index=6, page_count=12),
            fraction=0.5,
            client_id="c",
        ),
    )
    lp = LocalPages(store, rig.caches.mem)
    warm_on_start(cfg.db_path, rig.caches, local_index=store.index, local_pages=lp).join(10)
    assert [lp.cached(entry, i) for i in range(12)] == [4 <= i <= 8 for i in range(12)]
    conn.close()


def test_a_handle_evicted_between_lookup_and_read_is_retried_once(
    store: FakeContentStore, mem: MemCache
) -> None:
    entry = make_cbz(store, "u-race")
    lp = LocalPages(store, mem)
    real = lp._handle  # noqa: SLF001
    first = [True]

    def racing(e: LocalFile):  # type: ignore[no-untyped-def]
        h = real(e)
        if first[0]:  # another thread evicts and closes the handle right after our lookup
            first[0] = False
            h.z.close()
            lp._handles.clear()  # noqa: SLF001
        return h

    lp._handle = racing  # type: ignore[method-assign]  # noqa: SLF001
    assert lp.page(entry, 0).data
