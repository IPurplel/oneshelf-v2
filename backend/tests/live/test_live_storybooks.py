"""Live check for Global Storybooks. Home server only:
``ONESHELF_LIVE=1 uv run pytest -m live tests/live/test_live_storybooks.py -s``.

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
from oneshelf.sources.base import Priority, Ticket
from oneshelf.sources.http import build_http
from oneshelf.sources.storybooks import StorybooksAdapter

pytestmark = [
    pytest.mark.live,
    pytest.mark.skipif(
        os.environ.get("ONESHELF_LIVE") != "1", reason="set ONESHELF_LIVE=1 on the home server"
    ),
]


@pytest.fixture
def adapter(tmp_path: Path) -> Iterator[StorybooksAdapter]:
    a = StorybooksAdapter()
    config = Config(data_dir=tmp_path)
    a.bind_stack(build_http("storybooks", config, defaults.STORYBOOKS_HOSTS, a.host_classes))
    yield a
    a.close()


def test_search_and_build_one_arabic_book(adapter: StorybooksAdapter, tmp_path: Path) -> None:
    start = time.perf_counter()
    hit = adapter.search("احب ان اقرا", 1, languages=["ar"]).items[0]
    work = adapter.get_work(hit.source_key)
    (unit,) = adapter.list_units(hit.source_key, "ar").units
    size = adapter.fetch_book(
        adapter.book_file(unit.source_key),
        tmp_path / "s.epub",
        max_bytes=defaults.BOOK_MAX_BYTES,
        ticket=Ticket(Priority.INTERACTIVE),
    )
    assert work.creator and "CC BY" in (work.description or "") and size > 1000
    print(f"\n{work.title}: {size} bytes in {time.perf_counter() - start:.1f}s")
