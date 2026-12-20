"""Live check for Arabic Collections Online. Home server only:
``ONESHELF_LIVE=1 uv run pytest -m live tests/live/test_live_aco.py -s``.

Asserts shape, never a latency; prints the numbers the ledger copies.
"""

from __future__ import annotations

import os
import time
from collections.abc import Iterator
from pathlib import Path

import pytest

from oneshelf.config import Config
from oneshelf.settings import defaults
from oneshelf.sources.aco import AcoAdapter
from oneshelf.sources.base import Priority, Ticket
from oneshelf.sources.http import build_http

pytestmark = [
    pytest.mark.live,
    pytest.mark.skipif(
        os.environ.get("ONESHELF_LIVE") != "1", reason="set ONESHELF_LIVE=1 on the home server"
    ),
]


@pytest.fixture
def adapter(tmp_path: Path) -> Iterator[AcoAdapter]:
    a = AcoAdapter()
    a.bind_stack(build_http("aco", Config(data_dir=tmp_path), defaults.ACO_HOSTS, a.host_classes))
    yield a
    a.close()


def test_search_work_and_pdf(adapter: AcoAdapter, tmp_path: Path) -> None:
    t0 = time.monotonic()
    res = adapter.search("لسان", 1, languages=["ar"])
    print(f"search: {time.monotonic() - t0:.2f}s, {len(res.items)} items, next={res.next_page}")
    assert res.items and res.next_page == 2
    key = res.items[0].source_key
    work = adapter.get_work(key)
    assert work.title and work.reading_direction == "rtl"
    (unit,) = adapter.list_units(key, "ar").units
    assert unit.availability == "available"
    ref = adapter.book_file(key)
    print("pdf link:", ref.url)
    dest = tmp_path / "b.pdf"
    t0 = time.monotonic()
    size = adapter.fetch_book(
        ref, dest, max_bytes=defaults.BOOK_MAX_BYTES, ticket=Ticket(Priority.INTERACTIVE)
    )
    print(f"download: {size} bytes in {time.monotonic() - t0:.2f}s")
    assert dest.read_bytes()[:5] == b"%PDF-"
