"""Siyavula open textbooks (South Africa; mathematics and the sciences, grades 4-12): PDF, CC BY-ND.

Plain HTTP through the injected ``HttpClientLike`` (egress policy, robots gate and governor sit below it). One
page, ``/read``, lists every book with its download links and the licence of each link; it is parsed as data, kept
in memory for ``SIYAVULA_CATALOG_TTL_S`` and searched there. A work is one PDF (grade, part, learner or teacher,
language). Only links labelled CC BY or CC BY-ND in the four open folders are listed, so the closed-copyright
Information Technology and Computer Applications Technology books never are. The PDF is offered unaltered (ND)
and read through the server-side PDF renderer. Ledger: ``docs/source-ledger/siyavula.md``.
"""

from __future__ import annotations

import re
import threading
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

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

ORIGIN = "https://www.siyavula.com"
CATALOG_URL = f"{ORIGIN}/read"
_PAGE_SIZE = 20
_MAX_SEARCH_PAGE = 500
_RECHECK_S = 600.0
_LANGUAGES = {"english": "en", "afrikaans": "af"}
_LANGUAGE_NAMES = {"en": "english", "af": "afrikaans"}
_PDF_PATH = re.compile(r"/downloads/books/(?:maths|maths-lit|science|life-science)/[A-Za-z0-9_-]+\.pdf")
_COVER_PATH = re.compile(r"/static/common/files/books/[A-Za-z0-9_-]+\.jpg")
_LABEL = re.compile(r"PDF \((CC-BY(?:-ND)?)\)$")
_PART = re.compile(r"/Gr\d+_?([AB])_")
_KEY = re.compile(r"[a-z0-9-]{1,120}")
_PDF_MAGIC = b"%PDF-"


@dataclass(frozen=True)
class _Book:
    key: str
    title: str
    language: str
    teacher: bool
    description: str
    pdf_url: str
    cover: str | None
    words: str  # what a search matches


def _url(value: str, path: re.Pattern[str]) -> str | None:
    """``value`` (a path on the site, or an absolute URL of it) when its path is one ``path`` allows."""
    tail = value.removeprefix(ORIGIN)
    return f"{ORIGIN}{tail}" if path.fullmatch(tail) else None


def _parse(page: str) -> dict[str, _Book]:
    books: list[_Book] = []
    for block in h.parse(page).css("li.sv-book"):
        image = block.css_first("figure img")
        name = (image.attributes.get("alt") or "").strip() if image is not None else ""
        if image is None or not name:
            continue
        cover = _url(image.attributes.get("src") or "", _COVER_PATH)
        for kind, teacher in (("textbook", False), ("guide", True)):
            for group in block.css(f"li.sv-book__option--{kind} li.sv-book__language"):
                language = _LANGUAGES.get(h.text(group.css_first(".sv-book__language-title")).casefold())
                if language is None:
                    continue
                for link in group.css("a[href]"):
                    licence = _LABEL.search(h.text(link))
                    url = _url(link.attributes.get("href") or "", _PDF_PATH)
                    if licence is not None and url is not None:
                        books.append(_book(name, url, licence.group(1), language, teacher, cover))
    books.sort(key=lambda b: (_grade(b.title), b.teacher, b.title))
    return {b.key: b for b in books}


def _grade(title: str) -> int:
    m = re.search(r"Grade (\d+)", title)
    return int(m.group(1)) if m else 0


def _book(name: str, url: str, licence: str, language: str, teacher: bool, cover: str | None) -> _Book:
    part = m.group(1) if (m := _PART.search(url)) else ""
    title = name + part
    role = "teacher" if teacher else "learner"
    key = "-".join([*re.findall(r"[a-z0-9]+", title.casefold()), role, language])
    extras = (["Teacher's guide"] if teacher else []) + (["Afrikaans"] if language == "af" else [])
    if extras:
        title = f"{title} ({', '.join(extras)})"
    label = licence.replace("CC-", "CC ")
    about = "Teacher's guide" if teacher else "Learner's textbook"
    return _Book(
        key=key,
        title=title,
        language=language,
        teacher=teacher,
        description=f"{label} · Siyavula · {about}, South African school curriculum (CAPS)",
        pdf_url=url,
        cover=cover,
        words=f"{title} {role} {_LANGUAGE_NAMES[language]}".casefold(),
    )


def _matches(word: str, words: str) -> bool:
    """A number is a whole grade ("1" is not grade 10; "7" is also 7A and 7B), anything else a substring."""
    if word.isdigit():
        return re.search(rf"\b{word}[ab]?\b", words) is not None
    if word == "maths":  # the everyday word there; the titles say "Mathematics" or "Mathematical Literacy"
        word = "math"
    return word in words


def _listing(b: _Book) -> Listing:
    return Listing(
        source_key=b.key,
        title=b.title,
        description=b.description,
        creator="Siyavula",
        content_type="book",
        original_language=b.language,
        languages=(b.language,),
        cover_url=b.cover,
        source_url=CATALOG_URL,
    )


class SiyavulaAdapter:
    def __init__(
        self, http: HttpClientLike | None = None, *, clock: Callable[[], float] = time.monotonic
    ) -> None:
        self.host_classes: tuple[HostClass, ...] = h.build_host_classes(
            defaults.SIYAVULA_HOSTS, defaults.SIYAVULA_CLASSES
        )
        self.info = SourceInfo(
            id="siyavula",
            name="Siyavula",
            kinds=("book",),
            languages=("en", "af"),
            capabilities=frozenset({"search", "work", "catalog", "book_file"}),
            homepage_url=CATALOG_URL,
            attribution="Siyavula open textbooks — Creative Commons licence per book",
            default_settings=defaults.SOURCE_DEFAULT_SETTINGS["siyavula"],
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
            raise ValueError("Siyavula has no settings")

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
            raise SourceError("unavailable", "Siyavula has no HTTP client bound")
        if self._down is not None and self._clock() - self._down[1] < _RECHECK_S:
            raise SourceError("unavailable", f"Siyavula unreachable ({self._down[0]})")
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
    def _catalog(self, ticket: Ticket | Priority) -> dict[str, _Book]:
        """Single-flight: one request however many readers ask. While a refresh runs, and after one that failed,
        the old copy serves."""
        if not self._lock.acquire(blocking=not self._books):
            return self._books
        try:
            ttl = defaults.SIYAVULA_CATALOG_TTL_S
            if self._loaded_at is not None and self._clock() - self._loaded_at <= ttl:
                return self._books
            try:
                page = self._call(lambda c: c.get_text(CATALOG_URL, priority=ticket, accept="text/html"))
                fresh = _parse(page)
                if not fresh:
                    raise SourceError("parse_error", "the Siyavula page lists no open book")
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
            raise SourceError("not_found", "not a Siyavula book key")
        book = self._catalog(ticket).get(key)
        if book is None:
            raise SourceError("not_found", "no such Siyavula book")
        return book

    # ---- search / work ---------------------------------------------------------------------
    def search(
        self, query: str, page: int, *, languages: Sequence[str], content_ratings: Sequence[str] | None = None
    ) -> SearchResult:
        words = query.casefold().split()
        wanted = {x.lower().split("-")[0] for x in languages}
        offered = wanted & set(_LANGUAGE_NAMES) if wanted else set(_LANGUAGE_NAMES)
        if not words or not offered or not 1 <= page <= _MAX_SEARCH_PAGE:
            return SearchResult((), None)
        hits = [
            b
            for b in self._catalog(Priority.INTERACTIVE).values()
            if b.language in offered and all(_matches(w, b.words) for w in words)
        ]
        start = (page - 1) * _PAGE_SIZE
        more = len(hits) > start + _PAGE_SIZE
        return SearchResult(
            tuple(_listing(b) for b in hits[start : start + _PAGE_SIZE]), page + 1 if more else None
        )

    def resolve_url(self, url: str) -> str | None:
        return None  # the site has no page per book

    def latest(self, page: int, *, ticket: Ticket | None = None) -> SearchResult:
        raise SourceError("capability", "Siyavula has no latest list")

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

    # ---- the PDF and the cover -------------------------------------------------------------
    def book_file(self, unit_key: str, *, ticket: Ticket | None = None) -> FileRef:
        b = self._book(unit_key, ticket or Priority.INTERACTIVE)
        return FileRef(url=b.pdf_url, format="pdf")

    def fetch_book(self, ref: FileRef, dest: Path, *, max_bytes: int, ticket: Ticket) -> int:
        if ref.format != "pdf":
            raise SourceError("capability", "Siyavula is read as PDF")
        url = _url(ref.url, _PDF_PATH)
        if url is None:
            raise SourceError("forbidden_host", "not a Siyavula PDF link")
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
        clean = _url(url, _COVER_PATH)
        if clean is None:
            raise SourceError("forbidden_host", "not a Siyavula cover")
        res = self._call(lambda c: c.get_bytes(clean, priority=ticket, max_bytes=defaults.COVER_MAX_BYTES))
        return FetchedImage(*pad_to_shelf_shape(res.data, res.media_type))

    # ---- not supported ---------------------------------------------------------------------
    def page_descriptor(self, unit_key: str, *, ticket: Ticket) -> PageDescriptor:
        raise SourceError("capability", "Siyavula is read as a PDF, not as page images")

    def fetch_page(self, unit_key: str, desc: PageDescriptor, index: int, *, ticket: Ticket) -> FetchedImage:
        raise SourceError("capability", "Siyavula is read as a PDF, not as page images")
