"""OpenStax (textbooks, English): Creative Commons books as PDF, licence per book.

Plain HTTP through the injected ``HttpClientLike`` (egress policy, robots gate and governor sit below it): one
CMS listing on ``openstax.org`` (``site`` class) holds the whole small catalogue with licences and PDF links; it is
kept in memory for ``OPENSTAX_CATALOG_TTL_S`` and searched there. The PDF comes from ``assets.openstax.org``
(``files`` class) and goes through the server-side PDF renderer. Covers are the CMS's SVG ``cover_url``; it never
reaches the browser: ``fetch_cover`` rasterises it to PNG in a limited worker (``core/svg_raster.py``). ``latest`` is the same listing by publish date. Ledger: ``docs/source-ledger/openstax.md``.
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
from urllib.parse import unquote, urlsplit

from oneshelf.core.coverpad import pad_to_shelf_shape
from oneshelf.core.svg_raster import SvgError, rasterize_svg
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

_HOST = "openstax.org"
_FILES_HOST = "assets.openstax.org"
ORIGIN = f"https://{_HOST}"
CATALOG_URL = (
    f"{ORIGIN}/apps/cms/api/v2/pages/?type=books.Book&fields=title,book_state,license_url,pdf_url,"
    "high_resolution_pdf_url,authors,description,book_subjects,publish_date,cover_url&limit=250&format=json"
)
_MAX_LISTING_REQUESTS = 10
_PAGE_SIZE = 20
_MAX_SEARCH_PAGE = 500
_RECHECK_S = 600.0
_SLUG = re.compile(r"[\w-]{1,120}")
_BOOK_PATH = re.compile(r"^/(?:details/books|books)/([\w-]{1,120})(?:/.*)?$")
_PDF_PATH = re.compile(r"/oscms-prodcms/media/documents/[A-Za-z0-9._()%-]+\.pdf")
_SVG_PATH = re.compile(r"/oscms-prodcms/media/(?:documents|original_images)/[A-Za-z0-9._()%-]+\.svg")
_LICENSE = re.compile(r"https://creativecommons\.org/licenses/(by(?:-nc)?(?:-sa|-nd)?)/(\d\.\d)/?")
_PDF_MAGIC = b"%PDF-"
_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")


@dataclass(frozen=True)
class _Book:
    key: str
    title: str
    creator: str | None
    description: str
    pdf_url: str
    title_norm: str
    subject_norm: str
    published: str  # ISO date, "" when the CMS gives none
    cover: str | None = None  # the CMS's SVG cover, rasterised by fetch_cover


def _norm(s: str) -> str:
    decomposed = unicodedata.normalize("NFKD", s.casefold())
    return "".join(c for c in decomposed if not unicodedata.combining(c))


def _pdf_url(value: Any) -> str | None:
    """``value`` if it is an https PDF in OpenStax's document folder, else None."""
    return _doc_url(value, _PDF_PATH)


def _svg_url(value: Any) -> str | None:
    """``value`` if it is an https SVG in OpenStax's document folder (the book's cover), else None."""
    return _doc_url(value, _SVG_PATH)


def _doc_url(value: Any, path: re.Pattern[str]) -> str | None:
    if not isinstance(value, str):
        return None
    try:
        parts = urlsplit(value)
        port = parts.port
    except ValueError:
        return None
    if (
        parts.scheme != "https"
        or parts.netloc != _FILES_HOST
        or port is not None
        or parts.query
        or parts.fragment
        or not path.fullmatch(parts.path)
        or any(c in unquote(parts.path.rsplit("/", 1)[1]) for c in "/\\")
    ):
        return None
    return value


def _names(values: Any, field: str) -> list[str]:
    out = []
    for v in values if isinstance(values, list) else []:
        inner = v.get("value", v) if isinstance(v, dict) else None
        name = inner.get(field) if isinstance(inner, dict) else None
        if isinstance(name, str) and name.strip():
            out.append(name.strip())
    return out


def _creator(authors: Any) -> str | None:
    """The senior authors (the names OpenStax puts on the book), else the first few."""
    entries = authors if isinstance(authors, list) else []
    senior = [
        a
        for a in entries
        if isinstance(a, dict) and isinstance(a.get("value"), dict) and a["value"].get("senior_author")
    ]
    return ", ".join(_names(senior or entries, "name")[:3]) or None


def _parse_book(raw: Any) -> _Book | None:
    """A live English book with a CC licence and a PDF; anything else is not listed."""
    if not isinstance(raw, dict) or raw.get("book_state") != "live":
        return None
    meta = raw.get("meta")
    if not isinstance(meta, dict) or meta.get("locale") != "en":
        return None
    key, title = meta.get("slug"), raw.get("title")
    licence = _LICENSE.fullmatch(str(raw.get("license_url") or ""))
    pdf = _pdf_url(raw.get("pdf_url")) or _pdf_url(raw.get("high_resolution_pdf_url"))
    if not isinstance(key, str) or not _SLUG.fullmatch(key) or licence is None or pdf is None:
        return None
    if not isinstance(title, str) or not title.strip():
        return None
    subjects = _names(raw.get("book_subjects"), "subject_name")
    label = f"CC {licence.group(1).upper()} {licence.group(2)}"
    about = raw.get("description")
    about = h.parse(about).text(separator=" ").strip() if isinstance(about, str) else ""
    facts = " · ".join([label, *subjects])
    return _Book(
        key=key,
        title=title.strip(),
        creator=_creator(raw.get("authors")),
        description=f"{facts} — {about}" if about else facts,
        pdf_url=pdf,
        title_norm=_norm(title),
        subject_norm=_norm(" ".join(subjects)),
        cover=_svg_url(raw.get("cover_url")),
        published=next(
            (
                m.group()
                for v in (raw.get("publish_date"), meta.get("first_published_at"))
                if isinstance(v, str) and (m := _DATE.match(v))
            ),
            "",
        ),
    )


def _listing(b: _Book) -> Listing:
    return Listing(
        source_key=b.key,
        title=b.title,
        description=b.description,
        creator=b.creator,
        content_type="book",
        original_language="en",
        languages=("en",),
        cover_url=b.cover,
        source_url=f"{ORIGIN}/details/books/{b.key}",
    )


class OpenStaxAdapter:
    def __init__(
        self, http: HttpClientLike | None = None, *, clock: Callable[[], float] = time.monotonic
    ) -> None:
        self.host_classes: tuple[HostClass, ...] = h.build_host_classes(
            defaults.OPENSTAX_HOSTS, defaults.OPENSTAX_CLASSES
        )
        self.info = SourceInfo(
            id="openstax",
            name="OpenStax",
            kinds=("book",),
            languages=("en",),
            capabilities=frozenset({"search", "work", "catalog", "book_file", "latest"}),
            homepage_url=f"{ORIGIN}/",
            attribution="OpenStax, Rice University — Creative Commons licence per book",
            default_settings=defaults.SOURCE_DEFAULT_SETTINGS["openstax"],
            rating_scheme=None,
            book_format="pdf",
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
            raise ValueError("OpenStax has no settings")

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
            raise SourceError("unavailable", "OpenStax has no HTTP client bound")
        if self._down is not None and self._clock() - self._down[1] < _RECHECK_S:
            raise SourceError("unavailable", f"OpenStax unreachable ({self._down[0]})")
        try:
            result = fn(http)
        except SourceError:
            err = http.last_transport_error()
            if err in ("tls", "connect"):
                self._down = (err, self._clock())
            raise
        self._down = None
        return result

    # ---- catalogue -------------------------------------------------------------------------
    def _get_json(self, url: str, ticket: Ticket | Priority) -> Any:
        return self._call(lambda c: c.get_json(url, priority=ticket))

    def _fetch_catalog(self, ticket: Ticket | Priority) -> dict[str, _Book]:
        raw: list[Any] = []
        for _ in range(_MAX_LISTING_REQUESTS):
            url = f"{CATALOG_URL}&offset={len(raw)}" if raw else CATALOG_URL
            body = self._get_json(url, ticket)
            items = body.get("items") if isinstance(body, dict) else None
            meta = body.get("meta") if isinstance(body, dict) else None
            total = meta.get("total_count") if isinstance(meta, dict) else None
            if not isinstance(items, list) or not isinstance(total, int):
                raise SourceError("parse_error", "unexpected OpenStax book listing")
            raw.extend(items)
            if not items or len(raw) >= total:
                break
        return {b.key: b for r in raw if (b := _parse_book(r)) is not None}

    def _catalog(self, ticket: Ticket | Priority) -> dict[str, _Book]:
        """Single-flight: one listing request however many readers ask. While a refresh runs, and after one
        that failed, the old copy serves."""
        if not self._lock.acquire(blocking=not self._books):
            return self._books
        try:
            ttl = defaults.OPENSTAX_CATALOG_TTL_S
            if self._loaded_at is not None and self._clock() - self._loaded_at <= ttl:
                return self._books
            try:
                fresh = self._fetch_catalog(ticket)
                if self._books and not fresh:
                    raise SourceError("parse_error", "the OpenStax listing holds no usable book")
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
        if not isinstance(key, str) or not _SLUG.fullmatch(key):
            raise SourceError("not_found", "not an OpenStax book key")
        book = self._catalog(ticket).get(key)
        if book is None:
            raise SourceError("not_found", "no such OpenStax book")
        return book

    # ---- search / work ---------------------------------------------------------------------
    def search(
        self, query: str, page: int, *, languages: Sequence[str], content_ratings: Sequence[str] | None = None
    ) -> SearchResult:
        words = _norm(query).split()
        if not words or page < 1 or page > _MAX_SEARCH_PAGE:
            return SearchResult((), None)
        books = self._catalog(Priority.INTERACTIVE)
        key = self.resolve_url(query)
        if key is not None:
            hits = [books[key]] if key in books else []
        else:
            hits = [b for b in books.values() if all(w in f"{b.title_norm} {b.subject_norm}" for w in words)]
            hits.sort(key=lambda b: (not all(w in b.title_norm for w in words), b.title_norm))
        start = (page - 1) * _PAGE_SIZE
        more = len(hits) > start + _PAGE_SIZE
        return SearchResult(
            tuple(_listing(b) for b in hits[start : start + _PAGE_SIZE]), page + 1 if more else None
        )

    def resolve_url(self, url: str) -> str | None:
        try:
            parts = urlsplit(url.strip())
            port = parts.port
        except ValueError:
            return None
        if parts.scheme != "https" or (parts.hostname or "").lower() != _HOST or port is not None:
            return None
        m = _BOOK_PATH.fullmatch(parts.path)
        return m.group(1) if m else None

    def latest(self, page: int, *, ticket: Ticket | None = None) -> SearchResult:
        """Newest publish date first, from the same one listing that answers search."""
        if not 1 <= page <= defaults.LATEST_MAX_PAGE:
            return SearchResult((), None)
        books = self._catalog(ticket or Priority.INTERACTIVE).values()
        ordered = sorted(books, key=lambda b: (b.published, b.key), reverse=True)
        size = defaults.LATEST_ROW_LIMIT
        more = page < defaults.LATEST_MAX_PAGE and len(ordered) > page * size
        return SearchResult(
            tuple(_listing(b) for b in ordered[(page - 1) * size : page * size]), page + 1 if more else None
        )

    def get_work(self, source_key: str) -> WorkMeta:
        lst = _listing(self._book(source_key, Priority.INTERACTIVE))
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

    # ---- the PDF ---------------------------------------------------------------------------
    def book_file(self, unit_key: str, *, ticket: Ticket | None = None) -> FileRef:
        b = self._book(unit_key, ticket or Priority.INTERACTIVE)
        return FileRef(url=b.pdf_url, format="pdf")

    def fetch_book(self, ref: FileRef, dest: Path, *, max_bytes: int, ticket: Ticket) -> int:
        if ref.format != "pdf":
            raise SourceError("capability", "OpenStax is read as PDF")
        url = _pdf_url(ref.url)
        if url is None:
            raise SourceError("forbidden_host", "not an OpenStax PDF link")
        cap = min(max_bytes, defaults.PDF_MAX_BYTES)
        # http.download keeps a partial file only when a later try can resume it (Range), and removes it otherwise
        size = int(
            self._call(
                lambda c: c.download(
                    url, dest, priority=ticket, max_bytes=cap, on_progress=self.book_progress
                )
            )
        )
        with dest.open("rb") as f:
            head = f.read(5)
        if head != _PDF_MAGIC:
            dest.unlink(missing_ok=True)
            raise SourceError("unavailable", "the download was not a PDF")
        return size

    def fetch_cover(self, url: str, *, ticket: Ticket) -> FetchedImage:
        """The SVG cover, rendered to PNG on the server; the SVG itself is never served."""
        clean = _svg_url(url)
        if clean is None or ".." in clean:
            raise SourceError("forbidden_host", "cover is not an OpenStax CMS cover")
        res = self._call(lambda c: c.get_bytes(clean, priority=ticket, max_bytes=defaults.SVG_MAX_BYTES))
        try:
            png = rasterize_svg(res.data, width=defaults.SVG_RASTER_WIDTH)
        except SvgError as e:
            raise SourceError("unavailable", f"cover not rendered: {e}") from e
        return FetchedImage(*pad_to_shelf_shape(png, "image/png"))

    # ---- not supported ---------------------------------------------------------------------

    def page_descriptor(self, unit_key: str, *, ticket: Ticket) -> PageDescriptor:
        raise SourceError("capability", "OpenStax is read as a PDF, not as page images")

    def fetch_page(self, unit_key: str, desc: PageDescriptor, index: int, *, ticket: Ticket) -> FetchedImage:
        raise SourceError("capability", "OpenStax is read as a PDF, not as page images")
