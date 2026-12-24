"""Gutenberg adapter. Never Gutendex (its robots.txt disallows /books/). ARCHITECTURE 7.3.

search/work/catalog/latest are answered from the local FTS5 index (no request); only ``book_file`` (the book's OPDS
entry), ``fetch_book`` and ``fetch_cover`` touch the network, all on the one ``gutenberg`` host class.
"""

from __future__ import annotations

import re
import time
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any, Literal
from urllib.parse import urljoin

from defusedxml import ElementTree  # type: ignore[import-untyped]  # no stubs; pyproject override is P0-owned

from oneshelf.config import Config
from oneshelf.core.text import normalize_key
from oneshelf.settings import defaults
from oneshelf.sources.base import (
    CatalogResult,
    FetchedImage,
    FileRef,
    HostClass,
    HttpClientLike,
    Listing,
    PageDescriptor,
    Priority,
    SearchResult,
    SourceError,
    SourceInfo,
    Ticket,
    UnitMeta,
    WorkMeta,
)
from oneshelf.sources.gutenberg.catalog_index import BookRow, CatalogIndex
from oneshelf.sources.http import HttpStack, build_http

ALLOWED_HOSTS = ("www.gutenberg.org",)
BASE = "https://www.gutenberg.org"
_URL = re.compile(
    r"^https://(?:www\.)?gutenberg\.org/(?:ebooks/(\d+)(?:\.[a-z0-9.]+)?|cache/epub/(\d+)(?:/.*)?)/?$"
)
_ATOM = "{http://www.w3.org/2005/Atom}"
_RTL = frozenset({"ar", "he", "fa", "ur"})
_MAX_DIGITS = 9  # book numbers have five or six; a longer one would not fit an SQLite integer


def _book_number(text: str) -> int | None:
    return int(text) if text.isascii() and text.isdigit() and len(text) <= _MAX_DIGITS else None


def _authors(raw: str) -> str | None:
    out: list[str] = []
    for a in raw.split(";"):
        parts = [p.strip() for p in a.split(",") if p.strip()]
        while parts and any(ch.isdigit() for ch in parts[-1]):
            parts.pop()
        if len(parts) == 2:
            out.append(f"{parts[1]} {parts[0]}")
        elif parts:
            out.append(", ".join(parts))
    return "; ".join(out) or None


def _listing(b: BookRow) -> Listing:
    n = b.num
    return Listing(
        source_key=str(n),
        title=b.title,
        description=b.subjects or None,
        creator=_authors(b.authors),
        content_type="book",
        original_language=b.languages[0] if b.languages else None,
        languages=b.languages,
        cover_url=f"{BASE}/cache/epub/{n}/pg{n}.cover.medium.jpg",
        source_url=f"{BASE}/ebooks/{n}",
        content_rating=None,
    )


class GutenbergAdapter:
    info = SourceInfo(
        id="gutenberg",
        name="Project Gutenberg",
        kinds=("book",),
        languages=None,
        capabilities=frozenset({"search", "work", "catalog", "book_file", "latest"}),
        homepage_url="https://www.gutenberg.org/",
        attribution="Project Gutenberg",
        default_settings=defaults.SOURCE_DEFAULT_SETTINGS["gutenberg"],
        rating_scheme=None,
        book_format="epub",
    )
    host_classes: tuple[HostClass, ...] = (
        HostClass("gutenberg", ALLOWED_HOSTS, **defaults.GUTENBERG_CLASSES["gutenberg"]),  # type: ignore[arg-type]
    )

    def __init__(
        self,
        config: Config | None = None,
        *,
        http: HttpClientLike | None = None,
        index_dir: Path | None = None,
        work_dir: Path | None = None,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self._stack: HttpStack | None = None
        if http is None:
            if config is None:
                raise ValueError("GutenbergAdapter needs a Config or an injected http client")
            self._stack = build_http("gutenberg", config, ALLOWED_HOSTS, self.host_classes)
            http = self._stack.http
        if index_dir is None:
            if config is None:
                raise ValueError("an index_dir is required without a Config")
            index_dir = config.sources_dir
        if work_dir is None and config is not None:
            work_dir = config.cache_dir / "build" / "gutenberg"
        self._work_dir = work_dir
        self._http: HttpClientLike = http
        self._index = CatalogIndex(
            index_dir / "gutenberg_catalog.sqlite", http, clock=clock, work_dir=work_dir
        )

    # ---- index lifecycle -------------------------------------------------------------------
    @property
    def catalog_building(self) -> bool:
        return self._index.building

    def start_build(self) -> bool:
        return self._index.start()

    def rebuild(self) -> bool:
        """Owner action (E21): a new download even when the index is fresh."""
        return self._index.start(force=True)

    def wait_built(self, timeout: float) -> bool:
        return self._index.wait(timeout)

    def index_count(self) -> int:
        return self._index.count()

    def configure(self, settings: Mapping[str, Any]) -> None:
        if settings:
            raise ValueError("Project Gutenberg has no settings")

    # ---- search / work / catalogue ---------------------------------------------------------
    def search(
        self,
        query: str,
        page: int,
        *,
        languages: Sequence[str],
        content_ratings: Sequence[str] | None = None,
    ) -> SearchResult:
        self._index.ensure()
        q = query.strip()
        key = self.resolve_url(q)
        num = _book_number(key if key is not None else normalize_key(q))
        named = None if num is None else self._index.get(num)
        if key is not None:
            return SearchResult((_listing(named),) if named and page <= 1 else (), None)
        rows, more = self._index.search(q, list(languages), page)
        if named is not None:  # a number may also be a title ("1984"): that book first, then the titles
            rows = [r for r in rows if r.num != named.num]
            if page <= 1:
                rows.insert(0, named)
        return SearchResult(tuple(_listing(r) for r in rows), page + 1 if more else None)

    def resolve_url(self, url: str) -> str | None:
        m = _URL.match(url.strip())
        return (m.group(1) or m.group(2)) if m else None

    def _row(self, source_key: str) -> BookRow:
        self._index.ensure()
        num = _book_number(source_key)
        row = None if num is None else self._index.get(num)
        if row is None:
            raise SourceError("not_found", "no such book")
        return row

    def latest(self, page: int, *, ticket: Ticket | None = None) -> SearchResult:
        self._index.ensure()
        rows, more = self._index.latest(page)
        more = more and page < defaults.LATEST_MAX_PAGE
        return SearchResult(tuple(_listing(r) for r in rows), page + 1 if more else None)

    def get_work(self, source_key: str) -> WorkMeta:
        lst = _listing(self._row(source_key))
        rtl = (lst.original_language or "") in _RTL
        return WorkMeta(
            **{f: getattr(lst, f) for f in lst.__dataclass_fields__},
            reading_direction="rtl" if rtl else "auto",
        )

    def list_units(
        self,
        source_key: str,
        language: str,
        *,
        ticket: Ticket | None = None,
        progress: Callable[[Sequence[UnitMeta]], bool] | None = None,
    ) -> CatalogResult:
        row = self._row(source_key)
        unit = UnitMeta(
            source_key=str(row.num), title=row.title, unit_type="one_shot", availability="available"
        )
        return CatalogResult((unit,), True)

    # ---- book file -------------------------------------------------------------------------
    def book_file(self, unit_key: str, *, ticket: Ticket | None = None) -> FileRef:
        if _book_number(unit_key) is None:
            raise SourceError("not_found", "invalid book number")
        base = f"{BASE}/ebooks/{unit_key}.opds"
        text = self._http.get_text(
            base, priority=ticket or Priority.INTERACTIVE, accept="application/atom+xml"
        )
        try:
            root = ElementTree.fromstring(text)
        except (ElementTree.ParseError, ValueError) as e:  # defusedxml errors subclass ValueError
            raise SourceError("parse_error", "unreadable OPDS entry") from e
        epubs = [
            (link.get("href", ""), link.get("length"))
            for link in root.iter(f"{_ATOM}link")
            if link.get("type") == "application/epub+zip" and link.get("href")
        ]
        if not epubs:
            raise SourceError("not_found", "no EPUB for this book")
        pick = next((e for e in epubs if ".epub3.images" in e[0]), None) or next(
            (e for e in epubs if ".images" in e[0]), epubs[0]
        )
        size = int(pick[1]) if pick[1] and pick[1].isdigit() else None
        return FileRef(urljoin(base, pick[0]), "epub", size)

    def fetch_book(
        self,
        ref: FileRef,
        dest: Path,
        *,
        max_bytes: int,
        ticket: Ticket,
        on_progress: Callable[[int, int | None], None] | None = None,
    ) -> int:
        return self._http.download(
            ref.url, dest, priority=ticket, max_bytes=max_bytes, on_progress=on_progress
        )

    def fetch_cover(self, url: str, *, ticket: Ticket) -> FetchedImage:
        res = self._http.get_bytes(url, priority=ticket, max_bytes=defaults.COVER_MAX_BYTES)
        return FetchedImage(res.data, res.media_type)

    # ---- pages: not a capability -----------------------------------------------------------
    def page_descriptor(self, unit_key: str, *, ticket: Ticket) -> PageDescriptor:
        raise SourceError("capability", "Gutenberg has no page images")

    def fetch_page(self, unit_key: str, desc: PageDescriptor, index: int, *, ticket: Ticket) -> FetchedImage:
        raise SourceError("capability", "Gutenberg has no page images")

    def close(self) -> None:
        if self._stack is not None:
            self._stack.close()

    def status(self) -> tuple[Literal["ok", "unavailable"], str | None]:
        err = self._http.last_transport_error()
        return ("unavailable", err) if err in ("tls", "connect", "refused") else ("ok", None)
