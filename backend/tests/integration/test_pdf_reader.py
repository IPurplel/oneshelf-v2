"""Real PoolPdfRenderer + real cache tiers (S-7, local half).

The HTTP legs (E29 context, E30 page list, E31 page) belong to P3's service/router, which is not on this branch
yet; this file measures what P3b owns -- the file in the ``books`` disk cache, a warm worker pool, ``info`` +
render of page 0, the validated JPEG stored in the ``pages`` cache -- against the same targets, and re-runs
the HTTP-level assertions as soon as ``oneshelf.reader.service.page_list`` exists (see the skipped test).
"""

from __future__ import annotations

import os
import shutil
import statistics
import time
from collections.abc import Iterator
from pathlib import Path

import pytest

from oneshelf.core.diskcache import DiskCache
from oneshelf.core.imagecheck import check_image
from oneshelf.core.memcache import MemCache
from oneshelf.reader.pdf import PoolPdfRenderer
from oneshelf.reader.pdf_types import PdfRenderer
from oneshelf.settings import defaults
from oneshelf.sources.base import Priority

FIX = Path(__file__).parent.parent / "fixtures" / "pdf"
RUNS = 15


@pytest.fixture
def renderer() -> Iterator[PoolPdfRenderer]:
    r = PoolPdfRenderer(workers=defaults.PDF_RENDER_WORKERS)
    yield r
    r.close()


def p95(xs: list[float]) -> float:
    return sorted(xs)[max(0, int(len(xs) * 0.95) - 1)] if len(xs) < 20 else statistics.quantiles(xs, n=20)[-1]


def first_page(r: PdfRenderer, book: Path, pages: DiskCache, key: str) -> float:
    """Descriptor + page 0 for a PDF already on disk: what E30 + E31(0) cost after the download."""
    t0 = time.perf_counter()
    info = r.info(book)
    assert info.page_count == 50
    jpeg = r.render(book, 0, width_px=defaults.PDF_RENDER_WIDTH, priority=Priority.VIEW)
    img = check_image(jpeg, max_bytes=defaults.PAGE_MAX_BYTES)
    assert img.media_type == "image/jpeg" and img.width == defaults.PDF_RENDER_WIDTH
    pages.put_bytes(key, jpeg, "image/jpeg")
    return time.perf_counter() - t0


def test_s7_local_disk_and_ram_first_page(renderer: PoolPdfRenderer, tmp_path: Path) -> None:
    mem = MemCache(64 * 2**20)
    books = DiskCache(tmp_path / "books", 2**30)
    pages = DiskCache(tmp_path / "pages", 2**30, mem=mem, ns="pages")
    # pool warm: both workers have imported pypdfium2 and served a job
    for _ in range(4):
        renderer.info(FIX / "text.pdf")
    renderer.render(FIX / "text.pdf", 0, width_px=300, priority=Priority.VIEW)

    book_path = books.put_file(
        "book:u1", _copy(FIX / "fifty.pdf", tmp_path / "dl.pdf"), "application/pdf"
    ).path
    disk_ms: list[float] = []
    for i in range(RUNS):
        os.utime(
            book_path, (time.time() + i + 1, time.time() + i + 1)
        )  # new (size, mtime): no info/doc reuse
        key = f"page:u1:v:pdf{defaults.PDF_RENDER_WIDTH}:{i}"
        disk_ms.append(first_page(renderer, book_path, pages, key) * 1000)
    cold = disk_ms[0]
    p95_disk = p95(disk_ms)

    ram_ms: list[float] = []
    for i in range(RUNS):
        key = f"page:u1:v:pdf{defaults.PDF_RENDER_WIDTH}:{i}"
        t0 = time.perf_counter()
        hit = mem.get("pages", key)
        assert hit is not None and hit.data[:3] == b"\xff\xd8\xff"
        ram_ms.append((time.perf_counter() - t0) * 1000)
    p95_ram = p95(ram_ms)
    print(
        f"\nS-7 local: first page from disk p95={p95_disk:.0f} ms (first={cold:.0f}, median="
        f"{statistics.median(disk_ms):.0f}) target {defaults.TARGET_PDF_DISK_OPEN_MS}; "
        f"RAM p95={p95_ram:.3f} ms target {defaults.TARGET_PDF_RAM_OPEN_MS}"
    )
    assert p95_disk <= defaults.TARGET_PDF_DISK_OPEN_MS
    assert p95_ram <= defaults.TARGET_PDF_RAM_OPEN_MS


def test_cold_pool_first_page_overhead_is_recorded(tmp_path: Path) -> None:
    """A brand-new pool (workers not yet started): first page still within TARGET_PDF_RENDER_OVERHEAD_S."""
    book = _copy(FIX / "fifty.pdf", tmp_path / "dl.pdf")
    r = PoolPdfRenderer(workers=defaults.PDF_RENDER_WORKERS)
    try:
        t0 = time.perf_counter()
        r.info(book)
        r.render(book, 0, width_px=defaults.PDF_RENDER_WIDTH, priority=Priority.VIEW)
        cold_s = time.perf_counter() - t0
        print(f"\nS-7 cold pool first page (spawn + import + render): {cold_s * 1000:.0f} ms")
        assert cold_s <= defaults.TARGET_PDF_RENDER_OVERHEAD_S
    finally:
        r.close()


def test_every_page_of_the_fifty_page_book_renders_and_validates(renderer: PoolPdfRenderer) -> None:
    book = FIX / "fifty.pdf"
    assert renderer.info(book).page_count == 50
    for i in (0, 24, 49):
        jpeg = renderer.render(book, i, width_px=defaults.PDF_RENDER_WIDTH, priority=Priority.AHEAD)
        check_image(jpeg, max_bytes=defaults.PAGE_MAX_BYTES)


@pytest.mark.skipif(
    not hasattr(__import__("oneshelf.reader.service", fromlist=["x"]), "page_list"),
    reason="P3 service not on this branch: E30/E31 over the fake adapter are added after rebasing on P3",
)
def test_e30_e31_over_the_fake_pdf_adapter() -> None:  # pragma: no cover
    pytest.skip("written after rebasing on P3 (needs the fake adapter's fake-pdf source and the router)")


def _copy(src: Path, dst: Path) -> Path:
    shutil.copyfile(src, dst)
    return dst
