"""NASA e-books (history, aeronautics): US government works, read in-app as EPUB, else PDF.

The list is the cards of ``https://www.nasa.gov/ebooks/`` that link to ``www.nasa.gov`` (the Hubble titles live on
``science.nasa.gov``, a host this source does not use), kept in memory for ``NASA_CATALOG_TTL_S`` and searched
there. The book file is read from the book's own page at ``book_file`` time: the EPUB on ``www.nasa.gov`` if there
is one, else the PDF. Ledger: ``docs/source-ledger/nasa.md``.
"""

from __future__ import annotations

import re
import threading
import time
import unicodedata
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal
from urllib.parse import urlsplit

from oneshelf.core.coverpad import pad_to_shelf_shape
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

_HOST = "www.nasa.gov"
ORIGIN = f"https://{_HOST}"
CATALOG_URL = f"{ORIGIN}/ebooks/"
_HTML = "text/html"
_PAGE_SIZE = 20
_RECHECK_S = 600.0
_KEY = re.compile(r"(?:history|aeronautics)(?:/[a-z0-9][a-z0-9-]{0,200}){1,3}")
_FILE_PATH = re.compile(r"/wp-content/uploads/\d{4}/\d{2}/[A-Za-z0-9_()%-][A-Za-z0-9._()%-]*\.(epub|pdf)")
_IMAGE_PATH = re.compile(r"/wp-content/uploads/\d{4}/\d{2}/[A-Za-z0-9._()%-]+\.(?:jpe?g|png|webp)")
_MAGIC = {"epub": b"PK\x03\x04", "pdf": b"%PDF-"}


@dataclass(frozen=True)
class _Book:
    key: str
    title: str
    cover: str | None


def _norm(s: str) -> str:
    decomposed = unicodedata.normalize("NFKD", s.casefold())
    return "".join(c for c in decomposed if not unicodedata.combining(c))


def _slug(title: str) -> str:
    """The URL slug NASA would give the title's main part (before the colon)."""
    return re.sub(r"[^a-z0-9]+", "-", _norm(title.split(":", 1)[0])).strip("-")


def _key(url: str | None) -> str | None:
    """The book key (page path without slashes at the ends) of a ``www.nasa.gov`` page URL, else None."""
    if not url:
        return None
    try:
        parts = urlsplit(url.strip())
        port = parts.port
    except ValueError:
        return None
    if parts.scheme != "https" or (parts.hostname or "").lower() != _HOST or port is not None:
        return None
    path = parts.path.strip("/")
    return path if _KEY.fullmatch(path) else None


def _upload_url(url: str, path: re.Pattern[str]) -> str | None:
    """``url`` if it is an https upload on ``www.nasa.gov`` whose path matches ``path``."""
    try:
        parts = urlsplit(url)
        port = parts.port
    except ValueError:
        return None
    if parts.scheme != "https" or parts.netloc != _HOST or port is not None:
        return None
    return url if path.fullmatch(parts.path) else None


def _parse_list(doc: Any) -> dict[str, _Book]:
    books: dict[str, _Book] = {}
    for card in doc.css("div.hds-card"):
        title = h.text(card.css_first("h3"))
        key = next((k for a in card.css("a[href]") if (k := _key(a.attributes.get("href")))), None)
        if not title or not key or key in books:
            continue
        src = h.attr_url(card.css_first("img"), "src", CATALOG_URL, (_HOST,))
        books[key] = _Book(key, title, _upload_url(src.split("?")[0], _IMAGE_PATH) if src else None)
    return books


def _files(doc: Any) -> dict[str, str]:
    """``{"epub": url, "pdf": url}`` for the first file of each kind linked from the page's content."""
    out: dict[str, str] = {}
    for a in doc.css("main a[href]"):
        url = h.attr_url(a, "href", ORIGIN + "/", (_HOST,))
        if url and _upload_url(url, _FILE_PATH):
            out.setdefault(urlsplit(url).path.rsplit(".", 1)[1], url)
    return out


def _listing(b: _Book, description: str | None = None) -> Listing:
    return Listing(
        source_key=b.key,
        title=b.title,
        description=description,
        creator="NASA",
        content_type="book",
        original_language="en",
        languages=("en",),
        cover_url=b.cover,
        source_url=f"{ORIGIN}/{b.key}/",
    )


class NasaAdapter:
    def __init__(
        self, http: HttpClientLike | None = None, *, clock: Callable[[], float] = time.monotonic
    ) -> None:
        self.host_classes: tuple[HostClass, ...] = h.build_host_classes(
            defaults.NASA_HOSTS, defaults.NASA_CLASSES
        )
        self.info = SourceInfo(
            id="nasa",
            name="NASA e-Books",
            kinds=("book",),
            languages=("en",),
            capabilities=frozenset({"search", "work", "catalog", "book_file"}),
            homepage_url=CATALOG_URL,
            attribution="NASA — U.S. government works; no endorsement by NASA is implied",
            default_settings=defaults.SOURCE_DEFAULT_SETTINGS["nasa"],
            rating_scheme=None,
            book_format=None,  # EPUB or PDF per book: ``book_file`` says which
        )
        self._http = http
        self._stack: HttpStack | None = None
        self._clock = clock
        self._down: tuple[str, float] | None = None
        self._books: dict[str, _Book] = {}
        self._loaded_at: float | None = None
        self._lock = threading.Lock()
        self.book_progress: Callable[[int, int | None], None] | None = None

    # ---- plumbing --------------------------------------------------------------------------
    def bind_http(self, http: HttpClientLike) -> None:
        self._http = http

    def bind_stack(self, stack: HttpStack) -> None:
        self._stack = stack
        self._http = stack.http

    def configure(self, settings: Mapping[str, Any]) -> None:
        if settings:
            raise ValueError("NASA e-Books has no settings")

    def close(self) -> None:
        if self._stack is not None:
            self._stack.close()
            self._stack = None

    def status(self) -> tuple[Literal["ok", "unavailable"], str | None]:
        if self._http is None:
            return ("unavailable", "no HTTP client bound")
        if self._down is not None:
            return ("unavailable", self._down[0])
        return ("ok", None)

    def _call(self, fn: Callable[[HttpClientLike], Any]) -> Any:
        """Transport failures mark the source down; while down nothing is sent until ``_RECHECK_S`` passed."""
        http = self._http
        if http is None:
            raise SourceError("unavailable", "NASA e-Books has no HTTP client bound")
        if self._down is not None and self._clock() - self._down[1] < _RECHECK_S:
            raise SourceError("unavailable", f"NASA unreachable ({self._down[0]})")
        try:
            result = fn(http)
        except SourceError:
            err = http.last_transport_error()
            if err in ("tls", "connect", "refused"):
                self._down = (err, self._clock())
            raise
        self._down = None
        return result

    def _page(self, url: str, ticket: Ticket | Priority) -> Any:
        return h.parse(self._call(lambda c: c.get_text(url, priority=ticket, accept=_HTML)))

    # ---- the list --------------------------------------------------------------------------
    def _catalog(self, ticket: Ticket | Priority) -> dict[str, _Book]:
        """Single-flight: one list request however many readers ask. While a refresh runs, and after one that
        failed, the old copy serves."""
        if not self._lock.acquire(blocking=not self._books):
            return self._books
        try:
            ttl = defaults.NASA_CATALOG_TTL_S
            if self._loaded_at is not None and self._clock() - self._loaded_at <= ttl:
                return self._books
            try:
                fresh = _parse_list(self._page(CATALOG_URL, ticket))
                if not fresh:
                    raise SourceError("parse_error", "the NASA e-book page lists no book")
                self._books = fresh
                self._loaded_at = self._clock()
            except SourceError:
                if not self._books:
                    raise
                self._loaded_at = self._clock() - ttl + _RECHECK_S  # the next attempt in _RECHECK_S
            return self._books
        finally:
            self._lock.release()

    def _book(self, key: str, ticket: Ticket | Priority) -> _Book:
        if not isinstance(key, str) or not _KEY.fullmatch(key):
            raise SourceError("not_found", "not a NASA e-book key")
        book = self._catalog(ticket).get(key)
        if book is None:
            raise SourceError("not_found", "no such NASA e-book")
        return book

    # ---- search / work ---------------------------------------------------------------------
    def search(
        self, query: str, page: int, *, languages: Sequence[str], content_ratings: Sequence[str] | None = None
    ) -> SearchResult:
        words = _norm(query).split()
        if not words or page < 1 or (languages and "en" not in languages):
            return SearchResult((), None)
        books = self._catalog(Priority.INTERACTIVE)
        key = self.resolve_url(query)
        if key is not None:
            hits = [books[key]] if key in books else []
        else:
            hits = [b for b in books.values() if all(w in _norm(b.title) for w in words)]
        start = (page - 1) * _PAGE_SIZE
        more = len(hits) > start + _PAGE_SIZE
        return SearchResult(
            tuple(_listing(b) for b in hits[start : start + _PAGE_SIZE]), page + 1 if more else None
        )

    def resolve_url(self, url: str) -> str | None:
        return _key(url)

    def latest(self, page: int, *, ticket: Ticket | None = None) -> SearchResult:
        raise SourceError("capability", "the NASA e-book list carries no dates")

    def get_work(self, source_key: str) -> WorkMeta:
        book = self._book(source_key, Priority.INTERACTIVE)
        doc = self._page(f"{ORIGIN}/{book.key}/", Priority.INTERACTIVE)
        meta = doc.css_first("meta[name='description']")
        about = (meta.attributes.get("content") if meta else None) or h.og(doc, "og:description") or ""
        lst = _listing(book, about.strip() or None)
        return WorkMeta(**{f: getattr(lst, f) for f in lst.__dataclass_fields__}, reading_direction="ltr")

    def list_units(
        self,
        source_key: str,
        language: str,
        *,
        ticket: Ticket | None = None,
        progress: Callable[[Sequence[UnitMeta]], bool] | None = None,
    ) -> CatalogResult:
        b = self._book(source_key, ticket or Priority.INTERACTIVE)
        unit = UnitMeta(source_key=b.key, title=b.title, unit_type="one_shot", availability="available")
        if progress is not None:
            progress((unit,))
        return CatalogResult((unit,), complete=True)

    # ---- the file --------------------------------------------------------------------------
    def book_file(self, unit_key: str, *, ticket: Ticket | None = None) -> FileRef:
        who = ticket or Priority.INTERACTIVE
        book = self._book(unit_key, who)
        doc = self._page(f"{ORIGIN}/{book.key}/", who)
        files = _files(doc)
        if not files:  # an article about the book: its files are on the page the article links to
            slug = _slug(book.title)
            for a in doc.css("main a[href]"):
                key = _key(a.attributes.get("href"))
                if key and key != book.key and key.rsplit("/", 1)[1].startswith(f"{slug}-"):
                    files = _files(self._page(f"{ORIGIN}/{key}/", who))
                    break
        if "epub" in files:
            return FileRef(url=files["epub"], format="epub")
        if "pdf" in files:
            return FileRef(url=files["pdf"], format="pdf")
        raise SourceError("capability", "no EPUB or PDF on www.nasa.gov for this book")

    def fetch_book(self, ref: FileRef, dest: Path, *, max_bytes: int, ticket: Ticket) -> int:
        url = _upload_url(ref.url, _FILE_PATH)
        if url is None or ref.format not in _MAGIC:
            raise SourceError("forbidden_host", "not a NASA e-book file link")
        cap = min(max_bytes, defaults.PDF_MAX_BYTES if ref.format == "pdf" else defaults.BOOK_MAX_BYTES)
        # http.download keeps a partial file only when a later try can resume it (Range), and removes it otherwise
        size = int(
            self._call(
                lambda c: c.download(
                    url, dest, priority=ticket, max_bytes=cap, on_progress=self.book_progress
                )
            )
        )
        magic = _MAGIC[ref.format]
        with dest.open("rb") as f:
            head = f.read(len(magic))
        if head != magic:
            dest.unlink(missing_ok=True)
            raise SourceError("unavailable", f"the download was not {ref.format.upper()}")
        return size

    def fetch_cover(self, url: str, *, ticket: Ticket) -> FetchedImage:
        clean = _upload_url(url, _IMAGE_PATH)
        if clean is None or urlsplit(clean).query:
            raise SourceError("forbidden_host", "cover is not a www.nasa.gov upload")
        small = f"{clean}?w={defaults.NASA_COVER_WIDTH}"
        res = self._call(lambda c: c.get_bytes(small, priority=ticket, max_bytes=defaults.COVER_MAX_BYTES))
        return FetchedImage(*pad_to_shelf_shape(res.data, res.media_type))

    # ---- not supported ---------------------------------------------------------------------
    def page_descriptor(self, unit_key: str, *, ticket: Ticket) -> PageDescriptor:
        raise SourceError("capability", "NASA e-books are read as EPUB or PDF, not as page images")

    def fetch_page(self, unit_key: str, desc: PageDescriptor, index: int, *, ticket: Ticket) -> FetchedImage:
        raise SourceError("capability", "NASA e-books are read as EPUB or PDF, not as page images")
