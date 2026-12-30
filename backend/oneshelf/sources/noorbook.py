"""Noor Book (نور بوك) adapter: search, book pages, and (only if a public PDF link is reachable) the PDF.

Plain HTTP through the injected ``HttpClientLike``; no impersonation, no browser, no tokens (P-10). v1's
reader flow (Playwright, csrf/crypto tokens, session-bound SVG pages) is deliberately not ported.
Rights (v1 rights.yaml): ``free_to_read``, ``local_copy: reader_cache_only``, so a PDF only ever lives in the
evictable ``books`` cache and Noor Book is excluded from permanent downloads (phase 3).
"""

from __future__ import annotations

import re
import time
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any, Literal
from urllib.parse import parse_qs, quote, unquote, urlsplit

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

ORIGIN = "https://www.noor-book.com"
_HOST = "www.noor-book.com"
_SEARCH = f"{ORIGIN}/?search_for="
_HTML = "text/html"
_MAX_SEARCH_PAGE = 50
_RECHECK_S = 600.0  # a source marked down is retried by the next real request after this long
_BOOK_PATH = re.compile(r"^/(?:en/ebook-|كتاب-)[^/\\?#%\x00-\x20]+-pdf(?:-[0-9]{1,12})?$")
_PDF_PATH = re.compile(r"\.pdf$", re.IGNORECASE)


def _book_url(path: str) -> str:
    return ORIGIN + quote(path, safe="/-")


def _check_path(path: str) -> str:
    if not isinstance(path, str) or len(path) > 2000 or not _BOOK_PATH.match(path):
        raise SourceError("not_found", "not a Noor Book page path")
    return path


class NoorBookAdapter:
    def __init__(
        self,
        http: HttpClientLike | None = None,
        *,
        file_hosts: Sequence[str] = (),
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        """``file_hosts`` is the PDF host found on the home server (O-10); empty = the book is only linked."""
        self._file_hosts = tuple(file_hosts)
        self._hosts = defaults.NOORBOOK_HOSTS + self._file_hosts
        classes = {k: v for k, v in defaults.NOORBOOK_CLASSES.items() if k != "files"}
        built = list(h.build_host_classes(defaults.NOORBOOK_HOSTS, classes))
        if self._file_hosts:
            built.extend(
                h.build_host_classes(self._file_hosts, {"files": defaults.NOORBOOK_CLASSES["files"]})
            )
        self.host_classes: tuple[HostClass, ...] = tuple(built)
        caps = {"search", "work", "catalog"} | ({"book_file"} if self._file_hosts else set())
        self.info = SourceInfo(
            id="noorbook",
            name="نور بوك · Noor Book",
            kinds=("book",),
            languages=None,
            capabilities=frozenset(caps),  # type: ignore[arg-type]
            homepage_url=f"{ORIGIN}/",
            search_url=_SEARCH,
            attribution="Noor Book",
            default_settings=defaults.SOURCE_DEFAULT_SETTINGS["noorbook"],
            rating_scheme=None,
            book_format="pdf",
        )
        self._http = http
        self._stack: HttpStack | None = None
        self._clock = clock
        self._down: tuple[str, float] | None = None
        self._no_pdf: set[str] = set()
        self._ref_book: dict[str, str] = {}
        self.book_progress: Callable[[int, int | None], None] | None = None

    def bind_http(self, http: HttpClientLike) -> None:
        self._http = http

    # ---- plumbing --------------------------------------------------------------------------
    def configure(self, settings: Mapping[str, Any]) -> None:
        if settings:
            raise ValueError("Noor Book has no settings")

    def bind_stack(self, stack: HttpStack) -> None:
        """Bind a registry-built stack and own its connection pool (released by ``close``)."""
        self._stack = stack
        self._http = stack.http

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
        """Every request goes through here: transport failures mark the source down (O-7), and while it is down
        nothing is sent until ``_RECHECK_S`` has passed."""
        http = self._http
        if http is None:
            raise SourceError("unavailable", "Noor Book has no HTTP client bound")
        if self._down is not None and self._clock() - self._down[1] < _RECHECK_S:
            raise SourceError("unavailable", f"Noor Book unreachable ({self._down[0]})")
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

    # ---- search ----------------------------------------------------------------------------
    def search(
        self, query: str, page: int, *, languages: Sequence[str], content_ratings: Sequence[str] | None = None
    ) -> SearchResult:
        q = query.strip()
        if not q:
            return SearchResult((), None)
        page = max(1, page)
        url = f"{_SEARCH}{quote(q)}" + ("" if page == 1 else f"&page={page}")
        doc = self._page(url, Priority.INTERACTIVE)
        items: list[Listing] = []
        seen: set[str] = set()
        for card in doc.css("div.book-restult"):
            href = h.attr_url(card.css_first("a.img-a"), "href", url, (_HOST,))
            title = h.text(card.css_first("h3[itemprop='name']"))
            if not href or not title:
                continue
            path = unquote(urlsplit(href).path)
            if not _BOOK_PATH.match(path) or path in seen:
                continue  # e.g. /book/review/… = withdrawn for copyright, nothing to open
            seen.add(path)
            author = h.text(card.css_first("[itemprop='author'] [itemprop='name']"))
            items.append(
                Listing(
                    source_key=path,
                    title=title,
                    creator=author or None,
                    content_type="book",
                    languages=("ar",),  # "/en/" is the site's interface language, not the book's
                    cover_url=h.attr_url(card.css_first("img[itemprop='image']"), "src", url, (_HOST,)),
                    source_url=_book_url(path),
                )
            )
        return SearchResult(tuple(items), self._next_page(doc, url, page))

    @staticmethod
    def _next_page(doc: Any, base: str, page: int) -> int | None:
        if page >= _MAX_SEARCH_PAGE:
            return None
        for link in doc.css("a[rel='next'], link[rel='next'], a.next"):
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
        if parts.scheme != "https" or (parts.hostname or "").lower() != _HOST or port is not None:
            return None
        path = unquote(parts.path)
        return path if _BOOK_PATH.match(path) else None

    # ---- work ------------------------------------------------------------------------------
    @staticmethod
    def _lang(value: Any) -> str | None:
        return (
            value
            if isinstance(value, str) and re.fullmatch(r"[a-z]{2,3}(?:-[A-Za-z0-9]{2,8})*", value)
            else None
        )

    def latest(self, page: int, *, ticket: Ticket | None = None) -> SearchResult:
        raise SourceError("capability", "this source has no latest list")

    def get_work(self, source_key: str) -> WorkMeta:
        path = _check_path(source_key)
        url = _book_url(path)
        doc = self._page(url, Priority.INTERACTIVE)
        ld = h.json_ld(doc, "Book") or {}
        title = ld.get("name") if isinstance(ld.get("name"), str) else None
        title = (title or "").strip() or h.og(doc, "og:title")
        if not title:
            raise SourceError("parse_error", "Noor Book page has no title")
        author = ld.get("author")
        if isinstance(author, list) and author:
            author = author[0]
        creator = author.get("name") if isinstance(author, dict) else None
        lang = self._lang(ld.get("inLanguage"))
        image = ld.get("image") if isinstance(ld.get("image"), str) else None
        cover = h.clean_url(image or h.og(doc, "og:image") or "", url, (_HOST,))
        desc = ld.get("description") if isinstance(ld.get("description"), str) else None
        description = (
            (desc or "").strip()
            or h.text(doc.css_first("[itemprop='description']"))
            or h.og(doc, "og:description")
        )
        return WorkMeta(
            source_key=path,
            title=title,
            creator=creator.strip() if isinstance(creator, str) and creator.strip() else None,
            description=description or None,
            content_type="book",
            original_language=lang,
            languages=(lang,) if lang else (),
            cover_url=cover,
            source_url=url,
        )

    # ---- catalogue / file ------------------------------------------------------------------
    def _download_link(self, doc: Any, base: str) -> str | None:
        """First link on the page to a ``.pdf`` on a configured file host (provisional until O-10 is recorded)."""
        if not self._file_hosts:
            return None
        for a in doc.css("a[href]"):
            href = h.attr_url(a, "href", base, self._file_hosts)
            if href and _PDF_PATH.search(urlsplit(href).path):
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
        path = _check_path(source_key)
        self._no_pdf.discard(path)  # a catalogue refresh re-checks the page
        url = _book_url(path)
        doc = self._page(url, ticket or Priority.INTERACTIVE)
        link = self._download_link(doc, url)
        ld = h.json_ld(doc, "Book") or {}
        name = ld.get("name") if isinstance(ld.get("name"), str) else None
        unit = UnitMeta(
            source_key=path,
            title=(name or h.og(doc, "og:title") or "").strip() or None,
            unit_type="one_shot",
            availability="available" if link else "external",
            external_url=None if link else url,
        )
        if progress is not None:
            progress((unit,))
        return CatalogResult((unit,), complete=True)

    def book_file(self, unit_key: str, *, ticket: Ticket | None = None) -> FileRef:
        if not self._file_hosts:
            raise SourceError("capability", "Noor Book has no reachable PDF host")
        path = _check_path(unit_key)
        if path in self._no_pdf:
            raise SourceError("capability", "this book's file was not a PDF")
        url = _book_url(path)
        link = self._download_link(self._page(url, ticket or Priority.INTERACTIVE), url)
        if link is None:
            raise SourceError("capability", "no PDF link on this book page")
        self._ref_book[link] = path
        return FileRef(url=link, format="pdf")

    def fetch_book(self, ref: FileRef, dest: Path, *, max_bytes: int, ticket: Ticket) -> int:
        if not self._file_hosts:
            raise SourceError("capability", "Noor Book has no reachable PDF host")
        url = h.clean_url(ref.url, ORIGIN + "/", self._file_hosts)
        if url is None:
            raise SourceError("forbidden_host", "file is not on a configured Noor Book file host")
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
        if head != b"%PDF-":
            dest.unlink(missing_ok=True)
            book = self._ref_book.get(ref.url)
            if book is not None:
                self._no_pdf.add(book)
            raise SourceError("unavailable", "not a PDF")
        return size

    def fetch_cover(self, url: str, *, ticket: Ticket) -> FetchedImage:
        clean = h.clean_url(url, ORIGIN + "/", (_HOST,))
        if clean is None:
            raise SourceError("forbidden_host", "cover is not on a Noor Book host")
        res = self._call(lambda c: c.get_bytes(clean, priority=ticket, max_bytes=defaults.COVER_MAX_BYTES))
        return FetchedImage(res.data, res.media_type)

    # ---- not supported ---------------------------------------------------------------------
    def page_descriptor(self, unit_key: str, *, ticket: Ticket) -> PageDescriptor:
        raise SourceError("capability", "Noor Book is read as a PDF file, not as page images")

    def fetch_page(self, unit_key: str, desc: PageDescriptor, index: int, *, ticket: Ticket) -> FetchedImage:
        raise SourceError("capability", "Noor Book is read as a PDF file, not as page images")
