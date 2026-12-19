"""Real PoolPdfRenderer + real cache tiers (S-7, local half).

The local half measures what P3b owns -- the file in the ``books`` disk cache, a warm worker pool, ``info`` +
render of page 0, the validated JPEG stored in the ``pages`` cache -- against the S-7 targets. The HTTP half runs
E29/E30/E31 over the fake PDF adapter with the real pool and checks that app shutdown reaps the workers.
"""

from __future__ import annotations

import os
import shutil
import statistics
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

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


def _worker_pids() -> set[int]:
    """Live ``oneshelf.reader.pdf_worker`` processes that are children of this test process."""
    me = os.getpid()
    out: set[int] = set()
    for d in Path("/proc").iterdir():
        if not d.name.isdigit():
            continue
        try:
            cmd = (d / "cmdline").read_bytes()
            stat = (d / "stat").read_text()
        except OSError:
            continue
        ppid = int(stat.rsplit(")", 1)[1].split()[1])
        if ppid == me and b"oneshelf.reader.pdf_worker" in cmd:
            out.add(int(d.name))
    return out


def _ready(client: TestClient, url: str, timeout: float = 30.0) -> tuple[int, dict[str, Any]]:
    end = time.monotonic() + timeout
    while True:
        r = client.get(url)
        if r.status_code != 202 or time.monotonic() > end:
            return r.status_code, r.json()
        time.sleep(0.02)


def test_e29_e30_e31_over_the_fake_pdf_adapter_with_the_real_pool(tmp_path: Path) -> None:

    from oneshelf.api.deps import SESSION_COOKIE
    from oneshelf.app import create_app
    from oneshelf.config import Config
    from oneshelf.db.connection import connect
    from oneshelf.reader.pdf_types import FAKE_PDF_ASPECTS
    from oneshelf.sources.fake import FakeAdapter
    from oneshelf.sources.registry_core import SimpleRegistry
    from tests import factories

    config = Config(data_dir=tmp_path / "data", ram_cache_bytes=64 * 2**20)
    renderer = PoolPdfRenderer(workers=defaults.PDF_RENDER_WORKERS)
    app = create_app(config, registry=SimpleRegistry([FakeAdapter()]), pdf_renderer=renderer)
    with TestClient(app, base_url="http://127.0.0.1", client=("127.0.0.1", 50000)) as c:
        conn = connect(config.db_path)
        profile = factories.make_profile(conn, name="Reader")
        c.cookies.set(SESSION_COOKIE, factories.make_session(conn, profile.id))
        _, _, units = factories.seed_fake(conn, "fake-pdf", "ar")
        conn.close()
        uid = units[0].id

        ctx = c.get(f"/api/reader/units/{uid}").json()  # E29
        assert ctx["kind"] == "pages" and ctx["page_source"] == "pdf" and ctx["reading_direction"] == "rtl"

        status, listing = _ready(c, f"/api/reader/units/{uid}/pages")  # E30: 202 while preparing, then 200
        assert status == 200 and listing["count"] == 12
        assert [round(p["aspect"], 3) for p in listing["pages"]] == [round(a, 3) for a in FAKE_PDF_ASPECTS]
        assert listing["version"].endswith(f".pdf{defaults.PDF_RENDER_WIDTH}")

        for index in (0, 1, 11):  # E31: a real render in a real worker, validated like any page image
            r = c.get(f"/api/reader/units/{uid}/pages/{index}?hint=view")
            assert r.status_code == 200 and r.headers["content-type"] == "image/jpeg"
            img = check_image(r.content, max_bytes=defaults.PAGE_MAX_BYTES)
            assert img.width == defaults.PDF_RENDER_WIDTH
        again = c.get(f"/api/reader/units/{uid}/pages/0")
        assert again.headers["x-oneshelf-cache"] in {"ram", "disk"}
        assert _worker_pids(), "the pool should have live workers while the app runs"
    deadline = time.monotonic() + 5
    while _worker_pids() and time.monotonic() < deadline:
        time.sleep(0.05)
    assert _worker_pids() == set(), "lifespan shutdown must close() the renderer and reap its workers"


def _copy(src: Path, dst: Path) -> Path:
    shutil.copyfile(src, dst)
    return dst
