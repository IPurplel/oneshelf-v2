"""Home-server-only check of Safahat (P2-3, V-3). Skipped unless ONESHELF_LIVE=1 and ``-m live``.

Run on the home server, from backend/:

    ONESHELF_LIVE=1 ONESHELF_LIVE_REPORT=/tmp/safahat-live.json uv run pytest -m live tests/live/test_live_safahat.py -s

Results are printed (and written with ONESHELF_LIVE_REPORT) to be pasted into docs/source-ledger/safahat.md.
The cookie-less EPUB probe uses the adapter's own governed transport (honest UA, robots gate, governor, no cookie).
It runs only with ONESHELF_SAFAHAT_EPUB=1 (owner decision O-13: one EPUB opened).
"""

from __future__ import annotations

import json
import os
import time
from pathlib import Path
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


@pytest.fixture(scope="module")
def safahat() -> Any:
    from oneshelf.config import Config
    from oneshelf.settings import defaults
    from oneshelf.sources.governor import Governor
    from oneshelf.sources.http import ClientPool, SourceHttp
    from oneshelf.sources.policy import EgressPolicy
    from oneshelf.sources.robots import RobotsGate
    from oneshelf.sources.safahat import SafahatAdapter

    a = SafahatAdapter(book_files=True)  # the probe needs the file path even before the lead flips the flag
    gov = Governor(a.host_classes)
    pool = ClientPool(Config.from_env({}))
    http = SourceHttp(
        source_id="safahat",
        pool=pool,
        policy=EgressPolicy(allowed_hosts=defaults.SAFAHAT_HOSTS),
        robots=RobotsGate(pool, ua_token="OneShelf", ttl_s=3600),
        governor=gov,
    )
    a.bind_http(http)
    a.http = http
    return a


def test_robots_verdicts(safahat: Any) -> None:
    import httpx

    out: dict[str, str] = {}
    for u in (
        "https://www.safahat.org/search/keyword/%D8%AA%D8%A7%D8%B1%D9%8A%D8%AE/",
        "https://www.safahat.org/books/24716913/",
        "https://downloads.hindawi.org/covers/304x406/24716913.jpg",
        "https://downloads.hindawi.org/books/24716913.epub",
    ):
        try:
            safahat.http._robots.check(httpx.URL(u), Ticket(Priority.INTERACTIVE))  # noqa: SLF001
            out[u] = "allowed"
        except SourceError as e:
            out[u] = f"{e.code}: {e.detail}"
    _record("safahat.robots", out)


def test_search_and_work_and_unit(safahat: Any) -> None:
    t0 = time.perf_counter()
    res = safahat.search("تاريخ", 1, languages=["ar"])
    _record("safahat.search", {"items": len(res.items), "ms": round((time.perf_counter() - t0) * 1000)})
    assert res.items and res.items[0].title
    key = res.items[0].source_key
    work = safahat.get_work(key)
    _record(
        "safahat.work", {"key": key, "title": work.title, "creator": work.creator, "cover": work.cover_url}
    )
    assert work.title
    (unit,) = safahat.list_units(key, "ar").units
    _record("safahat.unit", {"availability": unit.availability})


@pytest.mark.skipif(
    os.environ.get("ONESHELF_SAFAHAT_EPUB") != "1", reason="set ONESHELF_SAFAHAT_EPUB=1 (O-13)"
)
def test_cookieless_epub_download(safahat: Any, tmp_path: Path) -> None:
    key = safahat.search("تاريخ", 1, languages=["ar"]).items[0].source_key
    try:
        ref = safahat.book_file(key)
        t0 = time.perf_counter()
        size = safahat.fetch_book(
            ref, tmp_path / "b.epub", max_bytes=200 * 1024 * 1024, ticket=Ticket(Priority.VIEW)
        )
        _record(
            "safahat.epub", {"bytes": size, "ms": round((time.perf_counter() - t0) * 1000), "magic": "PK"}
        )
    except SourceError as e:
        _record("safahat.epub", {"refused": f"{e.code}: {e.detail}"})  # O-13 answers itself: open on Safahat
        raise
