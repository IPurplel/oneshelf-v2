"""S-10 and S-11, local halves (plan P3-3; the HDD/live halves belong to ``scripts/bench_open.py``).

S-10: a local CBZ page opens (E29 + E30 + E31 of the first page) in <= TARGET_LOCAL_RAM_OPEN_MS from the RAM tier and
p95 <= TARGET_LOCAL_DISK_OPEN_MS when the RAM tier is cold. S-11: the first open of a local EPUB (manifest + first
spine item) takes <= TARGET_LOCAL_EPUB_FIRST_OPEN_MS. Numbers are printed (run with -s) and asserted.
"""

from __future__ import annotations

import hashlib
import math
import statistics
import time
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from oneshelf.files import cbz
from oneshelf.files.types import StagedFile
from oneshelf.settings import defaults
from tests.fakes.content_store import FakeContentStore
from tests.fixtures.epub import build as epub_build
from tests.integration.reader.conftest import IMAGES, Seeded

RUNS = 20
PAGES = 30


def p95(xs: list[float]) -> float:
    return sorted(xs)[math.ceil(0.95 * len(xs)) - 1]


@pytest.fixture
def rig(signed_in: TestClient, tmp_path: Path) -> Iterator[tuple[TestClient, FakeContentStore]]:
    index = signed_in.app.state.local_index  # type: ignore[attr-defined]
    store = FakeContentStore(tmp_path / "content", index)
    signed_in.app.state.fetcher.attach_local(index, store)  # type: ignore[attr-defined]
    yield signed_in, store


def open_cbz(c: TestClient, unit_id: str) -> float:
    """E29 + E30 + E31(0), the three requests a reader makes to show page one; milliseconds."""
    t0 = time.perf_counter()
    assert c.get(f"/api/reader/units/{unit_id}").status_code == 200
    pages = c.get(f"/api/reader/units/{unit_id}/pages").json()
    r = c.get(pages["pages"][0]["url"])
    assert r.status_code == 200
    return (time.perf_counter() - t0) * 1000


def test_s10_local_cbz_page_open(
    rig: tuple[TestClient, FakeContentStore], seed: Callable[..., Seeded]
) -> None:
    c, store = rig
    units = seed("fake-long").units[:RUNS]
    big = [IMAGES / "big.jpg"] * PAGES  # ~370 KB each: a realistic page
    for i, u in enumerate(units):
        staged = cbz.write_cbz(store.root / f"s{i}.cbz", big, info=None)
        store.commit(None, staged, unit_id=u.id, target_rel=f"library/{u.id}.cbz", origin="download")
    fetcher = c.app.state.fetcher  # type: ignore[attr-defined]
    cold: list[float] = []
    for u in units:  # RAM tier cold: every open reads its archive from the content disk
        fetcher.caches.mem._data.clear()
        cold.append(open_cbz(c, u.id))
        assert fetcher.wait_idle(15)
    warm: list[float] = []
    for u in units:  # RAM tier warm (the prefetch of the cold pass filled it for the window)
        warm.append(open_cbz(c, u.id))
    print(  # noqa: T201
        f"S-10 local CBZ: cold-RAM median {statistics.median(cold):.1f} ms, p95 {p95(cold):.1f} ms "
        f"(target {defaults.TARGET_LOCAL_DISK_OPEN_MS}); RAM median {statistics.median(warm):.1f} ms, "
        f"p95 {p95(warm):.1f} ms (target {defaults.TARGET_LOCAL_RAM_OPEN_MS})"
    )
    assert p95(cold) <= defaults.TARGET_LOCAL_DISK_OPEN_MS
    assert statistics.median(warm) <= defaults.TARGET_LOCAL_RAM_OPEN_MS
    assert p95(warm) <= defaults.TARGET_LOCAL_RAM_OPEN_MS


def test_s10_a_ram_hit_reads_no_file(
    rig: tuple[TestClient, FakeContentStore], seed: Callable[..., Seeded]
) -> None:
    c, store = rig
    u = seed("fake-manga").unit("fm-1")
    staged = cbz.write_cbz(store.root / "s.cbz", [IMAGES / "valid.png"] * 3, info=None)
    entry = store.commit(None, staged, unit_id=u.id, target_rel="library/a.cbz", origin="download")
    url = c.get(f"/api/reader/units/{u.id}/pages").json()["pages"][1]["url"]
    assert c.get(url).status_code == 200
    assert c.app.state.fetcher.wait_idle(10)  # type: ignore[attr-defined]
    store.path_of(entry).unlink()  # the archive is gone: only the RAM tier can answer
    c.app.state.fetcher.local_pages.close()  # type: ignore[attr-defined]
    r = c.get(url)
    assert r.status_code == 200 and r.headers["x-oneshelf-cache"] == "ram"


def test_s11_local_epub_first_open(
    rig: tuple[TestClient, FakeContentStore], seed: Callable[..., Seeded]
) -> None:
    c, store = rig
    chapters = {
        f"ch{i}.xhtml": "<h1>x</h1>" + "<p>lorem text paragraph for size</p>" * 400 for i in range(12)
    }
    data = epub_build.epub(chapters)
    times: list[float] = []
    for n, book in enumerate(seed("fake-long").units[:RUNS]):  # the file decides the kind, not the work type
        p = store.root / f"b{n}.epub"
        p.write_bytes(data)
        staged = StagedFile(p, "epub", len(data), hashlib.sha256(data + bytes([n])).hexdigest(), (), None)
        store.commit(None, staged, unit_id=book.id, target_rel=f"library/{n}.epub", origin="download")
        t0 = time.perf_counter()
        assert c.get(f"/api/reader/units/{book.id}").status_code == 200
        man = c.get(f"/api/reader/units/{book.id}/book")
        assert man.status_code == 200
        assert c.get(man.json()["spine"][0]["url"]).status_code == 200
        times.append((time.perf_counter() - t0) * 1000)
    print(
        f"S-11 local EPUB first open: median {statistics.median(times):.1f} ms, p95 {p95(times):.1f} ms (target {defaults.TARGET_LOCAL_EPUB_FIRST_OPEN_MS})"
    )  # noqa: T201
    assert p95(times) <= defaults.TARGET_LOCAL_EPUB_FIRST_OPEN_MS
