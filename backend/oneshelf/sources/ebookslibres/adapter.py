"""Ebooks libres et gratuits adapter.

Plain HTTP through the injected ``HttpClientLike``. Search and work details are answered from the local index of
the OPDS catalogue (``catalog_index``); the other requests are the latest releases feed and the EPUB, the feed's own
acquisition link ``newsendbook.php?id=<n>&format=epub``, asked for only when a person opens or downloads a book.
Books marked "auteur contemporain" (private use only) are never offered. See
``docs/source-ledger/ebookslibres.md``.
"""

from __future__ import annotations

import time
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any, Literal
from urllib.parse import parse_qs, urlsplit

from oneshelf.settings import defaults
from oneshelf.sources import html as h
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
from oneshelf.sources.ebookslibres import opds
from oneshelf.sources.ebookslibres.catalog_index import ACCEPT, BookRow, CatalogIndex
from oneshelf.sources.ebookslibres.opds import BOOK_ID, HOST, ORIGIN
from oneshelf.sources.http import HttpStack

_RECHECK_S = 600.0
_EPUB_MAGIC = b"PK\x03\x04"
RECENT_URL = f"{ORIGIN}/opds/feed.php"


def _check_key(key: str) -> str:
    if not isinstance(key, str) or not BOOK_ID.match(key):
        raise SourceError("not_found", "not an Ebooks libres et gratuits book id")
    return key


def _page_url(book_id: str) -> str:
    return f"{ORIGIN}/details.php?book={book_id}"


def _epub_url(book_id: str) -> str:
    return f"{ORIGIN}/newsendbook.php?id={book_id}&format=epub"


def _author(listed: str) -> str | None:
    """ "Last, First" -> "First Last"; anything else is kept as listed."""
    parts = [p.strip() for p in listed.split(",")]
    if len(parts) == 2 and all(parts) and ";" not in listed:
        return f"{parts[1]} {parts[0]}"
    return listed.strip() or None


def _work(r: BookRow) -> WorkMeta:
    return WorkMeta(
        source_key=r.id,
        title=r.title,
        creator=_author(r.author),
        description=r.description or None,
        content_type="book",
        original_language=r.language,
        languages=(r.language,),
        source_url=_page_url(r.id),
    )


class EbooksLibresAdapter:
    def __init__(
        self,
        *,
        data_dir: Path | None = None,
        http: HttpClientLike | None = None,
        clock: Callable[[], float] = time.time,
        monotonic: Callable[[], float] = time.monotonic,
    ) -> None:
        self.host_classes: tuple[HostClass, ...] = h.build_host_classes(
            defaults.EBOOKSLIBRES_HOSTS, defaults.EBOOKSLIBRES_CLASSES
        )
        self.info = SourceInfo(
            id="ebookslibres",
            name="Ebooks libres et gratuits",
            kinds=("book",),
            languages=("fr",),
            capabilities=frozenset({"search", "work", "catalog", "book_file", "latest"}),
            homepage_url=f"{ORIGIN}/",
            attribution="Ebooks libres et gratuits — free non-commercial use",
            default_settings=defaults.SOURCE_DEFAULT_SETTINGS["ebookslibres"],
            rating_scheme=None,
            book_format="epub",
        )
        self.page_size = defaults.EBOOKSLIBRES_SEARCH_PAGE_SIZE
        self._data_dir = data_dir
        self._http = http
        self._stack: HttpStack | None = None
        self._clock = clock
        self._mono = monotonic
        self._down: tuple[str, float] | None = None
        self._index: CatalogIndex | None = None
        self.book_progress: Callable[[int, int | None], None] | None = None
        if http is not None:
            self.bind_http(http)

    # ---- plumbing --------------------------------------------------------------------------
    def bind_http(self, http: HttpClientLike) -> None:
        self._http = http
        path = None if self._data_dir is None else self._data_dir / "ebookslibres_catalog.sqlite"
        if self._index is not None:
            self._index.close()
        self._index = CatalogIndex(path, http, clock=self._clock)

    def bind_stack(self, stack: HttpStack) -> None:
        self._stack = stack
        self.bind_http(stack.http)

    def configure(self, settings: Mapping[str, Any]) -> None:
        if settings:
            raise ValueError("Ebooks libres et gratuits has no settings")

    def close(self) -> None:
        if self._index is not None:
            self._index.request_stop()  # before the client closes, so the walk knows why its request failed
        if self._stack is not None:
            self._stack.close()  # first: it unblocks a walk request in flight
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
        if self._index is None:
            raise SourceError("unavailable", "Ebooks libres et gratuits has no HTTP client bound")
        return self._index

    def _call(self, fn: Callable[[HttpClientLike], Any]) -> Any:
        """Transport failures mark the source down; while down nothing is sent until ``_RECHECK_S`` passed."""
        http = self._http
        if http is None:
            raise SourceError("unavailable", "Ebooks libres et gratuits has no HTTP client bound")
        if self._down is not None and self._mono() - self._down[1] < _RECHECK_S:
            raise SourceError("unavailable", f"Ebooks libres et gratuits unreachable ({self._down[0]})")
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
        return self._index is not None and self._index.empty_and_building

    def resume_interrupted_build(self) -> bool:
        """Called once at startup: continue a walk a restart interrupted, without waiting for a search."""
        return self._index is not None and self._index.resume_interrupted()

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
        if languages and "fr" not in {x.lower().split("-")[0] for x in languages}:
            return SearchResult((), None)
        q = query.strip()
        if not q:
            return SearchResult((), None)
        book_id = self.resolve_url(q)
        if book_id is not None:
            w = self.get_work(book_id)
            return SearchResult((w,) if page <= 1 else (), None)
        idx = self._idx()
        idx.ensure()
        page = max(1, page)
        rows, more = idx.search(q, page, self.page_size)
        if not rows and page == 1:
            idx.require_complete()
        items: tuple[Listing, ...] = tuple(_work(r) for r in rows)
        return SearchResult(items, page + 1 if more else None)

    def resolve_url(self, url: str) -> str | None:
        try:
            parts = urlsplit(url.strip())
            port = parts.port
        except ValueError:
            return None
        if parts.scheme != "https" or (parts.hostname or "").lower() != HOST or port is not None:
            return None
        if parts.path != "/details.php":
            return None
        book_id = parse_qs(parts.query).get("book", [""])[0]
        return book_id if BOOK_ID.match(book_id) else None

    def latest(self, page: int, *, ticket: Ticket | None = None) -> SearchResult:
        """The "Dernières parutions" feed, one request. Only books the index lists as free are shown (a new one
        appears after the next walk): the feed alone does not say which authors are contemporary."""
        if not 1 <= page <= defaults.LATEST_MAX_PAGE:
            return SearchResult((), None)
        idx = self._idx()
        idx.ensure()
        priority = ticket or Priority.INTERACTIVE
        feed = opds.parse(
            self._call(lambda c: c.get_text(RECENT_URL, priority=priority, accept=ACCEPT)), RECENT_URL
        )
        if not feed.books:
            raise SourceError("parse_error", "no books in the latest releases feed")
        rows = [row for b in feed.books if not b.hidden and (row := idx.get(b.id)) is not None]
        if not rows:
            idx.require_complete()
        size = defaults.LATEST_ROW_LIMIT
        items: tuple[Listing, ...] = tuple(_work(r) for r in rows[(page - 1) * size : page * size])
        more = page < defaults.LATEST_MAX_PAGE and len(rows) > page * size
        return SearchResult(items, page + 1 if more else None)

    def _book(self, key: str) -> BookRow:
        """A book of the index. One the index does not list as free is not offered at all."""
        book_id = _check_key(key)
        idx = self._idx()
        row = idx.get(book_id)
        if row is None:
            idx.ensure()  # raises while there is no catalogue to say anything from
            idx.require_complete()
            raise SourceError("not_found", "not a free book of this catalogue")
        return row

    def _warm_download(self) -> None:
        """A person is looking at a book: read robots.txt now, so that opening it does not first wait one
        Crawl-delay for it. Cached for a day; no other request."""
        if self._http is not None:
            self._http.warm_robots(f"{ORIGIN}/newsendbook.php")

    def get_work(self, source_key: str) -> WorkMeta:
        work = _work(self._book(source_key))
        self._warm_download()
        return work

    def list_units(
        self,
        source_key: str,
        language: str,
        *,
        ticket: Ticket | None = None,
        progress: Callable[[Sequence[UnitMeta]], bool] | None = None,
    ) -> CatalogResult:
        row = self._book(source_key)
        self._warm_download()
        unit = UnitMeta(source_key=row.id, title=row.title, unit_type="one_shot", availability="available")
        if progress is not None:
            progress((unit,))
        return CatalogResult((unit,), complete=True)

    # ---- book file -------------------------------------------------------------------------
    def book_file(self, unit_key: str, *, ticket: Ticket | None = None) -> FileRef:
        return FileRef(url=_epub_url(self._book(unit_key).id), format="epub")

    def fetch_book(self, ref: FileRef, dest: Path, *, max_bytes: int, ticket: Ticket) -> int:
        if ref.format != "epub":
            raise SourceError("capability", "Ebooks libres et gratuits books are read as EPUB")
        book_id = ref.url.removeprefix(f"{ORIGIN}/newsendbook.php?id=").removesuffix("&format=epub")
        if not BOOK_ID.match(book_id) or ref.url != _epub_url(book_id) or self._idx().get(book_id) is None:
            raise SourceError("forbidden_host", "file is not a free Ebooks libres et gratuits EPUB")
        idx = self._idx()
        idx.claim_download(book_id)
        ok = False
        try:
            size = self._download(ref.url, dest, min(max_bytes, defaults.BOOK_MAX_BYTES), ticket)
            ok = True
        finally:
            idx.finish_download(book_id, ok=ok)
        return size

    def _download(self, url: str, dest: Path, cap: int, ticket: Ticket) -> int:
        # http.download keeps a partial file only when a later try can resume it (Range), and removes it otherwise
        size = int(
            self._call(
                lambda c: c.download(
                    url, dest, priority=ticket, max_bytes=cap, on_progress=self.book_progress
                )
            )
        )
        with dest.open("rb") as f:
            head = f.read(4)
        if head != _EPUB_MAGIC:  # the site answers a page, for example when its limit is reached
            dest.unlink(missing_ok=True)
            raise SourceError("unavailable", "the download was not an EPUB")
        return size

    # ---- not supported ---------------------------------------------------------------------
    def fetch_cover(self, url: str, *, ticket: Ticket) -> FetchedImage:
        raise SourceError("capability", "the Ebooks libres et gratuits catalogue has no covers")

    def page_descriptor(self, unit_key: str, *, ticket: Ticket) -> PageDescriptor:
        raise SourceError("capability", "Ebooks libres et gratuits is read as an EPUB, not as page images")

    def fetch_page(self, unit_key: str, desc: PageDescriptor, index: int, *, ticket: Ticket) -> FetchedImage:
        raise SourceError("capability", "Ebooks libres et gratuits is read as an EPUB, not as page images")
