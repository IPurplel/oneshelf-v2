"""Faded Page (Distributed Proofreaders Canada) adapter.

Plain HTTP through the injected ``HttpClientLike``. Search is answered from the local index of ``allbooks.php``
(``/csearc2.php`` is robots-disallowed and never requested); the work, its one unit and its EPUB link come from
``showbook.php?pid=``; the EPUB is ``link.php?file=<pid>.epub``; ``latest`` is ``recentbooks.php``, the fragment the home
page's script loads as "Latest Additions". See ``docs/source-ledger/fadedpage.md``.
"""

from __future__ import annotations

import re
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
from oneshelf.sources.fadedpage.catalog_index import PID, BookRow, CatalogIndex
from oneshelf.sources.http import HttpStack

ORIGIN = "https://www.fadedpage.com"
_HOST = "www.fadedpage.com"
_RECHECK_S = 600.0
_EPUB_MAGIC = b"PK\x03\x04"
_COVER_PATH = re.compile(r"^/books/[0-9]{8}[0-9A-Za-z]{0,3}/[A-Za-z0-9._-]{1,100}\.(?:jpe?g|png|gif)$")
# The book page names a language only when it is not English.
_LANGUAGES = {
    "english": "en",
    "french": "fr",
    "german": "de",
    "spanish": "es",
    "italian": "it",
    "dutch": "nl",
    "portuguese": "pt",
}
_LISTED_LANGUAGES = frozenset({"en", "fr"})  # what a profile must read for the list to be searched


def _check_key(key: str) -> str:
    if not isinstance(key, str) or not PID.match(key):
        raise SourceError("not_found", "not a Faded Page book id")
    return key


def _page_url(pid: str) -> str:
    return f"{ORIGIN}/showbook.php?pid={pid}"


def _epub_url(pid: str) -> str:
    return f"{ORIGIN}/link.php?file={pid}.epub"


def _author(listed: str) -> str | None:
    """ "Last, First" -> "First Last"; anything with more or fewer commas is kept as listed."""
    parts = [p.strip() for p in listed.split(",")]
    if len(parts) == 2 and all(parts):
        return f"{parts[1]} {parts[0]}"
    return listed.strip() or None


def _listing(r: BookRow) -> Listing:
    return Listing(
        source_key=r.pid,
        title=r.title,
        creator=_author(r.author),
        content_type="book",
        source_url=_page_url(r.pid),
        cover_url=f"{ORIGIN}/books/{r.pid}/cover.jpg",  # where every book page has it; no request to know it
    )


def _latest_additions(doc: Any) -> list[Listing]:
    """The "Latest Additions" tables of ``recentbooks.php`` (newest posted first), covers included."""
    out: list[Listing] = []
    for table in doc.css("table.recent"):
        link = table.css_first("a[href*='showbook.php?pid=']")
        if link is None:
            continue
        pid = parse_qs(urlsplit(link.attributes.get("href") or "").query).get("pid", [""])[0]
        title = h.text(link)
        if not PID.match(pid) or not title:
            continue
        cover = h.attr_url(table.css_first("img.cover"), "src", ORIGIN + "/", (_HOST,))
        out.append(
            Listing(
                source_key=pid,
                title=title,
                creator=_author(h.text(table.css_first("a[href*='csearch.php?author=']"))),
                content_type="book",
                cover_url=FadedPageAdapter._cover(cover),
                source_url=_page_url(pid),
            )
        )
    return out


def _details(doc: Any) -> dict[str, Any]:
    """The book page's "label: value" rows (first table with ``summary=details``)."""
    table = doc.css_first("table[summary='details']")
    out: dict[str, Any] = {}
    for tr in table.css("tr") if table is not None else []:
        cells = [c for c in tr.iter() if c.tag == "td"]
        if len(cells) >= 2:
            label = h.text(cells[0])
            if label.endswith(":"):
                out.setdefault(label[:-1].strip().lower(), cells[1])
    return out


class FadedPageAdapter:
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
            defaults.FADEDPAGE_HOSTS, defaults.FADEDPAGE_CLASSES
        )
        self.info = SourceInfo(
            id="fadedpage",
            name="Faded Page",
            kinds=("book",),
            languages=("en",),
            capabilities=frozenset({"search", "work", "catalog", "book_file", "latest"}),
            homepage_url=f"{ORIGIN}/",
            attribution="Faded Page (Distributed Proofreaders Canada) — public domain in Canada",
            default_settings=defaults.SOURCE_DEFAULT_SETTINGS["fadedpage"],
            rating_scheme=None,
            book_format="epub",
        )
        self.page_size = defaults.FADEDPAGE_SEARCH_PAGE_SIZE
        self._data_dir = data_dir
        self._work_dir = work_dir
        self._http = http
        self._stack: HttpStack | None = None
        self._clock = clock
        self._mono = monotonic
        self._down: tuple[str, float] | None = None
        self._no_cover: dict[str, float] = {}  # cover URL the site answered "not found" for -> when
        self._index: CatalogIndex | None = None
        self.book_progress: Callable[[int, int | None], None] | None = None
        if http is not None:
            self.bind_http(http)

    # ---- plumbing --------------------------------------------------------------------------
    def bind_http(self, http: HttpClientLike) -> None:
        self._http = http
        path = None if self._data_dir is None else self._data_dir / "fadedpage_catalog.sqlite"
        self._index = CatalogIndex(path, http, clock=self._clock, work_dir=self._work_dir)

    def bind_stack(self, stack: HttpStack) -> None:
        self._stack = stack
        self.bind_http(stack.http)

    def configure(self, settings: Mapping[str, Any]) -> None:
        if settings:
            raise ValueError("Faded Page has no settings")

    def close(self) -> None:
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
            raise SourceError("unavailable", "Faded Page has no HTTP client bound")
        return self._index

    def _call(self, fn: Callable[[HttpClientLike], Any]) -> Any:
        """Transport failures mark the source down; while down nothing is sent until ``_RECHECK_S`` passed."""
        http = self._http
        if http is None:
            raise SourceError("unavailable", "Faded Page has no HTTP client bound")
        if self._down is not None and self._mono() - self._down[1] < _RECHECK_S:
            raise SourceError("unavailable", f"Faded Page unreachable ({self._down[0]})")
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

    # ---- search ----------------------------------------------------------------------------
    def search(
        self, query: str, page: int, *, languages: Sequence[str], content_ratings: Sequence[str] | None = None
    ) -> SearchResult:
        if languages and not _LISTED_LANGUAGES & {x.lower().split("-")[0] for x in languages}:
            return SearchResult((), None)
        q = query.strip()
        if not q:
            return SearchResult((), None)
        pid = self.resolve_url(q)
        if pid is not None:
            w = self.get_work(pid)
            return SearchResult((w,) if page <= 1 else (), None)
        idx = self._idx()
        idx.ensure()
        page = max(1, page)
        rows, more = idx.search(q, page, self.page_size)
        return SearchResult(tuple(_listing(r) for r in rows), page + 1 if more else None)

    def resolve_url(self, url: str) -> str | None:
        try:
            parts = urlsplit(url.strip())
            port = parts.port
        except ValueError:
            return None
        if parts.scheme != "https" or (parts.hostname or "").lower() != _HOST or port is not None:
            return None
        if parts.path != "/showbook.php":
            return None
        pid = parse_qs(parts.query).get("pid", [""])[0]
        return pid if PID.match(pid) else None

    # ---- work / catalogue ------------------------------------------------------------------
    def latest(self, page: int, *, ticket: Ticket | None = None) -> SearchResult:
        """One request for the recent-books fragment, which lists about thirty new books."""
        if not 1 <= page <= defaults.LATEST_MAX_PAGE:
            return SearchResult((), None)
        priority = ticket or Priority.INTERACTIVE
        body = self._call(
            lambda c: c.get_text(f"{ORIGIN}/recentbooks.php", priority=priority, accept="text/html")
        )
        items = _latest_additions(h.parse(body))
        if not items:
            raise SourceError("parse_error", "no books in Faded Page's Latest Additions")
        size = defaults.LATEST_ROW_LIMIT
        more = page < defaults.LATEST_MAX_PAGE and len(items) > page * size
        return SearchResult(tuple(items[(page - 1) * size : page * size]), page + 1 if more else None)

    def _book(self, pid: str, ticket: Ticket | Priority) -> tuple[Any, str]:
        """The parsed book page and its title; a page without a title is an unknown id."""
        url = _page_url(pid)
        doc = h.parse(self._call(lambda c: c.get_text(url, priority=ticket, accept="text/html")))
        title = h.text(doc.css_first("h1.title"))
        if not title:
            raise SourceError("not_found", "no such Faded Page book")
        return doc, title

    def get_work(self, source_key: str) -> WorkMeta:
        pid = _check_key(source_key)
        doc, title = self._book(pid, Priority.INTERACTIVE)
        rows = _details(doc)
        url = _page_url(pid)
        authors: list[str] = []
        if (cell := rows.get("author")) is not None:
            authors = [a for x in cell.css("a[href*='csearch.php?author=']") if (a := _author(h.text(x)))]
        language = h.text(rows.get("language")).lower() or "english"
        code = _LANGUAGES.get(language)
        description = None
        if (cell := rows.get("description")) is not None:
            paragraphs = []
            for p in cell.css("p"):
                for note in p.css("span.suggest"):
                    note.decompose()
                paragraphs.append(h.text(p))
            description = " ".join(t for t in paragraphs if t) or None
        return WorkMeta(
            source_key=pid,
            title=title,
            creator=", ".join(authors) or None,
            description=description,
            content_type="book",
            original_language=code,
            languages=(code,) if code else (),
            cover_url=self._cover(h.attr_url(doc.css_first("img[alt='Cover Image']"), "src", url, (_HOST,))),
            source_url=url,
        )

    @staticmethod
    def _cover(url: str | None) -> str | None:
        if url is None or not _COVER_PATH.match(urlsplit(url).path) or urlsplit(url).query:
            return None
        return url

    @staticmethod
    def _has_epub(doc: Any, pid: str) -> bool:
        base = _page_url(pid)
        return any(
            h.attr_url(a, "href", base, (_HOST,)) == _epub_url(pid) for a in doc.css("a[href*='link.php']")
        )

    def list_units(
        self,
        source_key: str,
        language: str,
        *,
        ticket: Ticket | None = None,
        progress: Callable[[Sequence[UnitMeta]], bool] | None = None,
    ) -> CatalogResult:
        pid = _check_key(source_key)
        doc, title = self._book(pid, ticket or Priority.INTERACTIVE)
        available = self._has_epub(doc, pid)
        unit = UnitMeta(
            source_key=pid,
            title=title,
            unit_type="one_shot",
            availability="available" if available else "external",
            external_url=None if available else _page_url(pid),
        )
        if progress is not None:
            progress((unit,))
        return CatalogResult((unit,), complete=True)

    # ---- book file -------------------------------------------------------------------------
    def book_file(self, unit_key: str, *, ticket: Ticket | None = None) -> FileRef:
        pid = _check_key(unit_key)
        doc, _ = self._book(pid, ticket or Priority.INTERACTIVE)
        if not self._has_epub(doc, pid):
            raise SourceError("capability", "no EPUB link on this book page")
        return FileRef(url=_epub_url(pid), format="epub")

    def fetch_book(self, ref: FileRef, dest: Path, *, max_bytes: int, ticket: Ticket) -> int:
        if ref.format != "epub":
            raise SourceError("capability", "Faded Page books are read as EPUB")
        pid = ref.url.removeprefix(f"{ORIGIN}/link.php?file=").removesuffix(".epub")
        if not PID.match(pid) or ref.url != _epub_url(pid):
            raise SourceError("forbidden_host", "file is not a Faded Page EPUB download")
        cap = min(max_bytes, defaults.BOOK_MAX_BYTES)
        try:
            size = int(
                self._call(
                    lambda c: c.download(
                        ref.url, dest, priority=ticket, max_bytes=cap, on_progress=self.book_progress
                    )
                )
            )
            with dest.open("rb") as f:
                head = f.read(4)
        except SourceError as e:
            if e.code != "preempted":  # the download engine resumes the partial file
                dest.unlink(missing_ok=True)
            raise
        if head != _EPUB_MAGIC:
            dest.unlink(missing_ok=True)
            raise SourceError("unavailable", "the download was not an EPUB")
        return size

    def fetch_cover(self, url: str, *, ticket: Ticket) -> FetchedImage:
        clean = self._cover(h.clean_url(url, ORIGIN + "/", (_HOST,)))
        if clean is None:
            raise SourceError("forbidden_host", "cover is not a Faded Page book cover")
        # search results assume every book has a cover.jpg; do not ask again on each view for one that has none
        missed = self._no_cover.get(clean)
        if missed is not None and self._mono() - missed < defaults.FADEDPAGE_COVER_MISSING_TTL_S:
            raise SourceError("not_found", "this book has no cover")
        try:
            res = self._call(
                lambda c: c.get_bytes(clean, priority=ticket, max_bytes=defaults.COVER_MAX_BYTES)
            )
        except SourceError as e:
            if e.code == "not_found":
                self._no_cover[clean] = self._mono()
                while len(self._no_cover) > defaults.FADEDPAGE_COVER_MISSING_MAX:
                    self._no_cover.pop(next(iter(self._no_cover)), None)
            raise
        return FetchedImage(res.data, res.media_type)

    # ---- not supported ---------------------------------------------------------------------
    def page_descriptor(self, unit_key: str, *, ticket: Ticket) -> PageDescriptor:
        raise SourceError("capability", "Faded Page is read as an EPUB, not as page images")

    def fetch_page(self, unit_key: str, desc: PageDescriptor, index: int, *, ticket: Ticket) -> FetchedImage:
        raise SourceError("capability", "Faded Page is read as an EPUB, not as page images")
