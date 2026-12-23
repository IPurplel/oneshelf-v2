"""Wolne Lektury: Polish literature and school reading, public domain or CC BY-SA 4.0, as EPUB files.

Plain HTTP through the injected ``HttpClientLike``, using the site's public REST API (its terms recommend the
API for reuse). The API has no search, so the one book list (``/api/books/``, ~5 MB) is kept in memory for
``WOLNELEKTURY_LIST_TTL_S`` and searched locally; a work, its one unit and its EPUB link come from
``/api/books/<slug>/``, read once and reused for ``WOLNELEKTURY_DETAIL_TTL_S``; files and covers are under
``/media/`` (their own request budget, so covers never queue in front of a book's record). ``/szukaj/`` and ``/katalog/`` pages are never
requested (the latter's URL is only the link shown to the reader). A book marked ``preview`` is restricted to
the site's supporters and is not fetched. See ``docs/source-ledger/wolnelektury.md``.
"""

from __future__ import annotations

import re
import threading
import time
import unicodedata
from collections import OrderedDict
from collections.abc import Callable, Mapping, Sequence
from concurrent.futures import Future
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal
from urllib.parse import urlsplit

from oneshelf.core.text import normalize_key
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

ORIGIN = "https://wolnelektury.pl"
_HOST = "wolnelektury.pl"
_LIST_URL = f"{ORIGIN}/api/books/?format=json"
_RECHECK_S = 600.0
_EPUB_MAGIC = b"PK\x03\x04"
_SLUG = r"[a-z0-9][a-z0-9_-]{0,200}"
_SLUG_RE = re.compile(rf"^{_SLUG}$")
_BOOK_PATH = re.compile(rf"^/(?:katalog/lektura|api/books)/(?P<slug>{_SLUG})/?$")
_EPUB_PATH = re.compile(rf"^/media/book/epub/{_SLUG}\.epub$")
_COVER_PATH = re.compile(r"^/media/(?:[A-Za-z0-9_-]+/)*[A-Za-z0-9_-][A-Za-z0-9._-]*\.(?:jpe?g|png|gif)$")
_LANGUAGES = {
    "pol": "pl",
    "eng": "en",
    "fre": "fr",
    "fra": "fr",
    "ger": "de",
    "deu": "de",
    "lit": "lt",
    "ukr": "uk",
    "rus": "ru",
    "ita": "it",
    "spa": "es",
}


@dataclass(frozen=True, slots=True)
class _Row:
    slug: str
    title: str
    author: str | None
    cover: str | None
    title_key: str
    search_key: str


def _fold(s: str) -> str:
    """Search key without diacritics, so "zeromski" finds "Żeromski" (ł does not decompose)."""
    plain = unicodedata.normalize("NFKD", normalize_key(s).replace("ł", "l"))
    return "".join(c for c in plain if not unicodedata.combining(c))


def _check_key(key: str) -> str:
    if not isinstance(key, str) or not _SLUG_RE.match(key):
        raise SourceError("not_found", "not a Wolne Lektury book")
    return key


def _page_url(slug: str) -> str:
    return f"{ORIGIN}/katalog/lektura/{slug}/"


def _detail_url(slug: str) -> str:
    return f"{ORIGIN}/api/books/{slug}/?format=json"


def _list_cover(value: Any) -> str | None:
    """The list's ``cover`` (relative to /media/, e.g. ``book/cover/antygona.jpg``) as a URL. The list's
    ``simple_thumb`` links (cover_api_thumb) answer 404 on the site itself (home-server check, 2026-12-23)."""
    if not isinstance(value, str) or not value or "://" in value or value.startswith("/"):
        return None
    return _site_url(f"{ORIGIN}/media/{value}", _COVER_PATH)


def _site_url(value: Any, path: re.Pattern[str]) -> str | None:
    """``value`` as an https URL on wolnelektury.pl whose path matches ``path``, without a query."""
    if not isinstance(value, str):
        return None
    url = h.clean_url(value, ORIGIN + "/", (_HOST,))
    if url is None:
        return None
    parts = urlsplit(url)
    if parts.netloc.lower() != _HOST or parts.query or parts.fragment or not path.match(parts.path):
        return None
    return url


def _str(value: Any) -> str:
    return value.strip() if isinstance(value, str) else ""


def _names(value: Any) -> str:
    """``[{"name": …}, …]`` as "A, B"."""
    items = value if isinstance(value, list) else []
    return ", ".join(n for i in items if isinstance(i, dict) and (n := _str(i.get("name"))))


def _row(item: Any) -> _Row | None:
    if not isinstance(item, dict):
        return None
    slug, title = _str(item.get("slug")), _str(item.get("title"))
    if not title or not _SLUG_RE.match(slug):
        return None
    author = _str(item.get("author"))
    title_key = _fold(title)
    return _Row(
        slug,
        title,
        author or None,
        _list_cover(item.get("cover")),
        title_key,
        f"{title_key} {_fold(author)}",
    )


def _listing(r: _Row) -> Listing:
    return Listing(
        source_key=r.slug,
        title=r.title,
        creator=r.author,
        content_type="book",
        original_language=None,  # the list names no language (get_work does)
        languages=("pl",),
        cover_url=r.cover,
        source_url=_page_url(r.slug),
    )


class WolneLekturyAdapter:
    def __init__(
        self, http: HttpClientLike | None = None, *, clock: Callable[[], float] = time.monotonic
    ) -> None:
        self.host_classes: tuple[HostClass, ...] = h.build_host_classes(
            defaults.WOLNELEKTURY_HOSTS, defaults.WOLNELEKTURY_CLASSES
        )
        self.info = SourceInfo(
            id="wolnelektury",
            name="Wolne Lektury",
            kinds=("book",),
            languages=("pl",),
            capabilities=frozenset({"search", "work", "catalog", "book_file"}),
            homepage_url=f"{ORIGIN}/",
            attribution="Wolne Lektury — public domain or CC BY-SA 4.0",
            default_settings=defaults.SOURCE_DEFAULT_SETTINGS["wolnelektury"],
            rating_scheme=None,
            book_format="epub",
        )
        self._http = http
        self._stack: HttpStack | None = None
        self._clock = clock
        self._down: tuple[str, float] | None = None
        self._lock = threading.Lock()  # one list download at a time
        self._rows: tuple[_Row, ...] | None = None
        self._next_load = 0.0
        self._records_lock = threading.Lock()  # guards the two maps below, never held across a request
        self._records: OrderedDict[str, tuple[float, dict[str, Any]]] = (
            OrderedDict()
        )  # slug -> (read at, record)
        self._reading: dict[str, tuple[Ticket, Future[dict[str, Any]]]] = {}
        self.book_progress: Callable[[int, int | None], None] | None = None

    # ---- plumbing --------------------------------------------------------------------------
    def bind_http(self, http: HttpClientLike) -> None:
        self._http = http

    def bind_stack(self, stack: HttpStack) -> None:
        self._stack = stack
        self._http = stack.http

    def configure(self, settings: Mapping[str, Any]) -> None:
        if settings:
            raise ValueError("Wolne Lektury has no settings")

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
            raise SourceError("unavailable", "Wolne Lektury has no HTTP client bound")
        if self._down is not None and self._clock() - self._down[1] < _RECHECK_S:
            raise SourceError("unavailable", f"Wolne Lektury unreachable ({self._down[0]})")
        try:
            result = fn(http)
        except SourceError:
            err = http.last_transport_error()
            if err in ("tls", "connect"):
                self._down = (err, self._clock())
            raise
        self._down = None
        return result

    # ---- the book list ---------------------------------------------------------------------
    def _books(self) -> tuple[_Row, ...]:
        """The cached list, reloaded when older than the TTL. A failed reload keeps the old list."""
        rows = self._rows
        if rows is not None and self._clock() < self._next_load:
            return rows
        with self._lock:
            if self._rows is not None and self._clock() < self._next_load:
                return self._rows
            try:
                data = self._call(lambda c: c.get_json(_LIST_URL, priority=Priority.INTERACTIVE))
                loaded = tuple(r for i in data if (r := _row(i))) if isinstance(data, list) else ()
                if not loaded:
                    raise SourceError("parse_error", "the book list holds no books")
            except SourceError:
                if self._rows is None:
                    raise
                self._next_load = self._clock() + _RECHECK_S
                return self._rows
            self._rows = loaded
            self._next_load = self._clock() + defaults.WOLNELEKTURY_LIST_TTL_S
            return loaded

    # ---- search ----------------------------------------------------------------------------
    def search(
        self, query: str, page: int, *, languages: Sequence[str], content_ratings: Sequence[str] | None = None
    ) -> SearchResult:
        if languages and "pl" not in {x.lower().split("-")[0] for x in languages}:
            return SearchResult((), None)
        q = query.strip()
        if not q:
            return SearchResult((), None)
        page = max(1, page)
        slug = self.resolve_url(q)
        if slug is not None:
            return SearchResult((self.get_work(slug),) if page == 1 else (), None)
        words = _fold(q).split()
        if not words:
            return SearchResult((), None)
        found = [r for r in self._books() if all(w in r.search_key for w in words)]
        phrase = " ".join(words)
        found.sort(key=lambda r: not r.title_key.startswith(phrase))  # stable: the list's order otherwise
        size = defaults.WOLNELEKTURY_SEARCH_PAGE_SIZE
        end = page * size
        return SearchResult(
            tuple(_listing(r) for r in found[end - size : end]), page + 1 if len(found) > end else None
        )

    def resolve_url(self, url: str) -> str | None:
        clean = _site_url(url, _BOOK_PATH)
        if clean is None:
            return None
        m = _BOOK_PATH.match(urlsplit(clean).path)
        return m.group("slug") if m else None

    def latest(self, page: int, *, ticket: Ticket | None = None) -> SearchResult:
        raise SourceError("capability", "this source has no latest list")

    # ---- work / unit / file ----------------------------------------------------------------
    def _book(self, slug: str, ticket: Ticket | Priority) -> dict[str, Any]:
        """One book's record. The work page, the unit list and the file link all come from it, so it is kept for
        ``WOLNELEKTURY_DETAIL_TTL_S`` and concurrent readers share one request. A caller more urgent than the
        request in flight does not wait for it (P-6): it sends its own."""
        mine = Ticket.of(ticket)
        with self._records_lock:
            hit = self._records.get(slug)
            if hit is not None and self._clock() - hit[0] < defaults.WOLNELEKTURY_DETAIL_TTL_S:
                self._records.move_to_end(slug)
                return hit[1]
            running = self._reading.get(slug)
            join = running is not None and running[0].priority <= mine.priority
            future: Future[dict[str, Any]] = running[1] if running is not None and join else Future()
            if not join:
                self._reading[slug] = (mine, future)
        if join:
            return future.result()
        try:
            data = self._call(lambda c: c.get_json(_detail_url(slug), priority=mine))
            if not isinstance(data, dict) or not _str(data.get("title")):
                raise SourceError("parse_error", "not a book record")
        except BaseException as e:
            future.set_exception(e)
            raise
        else:
            with self._records_lock:
                self._records[slug] = (self._clock(), data)
                self._records.move_to_end(slug)
                while len(self._records) > defaults.WOLNELEKTURY_DETAIL_MAX:
                    self._records.popitem(last=False)
            future.set_result(data)
            return data
        finally:
            with self._records_lock:
                if self._reading.get(slug, (None, None))[1] is future:
                    del self._reading[slug]

    def get_work(self, source_key: str) -> WorkMeta:
        slug = _check_key(source_key)
        book = self._book(slug, Priority.INTERACTIVE)
        code = _str(book.get("language"))
        language = _LANGUAGES.get(code) or (code if len(code) == 2 else "pl")
        translators = _names(book.get("translators"))
        parts = [", ".join(x for x in (_names(book.get(k)) for k in ("kinds", "genres", "epochs")) if x)]
        if translators:
            parts.append(f"Tłumaczenie: {translators}")
        return WorkMeta(
            source_key=slug,
            title=_str(book["title"]),
            creator=_names(book.get("authors")) or None,
            description=". ".join(p for p in parts if p) or None,
            content_type="book",
            original_language=None if translators else language,
            languages=(language,),
            # ``cover`` first: it is the picture the list showed, so no second one is fetched
            cover_url=_site_url(book.get("cover"), _COVER_PATH)
            or _site_url(book.get("simple_thumb"), _COVER_PATH),
            source_url=_page_url(slug),
            reading_direction="ltr",
        )

    @staticmethod
    def _epub(book: Mapping[str, Any]) -> str | None:
        if book.get("preview"):  # early access for the site's supporters: not ours to fetch
            return None
        return _site_url(book.get("epub"), _EPUB_PATH)

    def list_units(
        self,
        source_key: str,
        language: str,
        *,
        ticket: Ticket | None = None,
        progress: Callable[[Sequence[UnitMeta]], bool] | None = None,
    ) -> CatalogResult:
        slug = _check_key(source_key)
        book = self._book(slug, ticket or Priority.INTERACTIVE)
        available = self._epub(book) is not None
        unit = UnitMeta(
            source_key=slug,
            title=_str(book["title"]),
            unit_type="one_shot",
            availability="available" if available else "external",
            external_url=None if available else _page_url(slug),
        )
        if progress is not None:
            progress((unit,))
        return CatalogResult((unit,), complete=True)

    def book_file(self, unit_key: str, *, ticket: Ticket | None = None) -> FileRef:
        slug = _check_key(unit_key)
        url = self._epub(self._book(slug, ticket or Priority.INTERACTIVE))
        if url is None:
            raise SourceError("capability", "this book has no open EPUB")
        return FileRef(url=url, format="epub")

    def fetch_book(self, ref: FileRef, dest: Path, *, max_bytes: int, ticket: Ticket) -> int:
        if ref.format != "epub":
            raise SourceError("capability", "Wolne Lektury books are fetched as EPUB")
        url = _site_url(ref.url, _EPUB_PATH)
        if url is None:
            raise SourceError("forbidden_host", "file is not a Wolne Lektury EPUB")
        cap = min(max_bytes, defaults.BOOK_MAX_BYTES)
        try:
            size = self._call(
                lambda c: c.download(
                    url, dest, priority=ticket, max_bytes=cap, on_progress=self.book_progress
                )
            )
            with dest.open("rb") as f:
                if f.read(len(_EPUB_MAGIC)) != _EPUB_MAGIC:
                    raise SourceError("unavailable", "the download was not an EPUB")
        except SourceError as e:
            if e.code != "preempted":  # a preempted download keeps its partial file and resumes
                dest.unlink(missing_ok=True)
            raise
        return int(size)

    def fetch_cover(self, url: str, *, ticket: Ticket) -> FetchedImage:
        clean = _site_url(url, _COVER_PATH)
        if clean is None:
            raise SourceError("forbidden_host", "cover is not on wolnelektury.pl/media/")
        res = self._call(lambda c: c.get_bytes(clean, priority=ticket, max_bytes=defaults.COVER_MAX_BYTES))
        return FetchedImage(res.data, res.media_type)

    # ---- not supported ---------------------------------------------------------------------
    def page_descriptor(self, unit_key: str, *, ticket: Ticket) -> PageDescriptor:
        raise SourceError("capability", "Wolne Lektury is read as an EPUB, not as page images")

    def fetch_page(self, unit_key: str, desc: PageDescriptor, index: int, *, ticket: Ticket) -> FetchedImage:
        raise SourceError("capability", "Wolne Lektury is read as an EPUB, not as page images")
