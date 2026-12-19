"""Home-server-only check of arXiv (P2-4, V-4). Skipped unless ONESHELF_LIVE=1 and ``-m live``.

Run on the home server, from backend/:

    ONESHELF_LIVE=1 ONESHELF_LIVE_REPORT=/tmp/arxiv-live.json uv run pytest -m live tests/live/test_live_arxiv.py -s

Records the exact robots.txt of both hosts, one search, one work, one PDF (download time) and the first page
rendered by the real renderer. Paste the printed lines into docs/source-ledger/arxiv.md (V-4). If the
``export.arxiv.org`` robots test reports ``/api`` disallowed, stop: owner decision O-15 (reduced mode).
The transport is the project's own SourceHttp (honest UA, robots gate, governor): nothing here is a workaround.
"""

from __future__ import annotations

import json
import os
import time
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest

from oneshelf.config import Config
from oneshelf.settings import defaults
from oneshelf.sources.arxiv import ArxivAdapter
from oneshelf.sources.base import Priority, Ticket
from oneshelf.sources.http import build_http

pytestmark = [
    pytest.mark.live,
    pytest.mark.skipif(os.environ.get("ONESHELF_LIVE") != "1", reason="live tests need ONESHELF_LIVE=1"),
]

REPORT: dict[str, Any] = {}


def _record(key: str, value: Any) -> None:
    REPORT[key] = value
    print(f"[live] {key}: {value}")  # noqa: T201
    path = os.environ.get("ONESHELF_LIVE_REPORT")
    if path:
        Path(path).write_text(json.dumps(REPORT, ensure_ascii=False, indent=2, default=str), encoding="utf-8")


def _timed(fn: Callable[[], Any]) -> tuple[Any, float]:
    t0 = time.perf_counter()
    out = fn()
    return out, round((time.perf_counter() - t0) * 1000)


@pytest.fixture(scope="module")
def adapter() -> Iterator[ArxivAdapter]:
    ad = ArxivAdapter(reduced=False)  # the live check always exercises the API; reduced is decided from it
    ad.bind_stack(build_http("arxiv", Config.from_env({}), defaults.ARXIV_HOSTS, ad.host_classes))
    yield ad
    ad.close()


def test_robots_of_both_hosts(adapter: ArxivAdapter) -> None:
    import httpx

    for host in ("export.arxiv.org", "arxiv.org"):
        r = httpx.get(
            f"https://{host}/robots.txt", headers={"User-Agent": "OneShelf/2 (home library)"}, timeout=20
        )
        _record(f"robots[{host}].status", r.status_code)
        _record(f"robots[{host}].text", r.text)
        assert r.status_code == 200


def test_one_search_and_its_work(adapter: ArxivAdapter) -> None:
    res, ms = _timed(lambda: adapter.search("transformer", 1, languages=["en"]))
    _record("search.ms", ms)
    _record("search.count", len(res.items))
    assert res.items and res.next_page == 2
    key = res.items[0].source_key
    work, ms = _timed(lambda: adapter.get_work(key))
    _record("work", {"key": key, "title": work.title, "ms": ms})
    [unit] = adapter.list_units(key, "en").units
    assert unit.availability == "available" and unit.published_at


def test_one_pdf_and_its_first_page(adapter: ArxivAdapter, tmp_path: Path) -> None:
    from oneshelf.reader.pdf import PoolPdfRenderer

    ref = adapter.book_file("1706.03762")  # "Attention Is All You Need"
    dest = tmp_path / "paper.pdf"
    n, ms = _timed(
        lambda: adapter.fetch_book(ref, dest, max_bytes=defaults.PDF_MAX_BYTES, ticket=Ticket(Priority.VIEW))
    )
    _record("pdf", {"bytes": n, "download_ms": ms})
    assert dest.read_bytes()[:5] == b"%PDF-"
    renderer = PoolPdfRenderer(workers=1)
    try:
        info = renderer.info(dest)
        jpeg, ms = _timed(
            lambda: renderer.render(dest, 0, width_px=defaults.PDF_RENDER_WIDTH, priority=Priority.VIEW)
        )
    finally:
        renderer.close()
    _record("pdf.first_page", {"pages": info.page_count, "render_ms": ms, "jpeg_bytes": len(jpeg)})
    assert jpeg[:3] == b"\xff\xd8\xff"
