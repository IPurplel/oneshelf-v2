"""Sandra and Woo by Oliver Knörzer and Puri Andini, CC BY-NC-ND 3.0: strips as page images, unaltered.

One work (``source_key`` = ``sandraandwoo``); a unit ``y{year}`` is that year's strips, as ``/archive/`` groups
them. The archive is one request, kept in memory for ``SANDRAANDWOO_INDEX_TTL_S``. Only posts titled ``[number]
…`` are strips: news, artwork, fillers and readers' fan art are not under the comic's licence and are left out. A
page's item is its post path; the image address is read from the post when that page is fetched. "Latest" is the
work itself: the RSS feed holds only news posts, so it is not read (docs/source-ledger/sandraandwoo.md).
"""

from __future__ import annotations

import hashlib
import re
import threading
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal
from urllib.parse import quote, unquote, urlsplit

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

ORIGIN = "https://www.sandraandwoo.com"
_ARCHIVE_URL = f"{ORIGIN}/archive/"
_HTML = "text/html"
_WORK = "sandraandwoo"
_TITLE = "Sandra and Woo"
_CREATOR = "Oliver Knörzer & Puri Andini"
_DESCRIPTION = "A webcomic about friendship, life and the art of (not) eating squirrels"  # the feed's tagline
_UNIT = re.compile(r"^y(\d{4})\Z")
_POST_PATH = re.compile(r"^/(\d{4}/\d\d/\d\d/[a-z0-9_%-]+)/\Z")
_STRIP_TITLE = re.compile(r"^\[\d")  # "[0001] …", "[0142 A] …", "[1183 – 1185] …"
_IMG_PATH = re.compile(r"^/comics/[^/]+\.(?:png|jpe?g|gif)\Z", re.IGNORECASE)
_SITE_PATH = re.compile(r"^/(?:archive/?|\d{4}/\d\d/\d\d/[a-z0-9_%-]+/?)?\Z")
_MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")


@dataclass(frozen=True)
class _Strip:
    path: str  # "2008/10/19/a-sly-raccoon"
    title: str
    year: int
    published_at: str | None


def _published(year: int, raw: str) -> str | None:
    month, _, day = raw.strip().partition(" ")
    try:
        when = datetime(year, _MONTHS.index(month) + 1, int(day))
    except ValueError:
        return None
    return f"{when:%Y-%m-%d}T00:00:00.000Z"


def _check_work(key: str) -> None:
    if key != _WORK:
        raise SourceError("not_found", "unknown Sandra and Woo work")


def _year(unit_key: str) -> int:
    m = _UNIT.match(unit_key)
    if m is None:
        raise SourceError("not_found", "invalid Sandra and Woo unit key")
    return int(m[1])


def _image_url(raw: str | None) -> str | None:
    url = h.clean_url(raw or "", ORIGIN + "/", defaults.SANDRAANDWOO_HOSTS)
    if url is None:
        return None
    path = unquote(urlsplit(url).path)  # older file names hold brackets
    return ORIGIN + quote(path) if _IMG_PATH.match(path) else None


class SandraAndWooAdapter:
    info = SourceInfo(
        id=_WORK,
        name=_TITLE,
        kinds=("comic",),
        languages=("en",),
        capabilities=frozenset({"search", "work", "catalog", "pages", "latest"}),
        homepage_url=f"{ORIGIN}/",
        attribution=f"{_TITLE} by {_CREATOR} — CC BY-NC-ND 3.0",
        default_settings=defaults.SOURCE_DEFAULT_SETTINGS["sandraandwoo"],
        rating_scheme=None,
        book_format=None,
    )

    def __init__(
        self, http: HttpClientLike | None = None, *, clock: Callable[[], float] = time.monotonic
    ) -> None:
        self.host_classes: tuple[HostClass, ...] = h.build_host_classes(
            defaults.SANDRAANDWOO_HOSTS, defaults.SANDRAANDWOO_CLASSES
        )
        self._http = http
        self._stack: HttpStack | None = None
        self._clock = clock
        self._cached: tuple[float, tuple[_Strip, ...]] | None = None  # (expiry, strips oldest first)
        self._images: dict[str, str] = {}  # post path -> image URL (about 1400 short strings at most)
        self._index_lock = threading.Lock()  # single-flight for /archive/
        self._index_holder: Ticket | None = None

    # ---- plumbing --------------------------------------------------------------------------
    def configure(self, settings: Mapping[str, object]) -> None:
        if settings:
            raise ValueError("Sandra and Woo has no settings")

    def bind_http(self, http: HttpClientLike) -> None:
        self._http = http

    def bind_stack(self, stack: HttpStack) -> None:
        self._stack = stack
        self._http = stack.http

    def close(self) -> None:
        if self._stack is not None:
            self._stack.close()
            self._stack = None

    def _client(self) -> HttpClientLike:
        if self._http is None:
            raise SourceError("unavailable", "Sandra and Woo has no HTTP client bound")
        return self._http

    def status(self) -> tuple[Literal["ok", "unavailable"], str | None]:
        if self._http is None:
            return ("unavailable", "no HTTP client bound")
        err = self._http.last_transport_error()
        if err in ("tls", "connect", "refused"):
            return ("unavailable", err)
        return ("ok", None)

    # ---- strip index -----------------------------------------------------------------------
    def _index(self, ticket: Ticket | Priority) -> tuple[_Strip, ...]:
        """The strip list, fetched once however many callers want it. A caller that has to wait raises the
        fetching ticket to its own priority, so a VIEW never waits behind background work (P-6)."""
        cached = self._cached
        if cached is not None and self._clock() < cached[0]:
            return cached[1]
        mine = Ticket.of(ticket)
        holder = self._index_holder
        if holder is not None:
            holder.raise_to(mine.priority)
        with self._index_lock:
            self._index_holder = mine
            try:
                return self._load_index(mine)
            finally:
                self._index_holder = None

    def _load_index(self, ticket: Ticket) -> tuple[_Strip, ...]:
        cached = self._cached
        if cached is not None and self._clock() < cached[0]:
            return cached[1]
        doc = h.parse(self._client().get_text(_ARCHIVE_URL, priority=ticket, accept=_HTML))
        found: list[_Strip] = []
        # one "month-table" per year, in the order of the year headings
        headings = doc.css("div.post-page h3")
        for heading, table in zip(headings, doc.css("div.post-page table.month-table"), strict=False):
            raw_year = h.text(heading)
            if not (len(raw_year) == 4 and raw_year.isdecimal()):
                continue
            year = int(raw_year)
            for row in table.css("tr"):
                link = row.css_first("td.archive-title a")
                title = h.text(link)
                url = h.attr_url(link, "href", _ARCHIVE_URL, defaults.SANDRAANDWOO_HOSTS)
                m = _POST_PATH.match(urlsplit(url).path) if url else None
                if m is None or not _STRIP_TITLE.match(title):
                    continue
                date = _published(year, h.text(row.css_first("td.archive-date")))
                found.append(_Strip(m[1], title, year, date))
        if not found:
            raise SourceError("parse_error", "the Sandra and Woo archive lists no strips")
        strips = tuple(reversed(found))  # the site lists the newest first
        self._cached = (self._clock() + defaults.SANDRAANDWOO_INDEX_TTL_S, strips)
        return strips

    # ---- work / catalogue ------------------------------------------------------------------
    @staticmethod
    def _listing() -> Listing:
        return Listing(
            source_key=_WORK,
            title=_TITLE,
            description=_DESCRIPTION,
            creator=_CREATOR,
            content_type="comic",
            original_language="en",
            languages=("en",),
            cover_url=defaults.SANDRAANDWOO_COVER_URL,
            source_url=_ARCHIVE_URL,
        )

    def search(
        self, query: str, page: int, *, languages: Sequence[str], content_ratings: Sequence[str] | None = None
    ) -> SearchResult:
        want = h.normalize_title(query).split()
        if page > 1 or not want or "en" not in {x.lower().split("-")[0] for x in languages}:
            return SearchResult((), None)
        about = h.normalize_title(f"{_TITLE} {_CREATOR}").split()
        hit = all(tok in about for tok in want) or any(
            all(tok in h.normalize_title(s.title) for tok in want) for s in self._index(Priority.INTERACTIVE)
        )
        return SearchResult((self._listing(),) if hit else (), None)

    def latest(self, page: int, *, ticket: Ticket | None = None) -> SearchResult:
        """One work, so its latest list is that work, on one page; it needs no request."""
        return SearchResult((self._listing(),) if page == 1 else (), None)

    def get_work(self, source_key: str) -> WorkMeta:
        _check_work(source_key)
        base = self._listing()
        return WorkMeta(
            source_key=base.source_key,
            title=base.title,
            description=base.description,
            creator=base.creator,
            content_type=base.content_type,
            original_language=base.original_language,
            languages=base.languages,
            cover_url=base.cover_url,
            source_url=base.source_url,
            reading_direction="ltr",
        )

    def list_units(
        self,
        source_key: str,
        language: str,
        *,
        ticket: Ticket | None = None,
        progress: Callable[[Sequence[UnitMeta]], bool] | None = None,
    ) -> CatalogResult:
        _check_work(source_key)
        if language != "en":
            return CatalogResult((), complete=True)
        years: dict[int, list[_Strip]] = {}
        for strip in self._index(ticket or Priority.INTERACTIVE):
            years.setdefault(strip.year, []).append(strip)
        units = tuple(
            UnitMeta(
                source_key=f"y{year}",
                title=str(year),
                number=str(year),
                published_at=strips[-1].published_at,
                availability="available",
                page_count=len(strips),
            )
            for year, strips in years.items()
        )
        return CatalogResult(units, complete=True)

    def resolve_url(self, url: str) -> str | None:
        try:
            parts = urlsplit(url.strip())
            port = parts.port
        except ValueError:
            return None
        if parts.scheme != "https" or port is not None:
            return None
        if (parts.hostname or "").lower() not in defaults.SANDRAANDWOO_HOSTS:
            return None
        return _WORK if _SITE_PATH.match(parts.path) else None

    # ---- pages -----------------------------------------------------------------------------
    def _paths(self, unit_key: str, ticket: Ticket) -> tuple[str, ...]:
        year = _year(unit_key)
        paths = tuple(s.path for s in self._index(ticket) if s.year == year)
        if not paths:
            raise SourceError("not_found", "Sandra and Woo has no strips for that year")
        return paths

    def page_descriptor(self, unit_key: str, *, ticket: Ticket) -> PageDescriptor:
        items = self._paths(unit_key, ticket)
        return PageDescriptor(
            unit_key=unit_key,
            version=hashlib.sha256("\n".join(items).encode()).hexdigest()[:12],
            quality="orig",
            items=items,
            fetched_at=datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%S.000Z"),
        )

    def fetch_page(self, unit_key: str, desc: PageDescriptor, index: int, *, ticket: Ticket) -> FetchedImage:
        if not 0 <= index < len(desc.items):
            raise SourceError("not_found", f"page {index} out of range")
        item = desc.items[index]
        if item not in self._paths(unit_key, ticket):
            raise SourceError("not_found", "not a strip of this year")
        post = f"{ORIGIN}/{item}/"
        url = self._images.get(item)
        if url is None:
            doc = h.parse(self._client().get_text(post, priority=ticket, accept=_HTML))
            img = doc.css_first("div#comic img")
            url = _image_url(img.attributes.get("src") if img is not None else None)
            if url is None:
                raise SourceError("unavailable", "this post has no comic image")
            self._images[item] = url
        res = self._client().get_bytes(
            url, priority=ticket, max_bytes=defaults.PAGE_MAX_BYTES, headers={"Referer": post}
        )
        return FetchedImage(res.data, res.media_type)

    def fetch_cover(self, url: str, *, ticket: Ticket) -> FetchedImage:
        clean = _image_url(url)
        if clean is None:
            raise SourceError("forbidden_host", "cover is not a Sandra and Woo comic strip")
        res = self._client().get_bytes(clean, priority=ticket, max_bytes=defaults.COVER_MAX_BYTES)
        # a wide strip is framed, not cropped: the names and address at its foot stay (the licence asks for it)
        return FetchedImage(*pad_to_shelf_shape(res.data, res.media_type))

    # ---- not supported ---------------------------------------------------------------------
    def book_file(self, unit_key: str, *, ticket: Ticket | None = None) -> FileRef:
        raise SourceError("capability", "Sandra and Woo has no book files")

    def fetch_book(self, ref: FileRef, dest: Path, *, max_bytes: int, ticket: Ticket) -> int:
        raise SourceError("capability", "Sandra and Woo has no book files")
