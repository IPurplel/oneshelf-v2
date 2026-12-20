"""Arabic Collections Online (المجموعات العربية على الإنترنت, NYU): public-domain Arabic books as PDF.

Plain HTTP through the injected ``HttpClientLike`` (egress policy, robots gate and governor sit below it): the
public search page on ``aco.dlib.nyu.edu`` (``site`` class) answers search, work and catalogue (the book page is
a JavaScript viewer with no metadata, so a work is read from a search by its id); the low-resolution PDF comes
from ``mc.dlib.nyu.edu`` (``files`` class) and goes through the server-side PDF renderer. Ledger:
``docs/source-ledger/aco.md``.
"""

from __future__ import annotations

import re
import threading
import time
import unicodedata
from collections import OrderedDict
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal
from urllib.parse import parse_qs, quote, urlsplit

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

ORIGIN = "https://aco.dlib.nyu.edu"
_HOST = "aco.dlib.nyu.edu"
_FILES_HOST = "mc.dlib.nyu.edu"
_HTML = "text/html"
_MAX_SEARCH_PAGE = 500
_RECHECK_S = 600.0
_CACHE_TTL_S = 600.0
_CACHE_MAX = 128
_KEY_PAT = r"[a-z]+_aco\d{6}"
_KEY = re.compile(_KEY_PAT)
_BOOK_PATH = re.compile(rf"^/book/({_KEY_PAT})(?:/\d+)?/?$")
_PDF_PATH = re.compile(rf"^/files/books/({_KEY_PAT})/({_KEY_PAT})_lo\.pdf$")
_TRAIL = " \t:/,;.،؛"
_PDF_MAGIC = b"%PDF-"


def _check_key(key: str) -> str:
    if not isinstance(key, str) or not _KEY.fullmatch(key):
        raise SourceError("not_found", "not an Arabic Collections Online key")
    return key


def _page_url(key: str) -> str:
    return f"{ORIGIN}/book/{key}/1"


def _lo_url(key: str) -> str:
    return f"https://{_FILES_HOST}/files/books/{key}/{key}_lo.pdf"


def _strip(s: str) -> str:
    return unicodedata.normalize("NFC", s).strip(_TRAIL)


def host_classes_from_defaults() -> tuple[HostClass, ...]:
    return h.build_host_classes(defaults.ACO_HOSTS, defaults.ACO_CLASSES)


@dataclass(frozen=True)
class _Item:
    key: str
    title: str
    alt_title: str | None
    creator: str | None
    description: str | None
    lo_pdf: str | None


def _listing(i: _Item) -> Listing:
    return Listing(
        source_key=i.key,
        title=i.title,
        alt_titles=(i.alt_title,) if i.alt_title else (),
        description=i.description,
        creator=i.creator,
        content_type="book",
        original_language="ar",
        languages=("ar",),
        cover_url=None,
        source_url=_page_url(i.key),
    )


class AcoAdapter:
    def __init__(
        self, http: HttpClientLike | None = None, *, clock: Callable[[], float] = time.monotonic
    ) -> None:
        self.host_classes: tuple[HostClass, ...] = host_classes_from_defaults()
        self.info = SourceInfo(
            id="aco",
            name="Arabic Collections Online",
            kinds=("book",),
            languages=("ar",),
            capabilities=frozenset({"search", "work", "catalog", "book_file"}),
            homepage_url=f"{ORIGIN}/",
            attribution="Arabic Collections Online — NYU and partner libraries, public domain",
            default_settings=defaults.SOURCE_DEFAULT_SETTINGS["aco"],
            rating_scheme=None,
            book_format="pdf",
        )
        self._http = http
        self._stack: HttpStack | None = None
        self._clock = clock
        self._down: tuple[str, float] | None = None
        self._cache: OrderedDict[str, tuple[float, _Item]] = OrderedDict()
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
            raise ValueError("Arabic Collections Online has no settings")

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
            raise SourceError("unavailable", "Arabic Collections Online has no HTTP client bound")
        if self._down is not None and self._clock() - self._down[1] < _RECHECK_S:
            raise SourceError("unavailable", f"Arabic Collections Online unreachable ({self._down[0]})")
        try:
            result = fn(http)
        except SourceError:
            err = http.last_transport_error()
            if err in ("tls", "connect"):
                self._down = (err, self._clock())
            raise
        self._down = None
        return result

    def _page(self, url: str, ticket: Ticket | Priority) -> Any:
        return h.parse(self._call(lambda c: c.get_text(url, priority=ticket, accept=_HTML)))

    # ---- cache -----------------------------------------------------------------------------
    def _remember(self, items: Sequence[_Item]) -> None:
        with self._lock:
            for i in items:
                self._cache[i.key] = (self._clock(), i)
                self._cache.move_to_end(i.key)
            while len(self._cache) > _CACHE_MAX:
                self._cache.popitem(last=False)

    def _cached(self, key: str) -> _Item | None:
        with self._lock:
            hit = self._cache.get(key)
            if hit is None:
                return None
            if self._clock() - hit[0] > _CACHE_TTL_S:
                del self._cache[key]
                return None
            return hit[1]

    # ---- parsing ---------------------------------------------------------------------------
    @staticmethod
    def _lo_link(card: Any, base: str, key: str) -> str | None:
        """The low-resolution PDF link of this card, upgraded to https and checked: host ``mc.dlib.nyu.edu``,
        path ``/files/books/{key}/{key}_lo.pdf`` exactly (the site writes ``http://``; the host answers https)."""
        for a in card.css("a.pdf-button[href]"):
            raw = (a.attributes.get("href") or "").strip()
            try:
                parts = urlsplit(raw)
            except ValueError:
                continue
            if parts.scheme not in ("http", "https") or (parts.hostname or "") != _FILES_HOST:
                continue
            m = _PDF_PATH.fullmatch(parts.path)
            if m and m.group(1) == key and m.group(2) == key and not parts.query:
                return _lo_url(key)
        return None

    def _parse_items(self, doc: Any, base: str) -> list[_Item]:
        out: list[_Item] = []
        seen: set[str] = set()
        for card in doc.css(".item-list > .item"):
            en = card.css_first(".flexcol[dir='ltr']")
            ar = card.css_first(".flexcol[dir='rtl']")
            key = None
            for a in card.css("a[href]"):
                try:
                    path = urlsplit((a.attributes.get("href") or "").strip()).path
                except ValueError:  # malformed link in untrusted HTML: skip it
                    continue
                m = _BOOK_PATH.fullmatch(path)
                if m:
                    key = m.group(1)
                    break
            if not key or key in seen:
                continue
            en_title = _strip(h.text(en.css_first(".md_title a"))) if en else ""
            ar_title = _strip(h.text(ar.css_first(".md_title a"))) if ar else ""
            title = ar_title or en_title
            if not title:
                continue
            alt = en_title if ar_title and en_title and en_title != ar_title else None
            ar_author = _strip(h.text(ar.css_first(".md_author"))) if ar else ""
            en_author = _strip(h.text(en.css_first(".md_author"))) if en else ""
            pub = h.text(en.css_first("a.md_publisher")) if en else ""
            date = (
                h.text(en.css_first(".md_pubdate")).replace("Date of Publication:", "").strip() if en else ""
            )
            prov = _strip(h.text(en.css_first(".md_provider"))) if en else ""
            desc = " · ".join(x for x in (_strip(pub), _strip(date), prov) if x) or None
            seen.add(key)
            out.append(
                _Item(key, title, alt, ar_author or en_author or None, desc, self._lo_link(card, base, key))
            )
        return out

    # ---- search ----------------------------------------------------------------------------
    def search(
        self, query: str, page: int, *, languages: Sequence[str], content_ratings: Sequence[str] | None = None
    ) -> SearchResult:
        q = query.strip()
        if not q or page < 1 or page > _MAX_SEARCH_PAGE:
            return SearchResult((), None)
        url = f"{ORIGIN}/search?q={quote(q, safe='')}" + (f"&page={page}" if page > 1 else "")
        doc = self._page(url, Priority.INTERACTIVE)
        items = self._parse_items(doc, url)
        self._remember(items)
        return SearchResult(tuple(_listing(i) for i in items), self._next_page(doc, url, page))

    @staticmethod
    def _next_page(doc: Any, base: str, page: int) -> int | None:
        if page >= _MAX_SEARCH_PAGE:
            return None
        for link in doc.css("a[rel='next']"):
            href = h.attr_url(link, "href", base, (_HOST,))
            if href and parse_qs(urlsplit(href).query).get("page") == [str(page + 1)]:
                return page + 1
        return None

    def resolve_url(self, url: str) -> str | None:
        try:
            parts = urlsplit(url.strip())
            port = parts.port
        except ValueError:
            return None
        if (
            parts.scheme not in ("http", "https")
            or (parts.hostname or "").lower() != _HOST
            or port is not None
        ):
            return None
        m = _BOOK_PATH.fullmatch(parts.path)
        return m.group(1) if m else None

    def latest(self, page: int, *, ticket: Ticket | None = None) -> SearchResult:
        raise SourceError("capability", "this source has no latest list")

    # ---- work / catalogue ------------------------------------------------------------------
    def _item(self, key: str, ticket: Ticket | Priority) -> _Item:
        """The book's metadata: the book page is a viewer shell, so ask the search for the id itself."""
        hit = self._cached(key)
        if hit is not None:
            return hit
        url = f"{ORIGIN}/search?q={key}"
        items = self._parse_items(self._page(url, ticket), url)
        self._remember(items)
        for i in items:
            if i.key == key:
                return i
        raise SourceError("not_found", "no such book")

    def get_work(self, source_key: str) -> WorkMeta:
        i = self._item(_check_key(source_key), Priority.INTERACTIVE)
        lst = _listing(i)
        return WorkMeta(**{f: getattr(lst, f) for f in lst.__dataclass_fields__}, reading_direction="rtl")

    def list_units(
        self,
        source_key: str,
        language: str,
        *,
        ticket: Ticket | None = None,
        progress: Callable[[Sequence[UnitMeta]], bool] | None = None,
    ) -> CatalogResult:
        i = self._item(_check_key(source_key), ticket or Priority.INTERACTIVE)
        unit = UnitMeta(
            source_key=i.key,
            title=i.title,
            unit_type="one_shot",
            availability="available" if i.lo_pdf else "external",
            external_url=None if i.lo_pdf else _page_url(i.key),
        )
        if progress is not None:
            progress((unit,))
        return CatalogResult((unit,), complete=True)

    # ---- the PDF ---------------------------------------------------------------------------
    def book_file(self, unit_key: str, *, ticket: Ticket | None = None) -> FileRef:
        i = self._item(_check_key(unit_key), ticket or Priority.INTERACTIVE)
        if i.lo_pdf is None:
            raise SourceError("capability", "no low-resolution PDF for this book")
        return FileRef(url=i.lo_pdf, format="pdf")

    def fetch_book(self, ref: FileRef, dest: Path, *, max_bytes: int, ticket: Ticket) -> int:
        if ref.format != "pdf":
            raise SourceError("capability", "Arabic Collections Online only serves PDF")
        try:
            parts = urlsplit(ref.url)
            port = parts.port
        except ValueError:
            raise SourceError("forbidden_host", "not an Arabic Collections Online PDF link") from None
        m = _PDF_PATH.fullmatch(parts.path)
        if (
            m is None
            or m.group(1) != m.group(2)
            or parts.scheme != "https"
            or parts.hostname != _FILES_HOST
            or port is not None
            or parts.query
            or parts.fragment
        ):
            raise SourceError("forbidden_host", "not an Arabic Collections Online low-resolution PDF link")
        cap = min(max_bytes, defaults.PDF_MAX_BYTES)
        url = _lo_url(m.group(1))
        try:
            size = int(
                self._call(
                    lambda c: c.download(
                        url, dest, priority=ticket, max_bytes=cap, on_progress=self.book_progress
                    )
                )
            )
            with dest.open("rb") as f:
                head = f.read(5)
        except SourceError as e:
            if e.code != "preempted":  # a preempted download keeps its partial file for the Range resume
                dest.unlink(missing_ok=True)
            raise
        if head != _PDF_MAGIC:
            dest.unlink(missing_ok=True)
            raise SourceError("unavailable", "the download was not a PDF")
        return size

    def fetch_cover(self, url: str, *, ticket: Ticket) -> FetchedImage:
        raise SourceError("not_found", "Arabic Collections Online listings have no cover")

    def page_descriptor(self, unit_key: str, *, ticket: Ticket) -> PageDescriptor:
        raise SourceError("capability", "Arabic Collections Online is read as a PDF, not as page images")

    def fetch_page(self, unit_key: str, desc: PageDescriptor, index: int, *, ticket: Ticket) -> FetchedImage:
        raise SourceError("capability", "Arabic Collections Online is read as a PDF, not as page images")
