"""دار الإسلام · IslamHouse: Islamic books in Arabic and English as PDF, through the public API (v3).

Terms: the content may be downloaded, stored and used in apps if the text is not altered and IslamHouse.com is
cited with the author. Titles and descriptions are therefore shown as the API gives them (outer spaces trimmed).

The API has no search, so the two book lists (``/main/books/{lang}/{lang}/``: interface and source language) are
walked in the background at BACKGROUND priority into a small index (Arabic first), kept as JSON in ``data_dir``
and refreshed weekly; the old copy answers meanwhile. A work, its units and its file links come from
``/main/get-item/`` (``api`` class), so a stored work needs no index. PDFs and covers are on
``d1.islamhouse.com`` (``files`` class). Work key ``{lang}-{id}``; one unit per PDF, ``{lang}-{id}-{n}``.
Ledger: ``docs/source-ledger/islamhouse.md``.
"""

from __future__ import annotations

import json
import logging
import os
import re
import tempfile
import threading
import time
from collections import OrderedDict
from collections.abc import Callable, Mapping, Sequence
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Literal
from urllib.parse import unquote, urlsplit

from oneshelf.core.text import normalize_key
from oneshelf.settings import defaults
from oneshelf.sources import build_io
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

log = logging.getLogger("oneshelf.islamhouse")

SITE = "https://islamhouse.com"
_API_ORIGIN = "https://api3.islamhouse.com"
_FILES_HOST = "d1.islamhouse.com"
_LANGUAGES = ("ar", "en")  # in search order
_CITE = {"ar": "المصدر: IslamHouse.com", "en": "Source: IslamHouse.com"}
_ROLES = {
    "ar": {"author": "تأليف", "translator": "ترجمة", "publisher": "الناشر"},
    "en": {"author": "Author", "translator": "Translator", "publisher": "Publisher"},
}
_RECHECK_S = 600.0
_BUILDING_RETRY_AFTER_S = 30
_PDF_MAGIC = b"%PDF-"
_PDF_EXT = (".pdf",)
_COVER_EXT = (".jpg", ".jpeg", ".png", ".webp")
_KEY = re.compile(r"(ar|en)-(\d{1,10})")
_UNIT = re.compile(r"((?:ar|en)-\d{1,10})-([1-9]\d{0,2})")
_SITE_PATH = re.compile(r"/(ar|en)/books/(\d{1,10})/?")
_SIZE = re.compile(r"(\d+(?:\.\d+)?)\s*([KMG])B", re.IGNORECASE)


def _list_url(lang: str, page: int) -> str:
    size = defaults.ISLAMHOUSE_API_PAGE_SIZE
    return f"{_API_ORIGIN}/v3/{defaults.ISLAMHOUSE_API_KEY}/main/books/{lang}/{lang}/{page}/{size}/json"


def _item_url(lang: str, item_id: str) -> str:
    return f"{_API_ORIGIN}/v3/{defaults.ISLAMHOUSE_API_KEY}/main/get-item/{item_id}/{lang}/json"


def _page_url(lang: str, item_id: int) -> str:
    return f"{SITE}/{lang}/books/{item_id}/"


def _is_file_url(url: object, extensions: tuple[str, ...]) -> bool:
    """A file under ``/data/`` on the file host: https, no credentials, port, query or fragment, and no encoded
    separator or dot segment (``/tasks/`` there is robots-disallowed)."""
    if not isinstance(url, str) or "?" in url or "#" in url or "\\" in url:
        return False
    try:
        parts = urlsplit(url)
    except ValueError:
        return False
    if parts.scheme != "https" or parts.netloc != _FILES_HOST:
        return False
    segments = parts.path.split("/")
    if len(segments) < 3 or segments[1] != "data" or not segments[-1].lower().endswith(extensions):
        return False
    return all((p := unquote(s)) not in (".", "..") and "/" not in p and "\\" not in p for s in segments[1:])


def _text(value: object) -> str:
    return value.strip() if isinstance(value, str) else ""


def _size(value: object) -> int | None:
    m = _SIZE.fullmatch(_text(value))
    if m is None:
        return None
    return int(float(m.group(1)) * 1024 ** ("KMG".index(m.group(2).upper()) + 1))


@dataclass(frozen=True)
class _Pdf:
    url: str
    name: str
    size: int | None


@dataclass(frozen=True)
class _Book:
    lang: str
    id: int
    title: str
    creator: str | None
    description: str
    cover_url: str | None
    added: int = 0  # the API's add_date (epoch seconds); 0 in an index saved before it was kept

    @property
    def key(self) -> str:
        return f"{self.lang}-{self.id}"


def _book(raw: object, lang: str) -> tuple[_Book, tuple[_Pdf, ...]] | None:
    """One API item, or None when it is not a book written in ``lang`` with a PDF we may fetch.

    The list calls the content language ``translated_language``, get-item ``translation_language``."""
    if not isinstance(raw, dict) or raw.get("type") != "books" or raw.get("source_language") != lang:
        return None
    if (raw.get("translated_language") or raw.get("translation_language") or lang) != lang:
        return None
    item_id, title = raw.get("id"), _text(raw.get("title"))
    if not isinstance(item_id, int) or isinstance(item_id, bool) or not 0 < item_id < 10**10 or not title:
        return None
    files = raw.get("attachments")
    pdfs = tuple(
        _Pdf(a["url"], _text(a.get("description")), _size(a.get("size")))
        for a in (files if isinstance(files, list) else ())
        if isinstance(a, dict) and a.get("extension_type") == "PDF" and _is_file_url(a.get("url"), _PDF_EXT)
    )
    if not pdfs:
        return None
    people = raw.get("prepared_by")
    named = [
        (str(p.get("kind")), name)
        for p in (people if isinstance(people, list) else ())
        if isinstance(p, dict) and (name := _text(p.get("title")))
    ]
    credits = " · ".join(f"{_ROLES[lang][kind]}: {name}" for kind, name in named if kind in _ROLES[lang])
    cover = raw.get("image")
    added = raw.get("add_date")
    book = _Book(
        lang=lang,
        id=item_id,
        title=title,
        creator="، ".join(n for k, n in named if k == "author") or None,
        description="\n\n".join(x for x in (_text(raw.get("description")), credits, _CITE[lang]) if x),
        cover_url=str(cover) if _is_file_url(cover, _COVER_EXT) else None,
        added=added if isinstance(added, int) and not isinstance(added, bool) else 0,
    )
    return book, pdfs


def _listing(b: _Book) -> Listing:
    return Listing(
        source_key=b.key,
        title=b.title,
        description=b.description,
        creator=b.creator,
        content_type="book",
        original_language=b.lang,
        languages=(b.lang,),
        cover_url=b.cover_url,
        source_url=_page_url(b.lang, b.id),
    )


@dataclass(frozen=True)
class _Entry:
    """An indexed book with its search keys."""

    book: _Book
    title_key: str
    haystack: str


def _entry(b: _Book) -> _Entry:
    title = normalize_key(b.title)
    return _Entry(b, title, f"{title} {normalize_key(b.creator or '')}")


class IslamHouseAdapter:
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
            defaults.ISLAMHOUSE_HOSTS, defaults.ISLAMHOUSE_CLASSES
        )
        self.info = SourceInfo(
            id="islamhouse",
            name="دار الإسلام · IslamHouse",
            kinds=("book",),
            languages=_LANGUAGES,
            capabilities=frozenset({"search", "work", "catalog", "book_file", "latest"}),
            homepage_url=f"{SITE}/",
            attribution="IslamHouse.com — republishing allowed with the source cited and the text unaltered",
            default_settings=defaults.SOURCE_DEFAULT_SETTINGS["islamhouse"],
            rating_scheme=None,
            book_format="pdf",
        )
        self._path = None if data_dir is None else data_dir / "islamhouse_index.json"
        # the book lists (some over 80 MB) are written here while the index is built
        self._work_dir = data_dir if work_dir is None else work_dir
        self._own_work_dir = work_dir is not None
        self._http = http
        self._stack: HttpStack | None = None
        self._clock = clock
        self._mono = monotonic
        self._down: tuple[str, float] | None = None
        self.book_progress: Callable[[int, int | None], None] | None = None
        # the index: (entries, built at), replaced whole
        self._index: tuple[tuple[_Entry, ...], float] | None = None
        self._loaded = False
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._failed_at: float | None = None
        self._items: OrderedDict[str, tuple[float, _Book, tuple[_Pdf, ...]]] = OrderedDict()
        self._items_lock = threading.Lock()

    # ---- plumbing --------------------------------------------------------------------------
    def bind_http(self, http: HttpClientLike) -> None:
        self._http = http

    def bind_stack(self, stack: HttpStack) -> None:
        self._stack = stack
        self._http = stack.http

    def configure(self, settings: Mapping[str, Any]) -> None:
        if settings:
            raise ValueError("IslamHouse has no settings")

    def close(self) -> None:
        self._stop.set()
        if self._stack is not None:
            self._stack.close()  # first: it unblocks a walk request in flight
            self._stack = None
        if self._thread is not None:
            self._thread.join(5.0)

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
            raise SourceError("unavailable", "IslamHouse has no HTTP client bound")
        if self._down is not None and self._mono() - self._down[1] < _RECHECK_S:
            raise SourceError("unavailable", f"IslamHouse unreachable ({self._down[0]})")
        try:
            result = fn(http)
        except SourceError:
            err = http.last_transport_error()
            if err in ("tls", "connect"):
                self._down = (err, self._mono())
            raise
        self._down = None
        return result

    # ---- the index -------------------------------------------------------------------------
    @property
    def catalog_building(self) -> bool:
        t = self._thread
        return self._index is None and t is not None and t.is_alive()

    def wait_for_index(self, timeout: float) -> bool:
        t = self._thread
        if t is not None:
            t.join(timeout)
        return self._index is not None and (t is None or not t.is_alive())

    def _load(self) -> None:
        if self._loaded or self._path is None:
            return
        self._loaded = True
        try:
            rows = json.loads(self._path.read_text(encoding="utf-8"))
            entries = tuple(_entry(_Book(**r)) for r in rows)
            self._index = (entries, self._path.stat().st_mtime)
        except FileNotFoundError:
            pass
        except (OSError, ValueError, TypeError):
            log.warning("IslamHouse: the saved index is unreadable; it will be built again")

    def _entries(self) -> tuple[_Entry, ...]:
        """The index, starting a (re)build when it is missing or stale; ``catalog_building`` / ``unavailable``
        when there is nothing to answer from yet."""
        with self._lock:
            self._load()
            index = self._index
            failed = (
                self._failed_at is not None
                and self._clock() - self._failed_at < defaults.ISLAMHOUSE_INDEX_RETRY_S
            )
            stale = index is None or self._clock() - index[1] > defaults.ISLAMHOUSE_INDEX_MAX_AGE_S
            running = self._thread is not None and self._thread.is_alive()
            if stale and not running and not failed and not self._stop.is_set() and self._http is not None:
                self._thread = threading.Thread(
                    target=self._build_safely, name="islamhouse-index", daemon=True
                )
                self._thread.start()
                running = True
        if index is not None:
            return index[0]
        if running:
            raise SourceError(
                "catalog_building", "building the catalogue index", retry_after=_BUILDING_RETRY_AFTER_S
            )
        raise SourceError(
            "unavailable",
            "the IslamHouse book list could not be read",
            retry_after=defaults.ISLAMHOUSE_INDEX_RETRY_S,
        )

    def _build_safely(self) -> None:
        try:
            self._build()
            self._failed_at = None
        except Exception as e:  # noqa: BLE001  (a failed build must not kill the server; reported via search)
            self._failed_at = self._clock()
            log.warning("IslamHouse catalogue build failed: %s", e)

    def _list_page(self, lang: str, page: int) -> tuple[list[Any], int, int]:
        """(items, page count, total items) of one page of a language's book list."""
        if self._stop.is_set():
            raise SourceError("unavailable", "closing")
        url = _list_url(lang, page)
        http = self._http
        if http is None:
            raise SourceError("unavailable", "IslamHouse has no HTTP client bound")
        # not through _call: a failed background walk must not mark the source down for people reading.
        # A list page can carry whole book texts (full_description; Arabic page 40 was 81.5 MB on 2026-12-23),
        # far above get_json's cap: stream it into a file under its own cap, parse, then drop the texts.
        if self._work_dir is not None:
            self._work_dir.mkdir(parents=True, exist_ok=True)
        fd, name = tempfile.mkstemp(prefix="islamhouse-list-", suffix=".json", dir=self._work_dir)
        os.close(fd)
        tmp = Path(name)
        try:
            http.download(
                url, tmp, priority=Ticket(Priority.BACKGROUND), max_bytes=defaults.ISLAMHOUSE_LIST_MAX_BYTES
            )
            try:
                with tmp.open("rb") as f:
                    body = json.load(f)
            except ValueError as e:
                raise SourceError("parse_error", "invalid JSON") from e
        finally:
            tmp.unlink(missing_ok=True)
            Path(f"{tmp}.validator").unlink(missing_ok=True)
        items = body.get("data") if isinstance(body, dict) else None
        links = body.get("links") if isinstance(body, dict) else None
        pages = links.get("pages_number") if isinstance(links, dict) else None
        total = links.get("total_items") if isinstance(links, dict) else None
        if (
            not isinstance(items, list)
            or not isinstance(pages, int)
            or not isinstance(total, int)
            or not 0 < pages <= defaults.ISLAMHOUSE_INDEX_MAX_PAGES
        ):
            raise SourceError("parse_error", "not an IslamHouse book list")
        for item in items:
            if isinstance(item, dict):
                item.pop("full_description", None)
        return items, pages, total

    def _build(self) -> None:
        if self._own_work_dir and self._work_dir is not None:  # never the data directory itself
            build_io.empty_dir(self._work_dir, self._work_dir)
        books: dict[str, _Book] = {}
        for lang in _LANGUAGES:
            items, pages, total = self._list_page(lang, 1)
            for page in range(2, pages + 1):
                items = items + self._list_page(lang, page)[0]
            seen = {x.get("id") for x in items if isinstance(x, dict) and isinstance(x.get("id"), int)}
            if len(seen) < total * defaults.ISLAMHOUSE_INDEX_MIN_COVERAGE:
                raise SourceError("parse_error", "the IslamHouse walk missed too many books")
            for raw in items:
                parsed = _book(raw, lang)
                if parsed is not None:
                    books[parsed[0].key] = parsed[0]
        if not books:
            raise SourceError("parse_error", "no IslamHouse book had a PDF")
        now = self._clock()
        if self._path is not None:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self._path.with_name(f"{self._path.name}.tmp.{os.getpid()}")
            try:
                rows = [asdict(b) for b in books.values()]
                tmp.write_text(json.dumps(rows, ensure_ascii=False), encoding="utf-8")
                os.utime(tmp, (now, now))
                os.replace(tmp, self._path)  # atomic swap
            finally:
                tmp.unlink(missing_ok=True)
        self._index = (tuple(_entry(b) for b in books.values()), now)

    # ---- search and work -------------------------------------------------------------------
    def search(
        self, query: str, page: int, *, languages: Sequence[str], content_ratings: Sequence[str] | None = None
    ) -> SearchResult:
        """Every word must occur in the title or an author's name; title matches first, Arabic first."""
        words = normalize_key(query).split()
        wanted = {x.lower().split("-")[0] for x in languages} or set(_LANGUAGES)
        if not words or page < 1 or not wanted & set(_LANGUAGES):
            return SearchResult((), None)
        hits = [e for e in self._entries() if e.book.lang in wanted and all(w in e.haystack for w in words)]
        hits.sort(key=lambda e: (e.book.lang != "ar", not all(w in e.title_key for w in words)))  # stable
        size = defaults.ISLAMHOUSE_SEARCH_PAGE_SIZE
        end = page * size
        return SearchResult(
            tuple(_listing(e.book) for e in hits[end - size : end]), page + 1 if end < len(hits) else None
        )

    def latest(self, page: int, *, ticket: Ticket | None = None) -> SearchResult:
        """The index's books of both languages, newest added first (then highest id); no request. Like search,
        it raises ``catalog_building`` until the index exists."""
        if not 1 <= page <= defaults.LATEST_MAX_PAGE:
            return SearchResult((), None)
        books = sorted((e.book for e in self._entries()), key=lambda b: (b.added, b.id), reverse=True)
        size = defaults.LATEST_ROW_LIMIT
        end = page * size
        more = end < len(books) and page < defaults.LATEST_MAX_PAGE
        return SearchResult(tuple(_listing(b) for b in books[end - size : end]), page + 1 if more else None)

    def resolve_url(self, url: str) -> str | None:
        try:
            parts = urlsplit(url.strip())
        except ValueError:
            return None
        if parts.scheme not in ("http", "https") or parts.netloc not in (
            "islamhouse.com",
            "www.islamhouse.com",
        ):
            return None
        m = _SITE_PATH.fullmatch(parts.path)
        return f"{m.group(1)}-{m.group(2)}" if m else None

    def _item(self, key: str, ticket: Ticket | Priority) -> tuple[_Book, tuple[_Pdf, ...]]:
        m = _KEY.fullmatch(key) if isinstance(key, str) else None
        if m is None:
            raise SourceError("not_found", "not an IslamHouse book key")
        lang, item_id = m.group(1), m.group(2)
        with self._items_lock:
            hit = self._items.get(key)
            if hit is not None and self._mono() - hit[0] < defaults.ISLAMHOUSE_ITEM_TTL_S:
                return hit[1], hit[2]
        url = _item_url(lang, item_id)
        parsed = _book(self._call(lambda c: c.get_json(url, priority=ticket)), lang)
        if parsed is None or parsed[0].id != int(item_id):
            raise SourceError("not_found", "no such IslamHouse book with a PDF")
        with self._items_lock:
            self._items[key] = (self._mono(), *parsed)
            self._items.move_to_end(key)
            while len(self._items) > defaults.ISLAMHOUSE_ITEM_CACHE_SIZE:
                self._items.popitem(last=False)
        return parsed

    def get_work(self, source_key: str) -> WorkMeta:
        book, _ = self._item(source_key, Priority.INTERACTIVE)
        lst = _listing(book)
        return WorkMeta(
            **{f: getattr(lst, f) for f in lst.__dataclass_fields__},
            reading_direction="rtl" if book.lang == "ar" else "ltr",
        )

    def list_units(
        self,
        source_key: str,
        language: str,
        *,
        ticket: Ticket | None = None,
        progress: Callable[[Sequence[UnitMeta]], bool] | None = None,
    ) -> CatalogResult:
        book, pdfs = self._item(source_key, ticket or Priority.INTERACTIVE)
        if language != book.lang:
            return CatalogResult((), complete=True)
        many = len(pdfs) > 1  # a book in several volumes or parts
        units = tuple(
            UnitMeta(
                source_key=f"{book.key}-{n}",
                title=(pdf.name or book.title) if many else book.title,
                number=str(n) if many else None,
                unit_type="other" if many else "one_shot",
                availability="available",
            )
            for n, pdf in enumerate(pdfs, 1)
        )
        if progress is not None:
            progress(units)
        return CatalogResult(units, complete=True)

    # ---- the PDF and the cover -------------------------------------------------------------
    def book_file(self, unit_key: str, *, ticket: Ticket | None = None) -> FileRef:
        m = _UNIT.fullmatch(unit_key) if isinstance(unit_key, str) else None
        if m is None:
            raise SourceError("not_found", "not an IslamHouse unit key")
        pdfs = self._item(m.group(1), ticket or Priority.INTERACTIVE)[1]
        n = int(m.group(2))
        if n > len(pdfs):
            raise SourceError("not_found", "the book has no such part")
        return FileRef(url=pdfs[n - 1].url, format="pdf", size_hint=pdfs[n - 1].size)

    def fetch_book(self, ref: FileRef, dest: Path, *, max_bytes: int, ticket: Ticket) -> int:
        if ref.format != "pdf":
            raise SourceError("capability", "IslamHouse books are fetched as PDF")
        if not _is_file_url(ref.url, _PDF_EXT):
            raise SourceError("forbidden_host", "not an IslamHouse PDF link")
        cap = min(max_bytes, defaults.PDF_MAX_BYTES)
        # http.download keeps a partial file only when a later try can resume it (Range), and removes it otherwise
        size = int(
            self._call(
                lambda c: c.download(
                    ref.url, dest, priority=ticket, max_bytes=cap, on_progress=self.book_progress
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
        if not _is_file_url(url, _COVER_EXT):
            raise SourceError("forbidden_host", "not an IslamHouse cover")
        res = self._call(lambda c: c.get_bytes(url, priority=ticket, max_bytes=defaults.COVER_MAX_BYTES))
        return FetchedImage(res.data, res.media_type)

    def page_descriptor(self, unit_key: str, *, ticket: Ticket) -> PageDescriptor:
        raise SourceError("capability", "IslamHouse is read as a PDF, not as page images")

    def fetch_page(self, unit_key: str, desc: PageDescriptor, index: int, *, ticket: Ticket) -> FetchedImage:
        raise SourceError("capability", "IslamHouse is read as a PDF, not as page images")
