"""Live check for OAPEN Library. Home server only:
``ONESHELF_LIVE=1 uv run pytest -m live tests/live/test_live_oapen.py -s``.

One harvest page and one small PDF (3 requests at the 10 s Crawl-delay). Asserts shape, never a latency.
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
from oneshelf.sources.oapen import OapenAdapter

pytestmark = [
    pytest.mark.live,
    pytest.mark.skipif(
        os.environ.get("ONESHELF_LIVE") != "1", reason="set ONESHELF_LIVE=1 on the home server"
    ),
]


@pytest.fixture
def adapter(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[OapenAdapter]:
    monkeypatch.setattr(defaults, "OAPEN_DAILY_HARVEST_REQUESTS", 1)  # one page only
    a = OapenAdapter(data_dir=tmp_path)
    a.bind_stack(build_http("oapen", Config(data_dir=tmp_path), defaults.OAPEN_HOSTS, a.host_classes))
    yield a
    a.close()


def test_one_harvest_page_and_one_pdf(adapter: OapenAdapter, tmp_path: Path) -> None:
    t0 = time.monotonic()
    adapter.start_build()
    assert adapter.wait_built(120)
    rows, _ = adapter._idx().search("the", ["en"], 1)
    print(f"harvest page: {time.monotonic() - t0:.1f}s, {adapter._idx().count()} books indexed")
    assert rows
    small = min(rows, key=lambda b: b.size or 0)
    ref = adapter.book_file(small.key)
    print("pdf link:", ref.url, ref.size_hint)
    dest = tmp_path / "b.pdf"
    t0 = time.monotonic()
    size = adapter.fetch_book(
        ref, dest, max_bytes=defaults.PDF_MAX_BYTES, ticket=Ticket(Priority.INTERACTIVE)
    )
    print(f"download: {size} bytes in {time.monotonic() - t0:.1f}s")
    assert dest.read_bytes()[:5] == b"%PDF-"
