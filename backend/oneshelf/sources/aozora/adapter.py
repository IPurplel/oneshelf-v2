"""青空文庫 (Aozora Bunko) adapter: copyright-expired works only.

Search, work and unit are answered from the local index of the catalogue CSV (``catalog_index``); a book is one
request for the work's XHTML, which is read as data and rewritten into an EPUB (``text``, ``epub``). See
``docs/source-ledger/aozora.md``.
"""

from __future__ import annotations

import re
import threading
import time
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any, Literal
from urllib.parse import urlsplit

from oneshelf.settings import defaults
from oneshelf.sources import html as h
from oneshelf.sources.aozora.catalog_index import TEXT_URL, CatalogIndex, WorkRow
from oneshelf.sources.aozora.epub import write_epub
from oneshelf.sources.aozora.text import decode, parse_work
from oneshelf.sources.base import (
    CatalogResult,
    FetchedImage,
    FileRef,
    HostClass,
    HttpClientLike,
    Listing,
    PageDescriptor,
    SearchResult,
    SourceError,
    SourceInfo,
    Ticket,
    UnitMeta,
    WorkMeta,
)
from oneshelf.sources.http import HttpStack

ORIGIN = "https://www.aozora.gr.jp"
_HOST = "www.aozora.gr.jp"
_RECHECK_S = 600.0
_KEY = re.compile(r"^[0-9]{6}\Z")
_WORK_PATH = re.compile(r"^/cards/[0-9]{6}/(?:card([0-9]{1,6})|files/([0-9]{1,6})(?:_[0-9]{1,6})?)\.html\Z")


def _listing(r: WorkRow) -> Listing:
    return Listing(
        source_key=r.id,
        title=r.title,
        creator=r.authors or None,
        content_type="book",
        original_language=None if r.translators else "ja",
        languages=("ja",),
        source_url=r.card_url,
    )


class AozoraAdapter:
    def __init__(
        self,
        *,
        data_dir: Path | None = None,
        work_dir: Path | None = None,
        http: HttpClientLike | None = None,
        clock: Callable[[], float] = time.time,
        monotonic: Callable[[], float] = time.monotonic,
    ) -> None:
        self.host_classes: tuple[HostClass, ...] = h.build_host_classes(
            defaults.AOZORA_HOSTS, defaults.AOZORA_CLASSES
        )
        self.info = SourceInfo(
            id="aozora",
            name="青空文庫 · Aozora Bunko",
            kinds=("book",),
            languages=("ja",),
            capabilities=frozenset({"search", "work", "catalog", "book_file", "latest"}),
            homepage_url=f"{ORIGIN}/",
            attribution="青空文庫 — public-domain works; catalogue data CC BY 4.0",
            default_settings=defaults.SOURCE_DEFAULT_SETTINGS["aozora"],
            rating_scheme=None,
            book_format="epub",
        )
        self.page_size = defaults.AOZORA_SEARCH_PAGE_SIZE
        self._data_dir = data_dir
        self._work_dir = work_dir
        self._http = http
        self._stack: HttpStack | None = None
        self._clock = clock
        self._mono = monotonic
        self._down: tuple[str, float] | None = None
        self._index: CatalogIndex | None = None
        self._index_lock = threading.Lock()
        self.book_progress: Callable[[int, int | None], None] | None = None
        if http is not None:
            self.bind_http(http)

    # ---- plumbing --------------------------------------------------------------------------
    def bind_http(self, http: HttpClientLike) -> None:
        self._http = http
        with self._index_lock:
            if self._index is not None:
                self._index.close()
                self._index = None  # made on first use: without a data_dir it takes a temporary directory

    def bind_stack(self, stack: HttpStack) -> None:
        self._stack = stack
        self.bind_http(stack.http)

    def configure(self, settings: Mapping[str, Any]) -> None:
        if settings:
            raise ValueError("Aozora Bunko has no settings")

    def close(self) -> None:
        if self._stack is not None:
            self._stack.close()  # first: it unblocks a catalogue request in flight
            self._stack = None
        if self._index is not None:
            self._index.close()

    def status(self) -> tuple[Literal["ok", "unavailable"], str | None]:
        if self._http is None:
            return ("unavailable", "no HTTP client bound")
        if self._down is not None:
            return ("unavailable", self._down[0])
        return ("ok", None)

    def _idx(self) -> CatalogIndex:
        with self._index_lock:  # two first requests must not make two builders
            if self._index is None:
                if self._http is None:
                    raise SourceError("unavailable", "Aozora Bunko has no HTTP client bound")
                path = None if self._data_dir is None else self._data_dir / "aozora_catalog.sqlite"
                self._index = CatalogIndex(path, self._http, clock=self._clock, work_dir=self._work_dir)
            return self._index

    def _call(self, fn: Callable[[HttpClientLike], Any]) -> Any:
        """Transport failures mark the source down; while down nothing is sent until ``_RECHECK_S`` passed."""
        http = self._http
        if http is None:
            raise SourceError("unavailable", "Aozora Bunko has no HTTP client bound")
        if self._down is not None and self._mono() - self._down[1] < _RECHECK_S:
            raise SourceError("unavailable", f"Aozora Bunko unreachable ({self._down[0]})")
        try:
            result = fn(http)
        except SourceError:
            err = http.last_transport_error()
            if err in ("tls", "connect"):
                self._down = (err, self._mono())
            raise
        self._down = None
        return result

    # ---- index lifecycle -------------------------------------------------------------------
    @property
    def catalog_building(self) -> bool:
        return self._index is not None and self._index.building

    def start_build(self) -> bool:
        return self._idx().start()

    def wait_built(self, timeout: float) -> bool:
        return self._idx().wait(timeout)

    def index_count(self) -> int:
        return self._idx().count()

    # ---- search / work ---------------------------------------------------------------------
    def search(
        self, query: str, page: int, *, languages: Sequence[str], content_ratings: Sequence[str] | None = None
    ) -> SearchResult:
        if languages and "ja" not in {x.lower().split("-")[0] for x in languages}:
            return SearchResult((), None)
        q = query.strip()
        if not q:
            return SearchResult((), None)
        key = self.resolve_url(q)
        if key is not None:
            row = self._row(key)
            return SearchResult((_listing(row),) if page <= 1 else (), None)
        idx = self._idx()
        idx.ensure()
        page = max(1, page)
        rows, more = idx.search(q, page, self.page_size)
        return SearchResult(tuple(_listing(r) for r in rows), page + 1 if more else None)

    def latest(self, page: int, *, ticket: Ticket | None = None) -> SearchResult:
        """The index's works, latest release (公開日) first; no request. Like search, it raises
        ``catalog_building`` until the index exists (or holds release dates)."""
        if not 1 <= page <= defaults.LATEST_MAX_PAGE:
            return SearchResult((), None)
        idx = self._idx()
        idx.ensure()
        rows, more = idx.latest(page, defaults.LATEST_ROW_LIMIT)
        more = more and page < defaults.LATEST_MAX_PAGE
        return SearchResult(tuple(_listing(r) for r in rows), page + 1 if more else None)

    def resolve_url(self, url: str) -> str | None:
        try:
            parts = urlsplit(url.strip())
            port = parts.port
        except ValueError:
            return None
        if parts.scheme != "https" or (parts.hostname or "").lower() != _HOST or port is not None:
            return None
        found = _WORK_PATH.match(parts.path)
        return None if found is None else (found[1] or found[2]).zfill(6)

    def _row(self, source_key: str) -> WorkRow:
        if not isinstance(source_key, str) or not _KEY.match(source_key):
            raise SourceError("not_found", "not an Aozora work id")
        idx = self._idx()
        idx.ensure()
        row = idx.work(source_key)
        if row is None:
            raise SourceError("not_found", "no such public-domain work at Aozora Bunko")
        return row

    def get_work(self, source_key: str) -> WorkMeta:
        r = self._row(source_key)
        lines = [r.subtitle, f"翻訳: {r.translators}" if r.translators else "", r.spelling]
        return WorkMeta(
            source_key=r.id,
            title=r.title,
            creator=r.authors or None,
            description="\n".join(x for x in lines if x) or None,
            content_type="book",
            original_language=None if r.translators else "ja",
            languages=("ja",),
            source_url=r.card_url,
        )

    def list_units(
        self,
        source_key: str,
        language: str,
        *,
        ticket: Ticket | None = None,
        progress: Callable[[Sequence[UnitMeta]], bool] | None = None,
    ) -> CatalogResult:
        r = self._row(source_key)
        unit = UnitMeta(source_key=r.id, title=r.title, unit_type="one_shot", availability="available")
        if progress is not None:
            progress((unit,))
        return CatalogResult((unit,), complete=True)

    # ---- book file -------------------------------------------------------------------------
    def book_file(self, unit_key: str, *, ticket: Ticket | None = None) -> FileRef:
        return FileRef(url=self._row(unit_key).text_url, format="epub")

    def fetch_book(self, ref: FileRef, dest: Path, *, max_bytes: int, ticket: Ticket) -> int:
        if ref.format != "epub":
            raise SourceError("capability", "Aozora Bunko texts are read as EPUB")
        if not TEXT_URL.match(ref.url):
            raise SourceError("forbidden_host", "not an Aozora Bunko text page")
        idx = self._idx()
        idx.ensure()
        work = idx.work_by_text(ref.url)  # only a work the index holds as copyright-free is ever fetched
        if work is None:
            raise SourceError("not_found", "no such public-domain work at Aozora Bunko")
        data = self._call(
            lambda c: c.get_bytes(ref.url, priority=ticket, max_bytes=defaults.AOZORA_TEXT_MAX_BYTES)
        ).data
        blocks = parse_work(decode(data))
        try:
            size = write_epub(
                dest,
                blocks,
                title=work.title,
                author=work.authors,
                identifier=work.id,
                source_url=ref.url,
            )
            if size > min(max_bytes, defaults.BOOK_MAX_BYTES):
                raise SourceError("too_large", "the book exceeds the size cap")
        except BaseException:
            dest.unlink(missing_ok=True)
            raise
        if self.book_progress is not None:
            self.book_progress(size, size)
        return size

    # ---- not supported ---------------------------------------------------------------------
    def fetch_cover(self, url: str, *, ticket: Ticket) -> FetchedImage:
        raise SourceError("capability", "Aozora Bunko has no covers")

    def page_descriptor(self, unit_key: str, *, ticket: Ticket) -> PageDescriptor:
        raise SourceError("capability", "Aozora Bunko is read as an EPUB, not as page images")

    def fetch_page(self, unit_key: str, desc: PageDescriptor, index: int, *, ticket: Ticket) -> FetchedImage:
        raise SourceError("capability", "Aozora Bunko is read as an EPUB, not as page images")
