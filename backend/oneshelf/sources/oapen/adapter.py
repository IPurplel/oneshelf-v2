"""OAPEN Library adapter: open-access scholarly books (licence per book) as PDF.

Search, work and catalogue are answered from a local index of the OAI-PMH metadata (see ``catalog_index``); the only
reader-time request is the PDF bitstream, which goes through the server-side PDF renderer. The site's REST API
refuses us and is never used. A cover is the record's thumbnail bitstream; each costs request slots at the 10 s
Crawl-delay and counts against the site's daily limit (``budget``), so covers are offered only on work pages and on
the first page of latest, and are fetched at BACKGROUND priority.
"""

from __future__ import annotations

import re
import tempfile
import time
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any, Literal
from urllib.parse import urlsplit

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
from oneshelf.sources.http import HttpStack
from oneshelf.sources.oapen.budget import RequestBudget
from oneshelf.sources.oapen.catalog_index import BUILDING_RETRY_AFTER_S, CatalogIndex, old_harvest_count
from oneshelf.sources.oapen.oai import HOST, KEY_PAT, PREFIX, Book, pdf_key, thumb_key

_KEY = re.compile(KEY_PAT)
_HANDLE = re.compile(rf"^/handle/{re.escape(PREFIX)}/({KEY_PAT})/?$")
_RECHECK_S = 600.0
_MAX_SEARCH_PAGE = 500
_RTL = ("ar", "fa", "he", "ur")
_PDF_MAGIC = b"%PDF-"


def _source_url(key: str) -> str:
    return f"https://{HOST}/handle/{PREFIX}/{key}"


def _listing(b: Book, *, cover: bool = False) -> Listing:
    facts = " · ".join(x for x in (b.licence, b.publisher, b.year) if x)
    return Listing(
        source_key=b.key,
        title=b.title,
        alt_titles=(b.alt_title,) if b.alt_title else (),
        description=f"{facts} — {b.description}" if b.description else facts,
        creator=b.authors,
        content_type="book",
        original_language=b.languages[0] if b.languages else None,
        languages=b.languages,
        cover_url=b.thumb_url if cover else None,
        source_url=_source_url(b.key),
    )


class OapenAdapter:
    def __init__(
        self,
        *,
        data_dir: Path | None = None,
        http: HttpClientLike | None = None,
        clock: Callable[[], float] = time.time,
        monotonic: Callable[[], float] = time.monotonic,
    ) -> None:
        self.host_classes: tuple[HostClass, ...] = h.build_host_classes(
            defaults.OAPEN_HOSTS, defaults.OAPEN_CLASSES
        )
        self.info = SourceInfo(
            id="oapen",
            name="OAPEN Library",
            kinds=("book",),
            languages=None,  # multilingual (mostly en/de; some ar)
            capabilities=frozenset({"search", "work", "catalog", "book_file", "latest"}),
            homepage_url=f"https://{HOST}/",
            attribution="OAPEN Library — open-access books, licence per book",
            default_settings=defaults.SOURCE_DEFAULT_SETTINGS["oapen"],
            rating_scheme=None,
            book_format="pdf",
        )
        self._tmp: tempfile.TemporaryDirectory[str] | None = None
        self._data_dir = data_dir
        self._http: HttpClientLike | None = None
        self._stack: HttpStack | None = None
        self._clock = clock
        self._mono = monotonic
        self._down: tuple[str, float] | None = None
        self._index: CatalogIndex | None = None
        self.book_progress: Callable[[int, int | None], None] | None = None
        self._budget: RequestBudget | None = None
        if http is not None:
            self.bind_http(http)

    # ---- plumbing --------------------------------------------------------------------------
    def bind_http(self, http: HttpClientLike) -> None:
        self._http = http
        if self._index is not None:
            self._index.close()
        if self._data_dir is None:
            self._tmp = tempfile.TemporaryDirectory(prefix="oapen-")
        directory = self._data_dir or Path(self._tmp.name)  # type: ignore[union-attr]
        index = directory / "oapen_catalog.sqlite"
        self._budget = RequestBudget(
            directory / "oapen_requests.json",
            clock=self._clock,
            earlier=lambda day: old_harvest_count(index, day),
        )
        self._index = CatalogIndex(index, http, budget=self._budget, clock=self._clock)

    def bind_stack(self, stack: HttpStack) -> None:
        self._stack = stack
        self.bind_http(stack.http)

    def configure(self, settings: Mapping[str, Any]) -> None:
        if settings:
            raise ValueError("OAPEN has no settings")

    def close(self) -> None:
        if self._stack is not None:
            self._stack.close()  # first: it unblocks a harvest request in flight
            self._stack = None
        if self._index is not None:
            self._index.close()
        if self._tmp is not None:
            self._tmp.cleanup()
            self._tmp = None

    def status(self) -> tuple[Literal["ok", "unavailable"], str | None]:
        if self._http is None:
            return ("unavailable", "no HTTP client bound")
        if self._down is not None:
            return ("unavailable", self._down[0])
        return ("ok", None)

    def _idx(self) -> CatalogIndex:
        if self._index is None:
            raise SourceError("unavailable", "OAPEN has no HTTP client bound")
        return self._index

    # ---- index lifecycle -------------------------------------------------------------------
    @property
    def catalog_building(self) -> bool:
        return self._index is not None and self._index.empty_and_building

    def start_build(self) -> bool:
        return self._idx().start(force=True)

    def resume_interrupted_build(self) -> bool:
        """Called once at startup: continue a harvest a restart interrupted, without waiting for a search."""
        return self._index is not None and self._index.resume_interrupted()

    def wait_built(self, timeout: float) -> bool:
        return self._idx().wait(timeout)

    def has(self, key: str) -> bool:
        return bool(_KEY.fullmatch(key)) and self._idx().get(key) is not None

    # ---- search / work / catalogue ---------------------------------------------------------
    def search(
        self, query: str, page: int, *, languages: Sequence[str], content_ratings: Sequence[str] | None = None
    ) -> SearchResult:
        idx = self._idx()
        idx.ensure()
        q = query.strip()
        if not q or page < 1 or page > _MAX_SEARCH_PAGE:
            return SearchResult((), None)
        key = self.resolve_url(q)
        if key is not None:
            hit = idx.get(key) if page == 1 else None
            return SearchResult((_listing(hit),) if hit else (), None)
        books, more = idx.search(q, languages, page)
        return SearchResult(tuple(_listing(b) for b in books), page + 1 if more else None)

    def resolve_url(self, url: str) -> str | None:
        url = url.strip()
        key = pdf_key(url)
        if key is not None:
            return key
        try:
            parts = urlsplit(url)
            port = parts.port
        except ValueError:
            return None
        if parts.scheme != "https" or (parts.hostname or "").lower() != HOST or port is not None:
            return None
        m = _HANDLE.fullmatch(parts.path)
        return m.group(1) if m else None

    def latest(self, page: int, *, ticket: Ticket | None = None) -> SearchResult:
        """From the local index, no request."""
        if not 1 <= page <= defaults.LATEST_MAX_PAGE:
            return SearchResult((), None)
        idx = self._idx()
        idx.ensure()
        books, more = idx.latest(page, defaults.LATEST_ROW_LIMIT)
        more = more and page < defaults.LATEST_MAX_PAGE
        return SearchResult(tuple(_listing(b, cover=page == 1) for b in books), page + 1 if more else None)

    def _book(self, key: str) -> Book:
        if not isinstance(key, str) or not _KEY.fullmatch(key):
            raise SourceError("not_found", "not an OAPEN record id")
        idx = self._idx()
        complete = idx.ensure()
        book = idx.get(key)
        if book is None:
            if not complete:
                raise SourceError(
                    "catalog_building", "building the catalogue index", retry_after=BUILDING_RETRY_AFTER_S
                )
            raise SourceError("not_found", "no such OAPEN book")
        return book

    def get_work(self, source_key: str) -> WorkMeta:
        lst = _listing(self._book(source_key), cover=True)
        rtl = lst.original_language in _RTL
        return WorkMeta(
            **{f: getattr(lst, f) for f in lst.__dataclass_fields__},
            reading_direction="rtl" if rtl else "ltr",
        )

    def list_units(
        self,
        source_key: str,
        language: str,
        *,
        ticket: Ticket | None = None,
        progress: Callable[[Sequence[UnitMeta]], bool] | None = None,
    ) -> CatalogResult:
        b = self._book(source_key)
        unit = UnitMeta(source_key=b.key, title=b.title, unit_type="one_shot", availability="available")
        if progress is not None:
            progress((unit,))
        return CatalogResult((unit,), complete=True)

    # ---- the PDF ---------------------------------------------------------------------------
    def book_file(self, unit_key: str, *, ticket: Ticket | None = None) -> FileRef:
        b = self._book(unit_key)
        return FileRef(url=b.pdf_url, format="pdf", size_hint=b.size)

    def fetch_book(self, ref: FileRef, dest: Path, *, max_bytes: int, ticket: Ticket) -> int:
        if ref.format != "pdf":
            raise SourceError("capability", "OAPEN only serves PDF")
        if pdf_key(ref.url) is None:
            raise SourceError("forbidden_host", "not an OAPEN PDF bitstream link")
        http = self._http
        if http is None:
            raise SourceError("unavailable", "OAPEN has no HTTP client bound")
        self._check_reachable()
        cap = min(max_bytes, defaults.PDF_MAX_BYTES)
        if self._budget is not None:
            self._budget.charge_book()
        try:
            size = http.download(
                ref.url, dest, priority=ticket, max_bytes=cap, on_progress=self.book_progress
            )
            with dest.open("rb") as f:
                head = f.read(5)
        except SourceError as e:
            if http.last_transport_error() in ("tls", "connect"):
                self._down = (str(http.last_transport_error()), self._mono())
            if e.code != "preempted":  # a preempted download keeps its partial file for the Range resume
                dest.unlink(missing_ok=True)
            raise
        self._down = None
        if head != _PDF_MAGIC:
            dest.unlink(missing_ok=True)
            raise SourceError("unavailable", "the download was not a PDF")
        return size

    def _check_reachable(self) -> None:
        if self._down is not None and self._mono() - self._down[1] < _RECHECK_S:
            raise SourceError("unavailable", f"OAPEN unreachable ({self._down[0]})")

    # ---- covers ----------------------------------------------------------------------------
    def fetch_cover(self, url: str, *, ticket: Ticket) -> FetchedImage:
        if thumb_key(url) is None:
            raise SourceError("forbidden_host", "not an OAPEN thumbnail link")
        http = self._http
        if http is None:
            raise SourceError("unavailable", "OAPEN has no HTTP client bound")
        self._check_reachable()
        if self._budget is None or not self._budget.take_cover():
            raise SourceError("rate_limited", "today's OAPEN cover budget is used up", retry_after=3600)
        # whatever the caller's priority: a book being opened must not wait for pictures
        res = http.get_bytes(url, priority=Ticket(Priority.BACKGROUND), max_bytes=defaults.COVER_MAX_BYTES)
        return FetchedImage(res.data, res.media_type)

    # ---- not supported ---------------------------------------------------------------------
    def page_descriptor(self, unit_key: str, *, ticket: Ticket) -> PageDescriptor:
        raise SourceError("capability", "OAPEN is read as a PDF, not as page images")

    def fetch_page(self, unit_key: str, desc: PageDescriptor, index: int, *, ticket: Ticket) -> FetchedImage:
        raise SourceError("capability", "OAPEN is read as a PDF, not as page images")
