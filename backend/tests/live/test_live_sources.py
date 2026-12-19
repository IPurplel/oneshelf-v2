"""Live checks for the P2a sources. Home server only: ``ONESHELF_LIVE=1 uv run pytest -m live tests/live``.

Skipped by default (``-m 'not live'`` in addopts) and again here without the env var, so a stray
``-m live`` on a laptop or CI box never reaches the network. Each test prints the numbers P6 copies
into the source ledgers (section 7); none of them asserts a latency.
"""

from __future__ import annotations

import io
import os
import time
import zipfile
from collections.abc import Iterator
from pathlib import Path

import httpx
import pytest
from PIL import Image

from oneshelf.config import Config
from oneshelf.sources.base import Priority, SourceError, Ticket
from oneshelf.sources.gutenberg import GutenbergAdapter
from oneshelf.sources.mangadex import MangaDexAdapter

pytestmark = [
    pytest.mark.live,
    pytest.mark.skipif(
        os.environ.get("ONESHELF_LIVE") != "1", reason="set ONESHELF_LIVE=1 on the home server"
    ),
]

TICKET = Ticket(Priority.INTERACTIVE)

ROBOTS_URLS = (
    "https://api.mangadex.org/manga",
    "https://api.mangadex.org/at-home/server/x",
    "https://uploads.mangadex.org/covers/x/y.jpg",
    "https://api.mangadex.network/report",
    "https://www.gutenberg.org/cache/epub/feeds/pg_catalog.csv.gz",
    "https://www.gutenberg.org/ebooks/84.opds",
    "https://www.gutenberg.org/ebooks/search/?query=x",  # documented Disallow: expect refusal
)


@pytest.fixture
def config(tmp_path: Path) -> Config:
    return Config(data_dir=tmp_path / "data")


@pytest.fixture
def mangadex(config: Config) -> Iterator[MangaDexAdapter]:
    adapter = MangaDexAdapter(config)
    yield adapter
    adapter.close()


def test_robots_verdicts(mangadex: MangaDexAdapter) -> None:
    """Prints one verdict per URL. The gutenberg search path must be refused, everything we use allowed."""
    stack = mangadex._stack
    assert stack is not None
    verdicts: dict[str, str] = {}
    for url in ROBOTS_URLS:
        try:
            stack.robots.check(httpx.URL(url), TICKET)
            verdicts[url] = "allowed"
        except SourceError as e:
            verdicts[url] = f"refused ({e.code})"
    print("\nROBOTS", *(f"{v:<22} {u}" for u, v in verdicts.items()), sep="\n  ")
    # MangaDex verdicts are open items (O-5): printed, not asserted. Gutenberg's are known.
    assert verdicts["https://www.gutenberg.org/ebooks/search/?query=x"].startswith("refused")
    assert verdicts["https://www.gutenberg.org/cache/epub/feeds/pg_catalog.csv.gz"] == "allowed"


def test_mangadex_search_work_feed_page(mangadex: MangaDexAdapter) -> None:
    found = mangadex.search("one piece", 1, languages=["en"], content_ratings=["safe", "suggestive"])
    assert found.items
    key = found.items[0].source_key
    work = mangadex.get_work(key)
    assert work.title
    units = mangadex.list_units(key, "en", ticket=TICKET)
    assert units.units
    unit = next(u for u in units.units if u.availability == "available")
    desc = mangadex.page_descriptor(unit.source_key, ticket=TICKET)
    assert desc.items
    started = time.monotonic()
    img = mangadex.fetch_page(unit.source_key, desc, 0, ticket=TICKET)
    elapsed = (time.monotonic() - started) * 1000
    with Image.open(io.BytesIO(img.data)) as im:
        im.load()
        size = im.size
    print(f"\nMANGADEX page 0: {len(img.data)} bytes {size} in {elapsed:.0f} ms ({img.media_type})")
    stack = mangadex._stack
    assert stack is not None
    cover = work.cover_url
    if cover:
        res = stack.http.get_bytes(cover, priority=TICKET, max_bytes=10 * 2**20)
        print(f"MANGADEX cover: {len(res.data)} bytes http={res.http_version} {res.elapsed_ms:.0f} ms")


def test_gutenberg_index_and_epub(config: Config, tmp_path: Path) -> None:
    adapter = GutenbergAdapter(config, index_dir=tmp_path / "idx")
    try:
        started = time.monotonic()
        assert adapter.start_build() or adapter.index_count() > 0
        assert adapter.wait_built(900)
        print(f"\nGUTENBERG index: {adapter.index_count()} rows in {time.monotonic() - started:.0f} s")
        found = adapter.search("frankenstein", 1, languages=["en"])
        assert found.items
        ref = adapter.book_file(found.items[0].source_key)
        dest = tmp_path / "book.epub"
        size = adapter.fetch_book(ref, dest, max_bytes=200 * 2**20, ticket=TICKET)
        with zipfile.ZipFile(dest) as z:
            assert "META-INF/container.xml" in z.namelist()
        print(f"GUTENBERG epub: {size} bytes from {ref.url}")
    finally:
        adapter.close()
