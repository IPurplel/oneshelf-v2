"""Home-server-only checks of 3asq and Noor Book (P2b). Skipped unless ONESHELF_LIVE=1 and ``-m live``.

Run on the home server, from backend/:

    ONESHELF_LIVE=1 ONESHELF_LIVE_REPORT=/tmp/arabic-live.json uv run pytest -m live tests/live/test_live_arabic_sources.py -s

Optional: ONESHELF_NOORBOOK_FILE_HOST=<host> once step 0 found a public PDF host (O-10). Every result is
printed and, with ONESHELF_LIVE_REPORT, written as JSON, to be pasted into docs/source-ledger/{3asq,noorbook}.md.
The transport is the project's own SourceHttp (honest UA, robots gate, governor): nothing here is a workaround.
The wiring below follows docs/plan/phase-1.md 4.4 (P2a's SourceHttp/ClientPool/RobotsGate/EgressPolicy).
"""

from __future__ import annotations

import json
import os
import time
from collections.abc import Callable
from io import BytesIO
from typing import Any

import pytest

from oneshelf.sources.base import Priority, SourceError, Ticket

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
        with open(path, "w", encoding="utf-8") as f:
            json.dump(REPORT, f, ensure_ascii=False, indent=2, default=str)


def _timed(fn: Callable[[], Any]) -> tuple[Any, float]:
    t0 = time.perf_counter()
    out = fn()
    return out, round((time.perf_counter() - t0) * 1000)


def _bind(adapter: Any, hosts: tuple[str, ...]) -> Any:
    from oneshelf.config import Config
    from oneshelf.sources.governor import Governor
    from oneshelf.sources.http import ClientPool, SourceHttp  # P2a
    from oneshelf.sources.policy import EgressPolicy  # P2a
    from oneshelf.sources.robots import RobotsGate  # P2a

    cfg = Config.from_env({})
    gov = Governor(adapter.host_classes)
    pool = ClientPool(cfg)
    robots = RobotsGate(pool, ua_token="OneShelf", ttl_s=3600)  # P2a signature may add governor wiring
    http = SourceHttp(
        source_id=adapter.info.id,
        pool=pool,
        policy=EgressPolicy(allowed_hosts=hosts),
        robots=robots,
        governor=gov,
    )
    adapter.bind_http(http)
    return http


def _robots(http: Any, urls: list[str]) -> dict[str, str]:
    import httpx

    out: dict[str, str] = {}
    for u in urls:
        try:
            http._robots.check(httpx.URL(u), Ticket(Priority.INTERACTIVE))  # noqa: SLF001
            out[u] = "allowed"
        except SourceError as e:
            out[u] = f"{e.code}: {e.detail}"
    return out


@pytest.fixture(scope="module")
def threeasq() -> Any:
    from oneshelf.settings import defaults
    from oneshelf.sources.threeasq import ThreeAsqAdapter

    a = ThreeAsqAdapter()
    a.http = _bind(a, defaults.THREEASQ_HOSTS)
    return a


@pytest.fixture(scope="module")
def noorbook() -> Any:
    from oneshelf.settings import defaults
    from oneshelf.sources.noorbook import NoorBookAdapter

    host = os.environ.get("ONESHELF_NOORBOOK_FILE_HOST")
    a = NoorBookAdapter(file_hosts=(host,) if host else ())
    a.http = _bind(a, defaults.NOORBOOK_HOSTS + ((host,) if host else ()))
    return a


def test_3asq_robots_verdicts(threeasq: Any) -> None:
    base = "https://3asq.online"
    _record(
        "3asq.robots",
        _robots(
            threeasq.http,
            [
                f"{base}/?s=test&post_type=wp-manga",
                f"{base}/manga/one-piece/",
                f"{base}/manga/one-piece/ajax/chapters/?t=1",
                f"{base}/manga/one-piece/1/",
                f"{base}/wp-content/uploads/2025/01/x.jpg",
            ],
        ),
    )


def test_3asq_search_work_catalogue_and_first_image(threeasq: Any) -> None:
    from PIL import Image

    res, ms = _timed(lambda: threeasq.search("one piece", 1, languages=["ar"]))
    _record("3asq.search", {"ms": ms, "items": len(res.items), "next_page": res.next_page})
    assert res.items
    key = res.items[0].source_key
    work, ms = _timed(lambda: threeasq.get_work(key))
    _record("3asq.work", {"ms": ms, "key": key, "type": work.content_type, "title": work.title})
    first_page: list[Any] = []
    cat, ms = _timed(
        lambda: threeasq.list_units(
            key,
            "ar",
            ticket=Ticket(Priority.INTERACTIVE),
            progress=lambda b: first_page.append(len(b)) or False,
        )
    )
    _record(
        "3asq.catalogue_page1",
        {"ms": ms, "units": len(cat.units), "stopped_early": cat.stopped_early, "batch": first_page},
    )
    assert cat.units
    unit = cat.units[-1].source_key
    desc, ms = _timed(lambda: threeasq.page_descriptor(unit, ticket=Ticket(Priority.VIEW)))
    _record("3asq.chapter_html", {"ms": ms, "unit": unit, "images": desc.count})
    img, ms = _timed(lambda: threeasq.fetch_page(unit, desc, 0, ticket=Ticket(Priority.VIEW)))
    pil = Image.open(BytesIO(img.data))
    pil.load()
    _record(
        "3asq.first_image", {"ms": ms, "bytes": len(img.data), "size": pil.size, "media_type": img.media_type}
    )


def test_noorbook_robots_verdicts(noorbook: Any) -> None:
    base = "https://www.noor-book.com"
    _record(
        "noorbook.robots",
        _robots(
            noorbook.http,
            [
                f"{base}/?search_for=test",
                f"{base}/en/ebook-test-pdf",
                f"{base}/publice/covers_cache_jpg/x.jpg",
            ],
        ),
    )


def test_noorbook_search_and_book_page_or_recorded_transport_failure(noorbook: Any) -> None:
    try:
        res, ms = _timed(lambda: noorbook.search("الليالي البيضاء", 1, languages=["ar"]))
    except SourceError as e:
        _record("noorbook.transport", {"status": noorbook.status(), "error": f"{e.code}: {e.detail}"})
        assert noorbook.status()[0] == "unavailable"  # O-7: the recorded failure class is the result
        return
    _record("noorbook.search", {"ms": ms, "items": len(res.items)})
    assert res.items
    key = res.items[0].source_key
    work, ms = _timed(lambda: noorbook.get_work(key))
    _record(
        "noorbook.work",
        {"ms": ms, "title": work.title, "creator": work.creator, "lang": work.original_language},
    )
    cat = noorbook.list_units(key, "ar")
    _record("noorbook.unit", {"availability": cat.units[0].availability})
    if "book_file" in noorbook.info.capabilities and cat.units[0].availability == "available":
        import tempfile
        from pathlib import Path

        from oneshelf.settings import defaults

        ref = noorbook.book_file(key)
        with tempfile.TemporaryDirectory() as d:
            dest = Path(d) / "b.pdf"
            n, ms = _timed(
                lambda: noorbook.fetch_book(
                    ref, dest, max_bytes=defaults.PDF_MAX_BYTES, ticket=Ticket(Priority.VIEW)
                )
            )
            _record("noorbook.pdf", {"ms": ms, "bytes": n, "host": ref.url.split("/")[2]})
            # rendering the first page needs P3b's renderer: skipped until it is merged
            pytest.importorskip("oneshelf.reader.pdf_worker")
