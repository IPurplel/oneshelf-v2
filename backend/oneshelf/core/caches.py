"""The cache namespaces (ARCHITECTURE 8.4): one shared RAM tier, one DiskCache per namespace."""

from __future__ import annotations

from dataclasses import dataclass

from oneshelf.config import Config
from oneshelf.core.diskcache import DiskCache
from oneshelf.core.memcache import MemCache
from oneshelf.settings import defaults


@dataclass
class Caches:
    mem: MemCache  # the RAM tier (shared; written only through the DiskCaches below + book_res)
    pages: DiskCache
    descriptors: DiskCache
    books: DiskCache  # disk only
    book_html: DiskCache
    covers: DiskCache
    # E34 book images use `mem` directly with ns='book_res' (RAM only; P3 is its only writer)

    def disk_caches(self) -> list[DiskCache]:
        return [self.pages, self.descriptors, self.books, self.book_html, self.covers]


def build_caches(config: Config) -> Caches:
    mem = MemCache(config.ram_cache_bytes)
    root = config.cache_dir
    return Caches(
        mem=mem,
        pages=DiskCache(root / "pages", defaults.CACHE_PAGES_MAX_BYTES, mem=mem, ns="pages"),
        descriptors=DiskCache(
            root / "descriptors", defaults.CACHE_DESCRIPTORS_MAX_BYTES, mem=mem, ns="descriptors"
        ),
        books=DiskCache(root / "books", defaults.CACHE_BOOKS_MAX_BYTES, mem=None, ns="books"),
        book_html=DiskCache(root / "book_html", defaults.CACHE_BOOK_HTML_MAX_BYTES, mem=mem, ns="book_html"),
        covers=DiskCache(root / "covers", defaults.CACHE_COVERS_MAX_BYTES, mem=mem, ns="covers"),
    )
