"""Safahat / Hindawi (صفحات · مؤسسة هنداوي): Arabic books, one EPUB per book.

Plain HTTP through the injected ``HttpClientLike``; no sign-in, no cookie, no browser (P-10). The book page links
its files directly, but since 2026-12 it also asks the visitor to sign in to download. Owner decision O-13: the
EPUB is read inside OneShelf only if a plain GET with no cookie or account returns it, which the lead records
after the home-server check V-3 by flipping ``defaults.SAFAHAT_BOOK_FILES_ENABLED``. Until then (and whenever a
download answers with anything other than an EPUB) the unit is ``external``: "open on Safahat".
Source HTML is untrusted data (API-SEC-008): parsed, never executed; every URL is host- and path-checked.
"""

from __future__ import annotations

import re
import time
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any, Literal
from urllib.parse import quote, urlsplit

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

ORIGIN = "https://www.safahat.org"
_SITE_HOSTS = ("www.safahat.org", "safahat.org", "www.hindawi.org", "hindawi.org")
_FILE_HOST = "downloads.hindawi.org"
_HTML = "text/html"
_RECHECK_S = 600.0  # a source marked down is retried by the next real request after this long
_ID = re.compile(r"[0-9]{1,20}")
_BOOK_HREF = re.compile(r"^(?:https://[^/]+)?/books/([0-9]{1,20})/?$")
_BOOK_PATH = re.compile(r"^/books/([0-9]{1,20})/?$")
_COVER_PATH = re.compile(r"^/covers/[A-Za-z0-9_/.-]+\.(?:jpe?g|png|webp)$", re.IGNORECASE)
_EPUB_PATH = re.compile(r"^/books/([0-9]{1,20})\.epub$")
_INVISIBLE = re.compile("[\u200b-\u200f\u202a-\u202e\u2066-\u2069\ufeff]")
_SEP = "، "
_MAX_REMEMBERED = (
    512  # per-adapter memory is bounded like WEBTOON (phase-2 LATER 3); the oldest entry is dropped
)


def _clean(s: str) -> str:
    """Display text: bidi/zero-width marks removed, whitespace collapsed (Arabic letters are left untouched)."""
    return re.sub(r"\s+", " ", _INVISIBLE.sub("", s)).strip()


def _check_id(key: str) -> str:
    if not isinstance(key, str) or not _ID.fullmatch(key):
        raise SourceError("not_found", "not a Safahat book id")
    return key


def _book_url(book_id: str) -> str:
    return f"{ORIGIN}/books/{book_id}/"


def _cover_url(book_id: str) -> str:
    return f"https://{_FILE_HOST}/covers/304x406/{book_id}.jpg"


def _node_text(node: Any) -> str:
    return _clean(h.text(node))


class SafahatAdapter:
    def __init__(
        self,
        http: HttpClientLike | None = None,
        *,
        book_files: bool | None = None,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        """``book_files`` overrides ``defaults.SAFAHAT_BOOK_FILES_ENABLED`` (tests)."""
        self._book_files = defaults.SAFAHAT_BOOK_FILES_ENABLED if book_files is None else book_files
        self.host_classes: tuple[HostClass, ...] = h.build_host_classes(
            defaults.SAFAHAT_HOSTS, defaults.SAFAHAT_CLASSES
        )
        caps: set[Any] = {"search", "work", "catalog"}
        if self._book_files:
            caps.add("book_file")
        self.info = SourceInfo(
            id="safahat",
            name="صفحات · Safahat (هنداوي)",
            kinds=("book",),
            languages=("ar",),
            capabilities=frozenset(caps),
            homepage_url=f"{ORIGIN}/",
            attribution="مؤسسة هنداوي",
            default_settings=defaults.SOURCE_DEFAULT_SETTINGS["safahat"],
            rating_scheme=None,
            book_format="epub",
        )
        self._http = http
        self._clock = clock
        self._down: tuple[str, float] | None = None
        self._no_file: dict[str, None] = {}  # book ids whose file was not an EPUB; oldest dropped
        self._ref_book: dict[str, str] = {}  # file URL -> book id; oldest dropped
        self.book_progress: Callable[[int, int | None], None] | None = None

    # ---- plumbing --------------------------------------------------------------------------
    def bind_http(self, http: HttpClientLike) -> None:
        self._http = http

    _stack: HttpStack | None = None

    def bind_stack(self, stack: HttpStack) -> None:
        self._stack = stack
        self._http = stack.http

    def close(self) -> None:
        if self._stack is not None:
            self._stack.close()
            self._stack = None

    def configure(self, settings: Mapping[str, Any]) -> None:
        if settings:
            raise ValueError("Safahat has no settings")

    def status(self) -> tuple[Literal["ok", "unavailable"], str | None]:
        if self._http is None:
            return ("unavailable", "no HTTP client bound")
        if self._down is not None:
            return ("unavailable", self._down[0])
        return ("ok", None)

    def _call(self, fn: Callable[[HttpClientLike], Any]) -> Any:
        """Transport failures mark the source down (O-7); while down nothing is sent until ``_RECHECK_S``."""
        http = self._http
        if http is None:
            raise SourceError("unavailable", "Safahat has no HTTP client bound")
        if self._down is not None and self._clock() - self._down[1] < _RECHECK_S:
            raise SourceError("unavailable", f"Safahat unreachable ({self._down[0]})")
        try:
            result = fn(http)
        except SourceError as e:
            err = http.last_transport_error()
            if err in ("tls", "connect"):
                self._down = (err, self._clock())
            elif e.code == "unavailable" and e.detail in ("HTTP 401", "HTTP 403"):
                self._down = (
                    "refused",
                    self._clock(),
                )  # the site refuses us (live 2026-12-23: 403 on search)
            raise
        self._down = None
        return result

    def _page(self, url: str, ticket: Ticket | Priority) -> Any:
        return h.parse(self._call(lambda c: c.get_text(url, priority=ticket, accept=_HTML)))

    # ---- search ----------------------------------------------------------------------------
    def search(
        self, query: str, page: int, *, languages: Sequence[str], content_ratings: Sequence[str] | None = None
    ) -> SearchResult:
        q = query.strip()
        if not q or page > 1:  # the results are one page (no pager found; V-3 re-checks)
            return SearchResult((), None)
        url = f"{ORIGIN}/search/keyword/{quote(q, safe='')}/"
        doc = self._page(url, Priority.INTERACTIVE)
        items: list[Listing] = []
        seen: set[str] = set()
        for li in doc.css(".searchResults ul.list li"):
            book_id, title = None, ""
            for a in li.css("a[href]"):
                m = _BOOK_HREF.match((a.attributes.get("href") or "").strip())
                if m:
                    book_id, title = m.group(1), _node_text(a)
                    break
            if book_id is None or not title or book_id in seen:
                continue
            seen.add(book_id)
            names = [n for n in (_node_text(a) for a in li.css("a[href*='/contributors/']")) if n]
            items.append(
                Listing(
                    source_key=book_id,
                    title=title,
                    creator=_SEP.join(dict.fromkeys(names)) or None,
                    content_type="book",
                    languages=("ar",),
                    cover_url=_cover_url(book_id),
                    source_url=_book_url(book_id),
                )
            )
        return SearchResult(tuple(items), None)

    def latest(self, page: int, *, ticket: Ticket | None = None) -> SearchResult:
        raise SourceError("capability", "this source has no latest list")

    def resolve_url(self, url: str) -> str | None:
        try:
            parts = urlsplit(url.strip())
            port = parts.port
        except ValueError:
            return None
        if parts.scheme != "https" or (parts.hostname or "").lower() not in _SITE_HOSTS or port is not None:
            return None
        if parts.username or parts.password:
            return None
        m = _BOOK_PATH.match(parts.path)
        return m.group(1) if m else None

    # ---- work ------------------------------------------------------------------------------
    @staticmethod
    def _title(doc: Any) -> str:
        return _node_text(doc.css_first("article.book .details h2"))

    def get_work(self, source_key: str) -> WorkMeta:
        book_id = _check_id(source_key)
        url = _book_url(book_id)
        doc = self._page(url, Priority.INTERACTIVE)
        title = self._title(doc)
        if not title:
            raise SourceError("parse_error", "Safahat page has no title")
        names = [n for n in (_node_text(a) for a in doc.css("article.book .details .author a")) if n]
        cover = h.clean_url(h.og(doc, "og:image") or "", url, (_FILE_HOST,))
        if cover is not None and not _COVER_PATH.match(urlsplit(cover).path):
            cover = None  # an SVG cover never passes core.imagecheck
        paragraphs = [p for p in (_node_text(p) for p in doc.css("article.book .details .content p")) if p]
        return WorkMeta(
            source_key=book_id,
            title=title,
            creator=_SEP.join(dict.fromkeys(names)) or None,
            description="\n\n".join(paragraphs) or None,
            content_type="book",
            original_language="ar",
            languages=("ar",),
            cover_url=cover,
            source_url=url,
        )

    # ---- catalogue / file ------------------------------------------------------------------
    @staticmethod
    def _epub_link(doc: Any, base: str, book_id: str) -> str | None:
        """The page's own link to this book's ``.epub`` on the file host, else None (PDF and KFX are ignored)."""
        for a in doc.css("a[href]"):
            href = h.attr_url(a, "href", base, (_FILE_HOST,))
            if href is None:
                continue
            m = _EPUB_PATH.match(urlsplit(href).path)
            if m and m.group(1) == book_id:
                return href
        return None

    def list_units(
        self,
        source_key: str,
        language: str,
        *,
        ticket: Ticket | None = None,
        progress: Callable[[Sequence[UnitMeta]], bool] | None = None,
    ) -> CatalogResult:
        book_id = _check_id(source_key)
        self._no_file.pop(book_id, None)  # a catalogue refresh re-checks the page
        url = _book_url(book_id)
        doc = self._page(url, ticket or Priority.INTERACTIVE)
        link = self._epub_link(doc, url, book_id) if self._book_files else None
        unit = UnitMeta(
            source_key=book_id,
            title=self._title(doc) or None,
            unit_type="one_shot",
            availability="available" if link else "external",
            external_url=None if link else url,
        )
        if progress is not None:
            progress((unit,))
        return CatalogResult((unit,), complete=True)

    def _remember_ref(self, link: str, book_id: str) -> None:
        self._ref_book.pop(link, None)
        if len(self._ref_book) >= _MAX_REMEMBERED:
            self._ref_book.pop(next(iter(self._ref_book)))
        self._ref_book[link] = book_id

    def _remember_no_file(self, book_id: str) -> None:
        self._no_file.pop(book_id, None)
        if len(self._no_file) >= _MAX_REMEMBERED:
            self._no_file.pop(next(iter(self._no_file)))
        self._no_file[book_id] = None

    def book_file(self, unit_key: str, *, ticket: Ticket | None = None) -> FileRef:
        if not self._book_files:
            raise SourceError("capability", "Safahat book files are not enabled")
        book_id = _check_id(unit_key)
        if book_id in self._no_file:
            raise SourceError("capability", "this book's file was not an EPUB")
        url = _book_url(book_id)
        link = self._epub_link(self._page(url, ticket or Priority.INTERACTIVE), url, book_id)
        if link is None:
            raise SourceError("capability", "no EPUB link on this book page")
        self._remember_ref(link, book_id)
        return FileRef(url=link, format="epub")

    def fetch_book(self, ref: FileRef, dest: Path, *, max_bytes: int, ticket: Ticket) -> int:
        if not self._book_files:
            raise SourceError("capability", "Safahat book files are not enabled")
        url = h.clean_url(ref.url, ORIGIN + "/", (_FILE_HOST,))
        if url is None or not _EPUB_PATH.match(urlsplit(url).path):
            raise SourceError("forbidden_host", "file is not a Safahat EPUB")
        cap = min(max_bytes, defaults.BOOK_MAX_BYTES)
        try:
            size = int(
                self._call(
                    lambda c: c.download(
                        url, dest, priority=ticket, max_bytes=cap, on_progress=self.book_progress
                    )
                )
            )
            with dest.open("rb") as f:
                head = f.read(2)
        except SourceError:
            dest.unlink(missing_ok=True)
            raise
        if head != b"PK":  # a sign-in or error page: nothing stored, never retried with other headers
            dest.unlink(missing_ok=True)
            book = self._ref_book.get(ref.url)
            if book is not None:
                self._remember_no_file(book)
            raise SourceError("unavailable", "not an EPUB")
        return size

    def fetch_cover(self, url: str, *, ticket: Ticket) -> FetchedImage:
        clean = h.clean_url(url, ORIGIN + "/", (_FILE_HOST,))
        if clean is None or not _COVER_PATH.match(urlsplit(clean).path):
            raise SourceError("forbidden_host", "cover is not a raster image on the Safahat cover path")
        res = self._call(lambda c: c.get_bytes(clean, priority=ticket, max_bytes=defaults.COVER_MAX_BYTES))
        return FetchedImage(res.data, res.media_type)

    # ---- not supported ---------------------------------------------------------------------
    def page_descriptor(self, unit_key: str, *, ticket: Ticket) -> PageDescriptor:
        raise SourceError("capability", "Safahat is read as an EPUB file, not as page images")

    def fetch_page(self, unit_key: str, desc: PageDescriptor, index: int, *, ticket: Ticket) -> FetchedImage:
        raise SourceError("capability", "Safahat is read as an EPUB file, not as page images")
