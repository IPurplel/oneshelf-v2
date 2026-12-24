"""Green Tea Press (Allen Downey): free computing and statistics textbooks, English, read as PDF.

The catalogue is the fixed list ``defaults.GREENTEA_BOOKS``, so search and the work screen make no request. The
only traffic is the PDF on ``greenteapress.com``, one request per 10 s (robots ``Crawl-delay``). The books have no
covers here: each would cost its own 10 s slot and hold up the book behind it. Ledger:
``docs/source-ledger/greentea.md``.
"""

from __future__ import annotations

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
    SearchResult,
    SourceError,
    SourceInfo,
    Ticket,
    UnitMeta,
    WorkMeta,
)
from oneshelf.sources.http import HttpStack

_HOST = "greenteapress.com"
ORIGIN = f"https://{_HOST}"
_PDF_MAGIC = b"%PDF-"


def _pdf_url(key: str) -> str:
    return f"{ORIGIN}/{defaults.GREENTEA_BOOKS[key]['file']}"


def _page_url(key: str) -> str:
    return f"{ORIGIN}/wp/{defaults.GREENTEA_BOOKS[key]['page']}/"


def _known(key: str) -> str:
    if key not in defaults.GREENTEA_BOOKS:
        raise SourceError("not_found", "no such Green Tea Press book")
    return key


def _listing(key: str) -> Listing:
    book = defaults.GREENTEA_BOOKS[key]
    return Listing(
        source_key=key,
        title=book["title"],
        description=f"{book['licence']} · {book['about']}",
        creator=book["authors"],
        content_type="book",
        original_language="en",
        languages=("en",),
        source_url=_page_url(key),
    )


class GreenTeaAdapter:
    def __init__(self, http: HttpClientLike | None = None) -> None:
        self.host_classes: tuple[HostClass, ...] = h.build_host_classes(
            defaults.GREENTEA_HOSTS, defaults.GREENTEA_CLASSES
        )
        self.info = SourceInfo(
            id="greentea",
            name="Green Tea Press",
            kinds=("book",),
            languages=("en",),
            capabilities=frozenset({"search", "work", "catalog", "book_file"}),
            homepage_url=f"{ORIGIN}/",
            attribution="Green Tea Press, Allen B. Downey and co-authors — free licence per book",
            default_settings=defaults.SOURCE_DEFAULT_SETTINGS["greentea"],
            rating_scheme=None,
            book_format="pdf",
        )
        self._http = http
        self._stack: HttpStack | None = None
        self.book_progress: Callable[[int, int | None], None] | None = None

    # ---- plumbing --------------------------------------------------------------------------
    def bind_http(self, http: HttpClientLike) -> None:
        self._http = http

    def bind_stack(self, stack: HttpStack) -> None:
        self._stack = stack
        self._http = stack.http

    def configure(self, settings: Mapping[str, Any]) -> None:
        if settings:
            raise ValueError("Green Tea Press has no settings")

    def close(self) -> None:
        if self._stack is not None:
            self._stack.close()
            self._stack = None

    def status(self) -> tuple[Literal["ok", "unavailable"], str | None]:
        if self._http is None:
            return ("unavailable", "no HTTP client bound")
        err = self._http.last_transport_error()
        if err in ("tls", "connect"):
            return ("unavailable", err)
        return ("ok", None)

    # ---- search / work ---------------------------------------------------------------------
    def search(
        self, query: str, page: int, *, languages: Sequence[str], content_ratings: Sequence[str] | None = None
    ) -> SearchResult:
        words = h.normalize_title(query).split()
        if not words or page != 1:
            return SearchResult((), None)
        pasted = self.resolve_url(query)
        if pasted is not None:
            return SearchResult((_listing(pasted),), None)
        hits: list[tuple[bool, str]] = []
        for key, book in defaults.GREENTEA_BOOKS.items():
            title = h.normalize_title(book["title"])
            hay = f"{title} {h.normalize_title(f'{book["about"]} {book["authors"]}')}"
            if all(w in hay for w in words):
                hits.append((not all(w in title for w in words), key))
        hits.sort(key=lambda hit: hit[0])  # title matches first, else the list's own order
        return SearchResult(tuple(_listing(key) for _, key in hits), None)

    def resolve_url(self, url: str) -> str | None:
        try:
            parts = urlsplit(url.strip())
            port = parts.port
        except ValueError:
            return None
        if parts.scheme not in ("http", "https") or parts.hostname != _HOST or port is not None:
            return None
        path = parts.path.rstrip("/")
        for key, book in defaults.GREENTEA_BOOKS.items():
            if path in (f"/wp/{book['page']}", f"/{book['file']}"):
                return key
        return None

    def latest(self, page: int, *, ticket: Ticket | None = None) -> SearchResult:
        raise SourceError("capability", "Green Tea Press has no latest list")

    def get_work(self, source_key: str) -> WorkMeta:
        lst = _listing(_known(source_key))
        return WorkMeta(**{f: getattr(lst, f) for f in lst.__dataclass_fields__}, reading_direction="ltr")

    def list_units(
        self,
        source_key: str,
        language: str,
        *,
        ticket: Ticket | None = None,
        progress: Callable[[Sequence[UnitMeta]], bool] | None = None,
    ) -> CatalogResult:
        book = defaults.GREENTEA_BOOKS[_known(source_key)]
        unit = UnitMeta(
            source_key=source_key, title=book["title"], unit_type="one_shot", availability="available"
        )
        if progress is not None:
            progress((unit,))
        return CatalogResult((unit,), complete=True)

    # ---- the PDF ---------------------------------------------------------------------------
    def book_file(self, unit_key: str, *, ticket: Ticket | None = None) -> FileRef:
        return FileRef(url=_pdf_url(_known(unit_key)), format="pdf")

    def fetch_book(self, ref: FileRef, dest: Path, *, max_bytes: int, ticket: Ticket) -> int:
        if ref.format != "pdf":
            raise SourceError("capability", "Green Tea Press books are read as PDF")
        if ref.url not in {_pdf_url(key) for key in defaults.GREENTEA_BOOKS}:
            raise SourceError("forbidden_host", "not a listed Green Tea Press PDF")
        if self._http is None:
            raise SourceError("unavailable", "Green Tea Press has no HTTP client bound")
        # http.download keeps a partial file only when a later try can resume it (Range)
        size = self._http.download(
            ref.url,
            dest,
            priority=ticket,
            max_bytes=min(max_bytes, defaults.PDF_MAX_BYTES),
            on_progress=self.book_progress,
        )
        with dest.open("rb") as f:
            head = f.read(len(_PDF_MAGIC))
        if head != _PDF_MAGIC:
            dest.unlink(missing_ok=True)
            raise SourceError("unavailable", "the download was not a PDF")
        return size

    # ---- not supported ---------------------------------------------------------------------
    def fetch_cover(self, url: str, *, ticket: Ticket) -> FetchedImage:
        raise SourceError("capability", "Green Tea Press books carry no covers")

    def page_descriptor(self, unit_key: str, *, ticket: Ticket) -> PageDescriptor:
        raise SourceError("capability", "Green Tea Press books are read as PDF, not as page images")

    def fetch_page(self, unit_key: str, desc: PageDescriptor, index: int, *, ticket: Ticket) -> FetchedImage:
        raise SourceError("capability", "Green Tea Press books are read as PDF, not as page images")
