"""xkcd by Randall Munroe, CC BY-NC 2.5: strips as page images, through the site's own JSON interface.

One work (``source_key`` = ``xkcd``); a unit ``v{n}`` is strips ``(n-1)*100+1 .. n*100``. The strip list (number,
title, date) is the ``/archive/`` page, one request, kept in memory for ``XKCD_INDEX_TTL_S``. A page's item is
its strip number: the image URL is read from ``/{n}/info.0.json`` only when that page is fetched, so opening a
volume never costs 100 requests. Interactive strips have no image and are left out
(docs/source-ledger/xkcd.md).
"""

from __future__ import annotations

import hashlib
import re
import threading
import time
from collections.abc import Callable, Mapping, Sequence
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Literal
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

ORIGIN = "https://xkcd.com"
_ARCHIVE_URL = f"{ORIGIN}/archive/"
_HTML = "text/html"
_SITE_HOSTS = ("xkcd.com",)
_IMAGE_HOSTS = ("imgs.xkcd.com",)
_WORK = "xkcd"
_CREATOR = "Randall Munroe"
_DESCRIPTION = "A webcomic of romance, sarcasm, math, and language."  # the site's own tagline
_UNIT = re.compile(r"^v([1-9][0-9]{0,3})$")
_STRIP_HREF = re.compile(r"^/([1-9][0-9]*)/$")
_STRIP_URL_PATH = re.compile(r"^/(?:[1-9][0-9]*/?|archive/?)?$")
_IMG_PATH = re.compile(r"^/comics/[^/]+\.(?:png|jpe?g|gif)$", re.IGNORECASE)
_DATE = re.compile(r"^(\d{4})-(\d{1,2})-(\d{1,2})$")

# strip number -> (title, ISO publication date or None), in ascending number order
_Index = dict[int, tuple[str, str | None]]


def host_classes_from_defaults() -> tuple[HostClass, ...]:
    return h.build_host_classes(defaults.XKCD_HOSTS, defaults.XKCD_CLASSES)


def _iso_date(raw: str) -> str | None:
    m = _DATE.match(raw.strip())
    if m is None:
        return None
    try:
        day = date(int(m[1]), int(m[2]), int(m[3]))
    except ValueError:
        return None
    return f"{day.isoformat()}T00:00:00.000Z"


def _check_work(key: str) -> None:
    if key != _WORK:
        raise SourceError("not_found", "unknown xkcd work")


def _volume(unit_key: str) -> int:
    m = _UNIT.match(unit_key)
    if m is None:
        raise SourceError("not_found", "invalid xkcd unit key")
    return int(m[1])


def _in_volume(number: int, volume: int) -> bool:
    return (number - 1) // defaults.XKCD_VOLUME_SIZE + 1 == volume


def _image_url(raw: str) -> str | None:
    url = h.clean_url(raw, ORIGIN + "/", _IMAGE_HOSTS)
    if url is None or not _IMG_PATH.match(urlsplit(url).path):
        return None
    return url


class XkcdAdapter:
    info = SourceInfo(
        id="xkcd",
        name="xkcd",
        kinds=("comic",),
        languages=("en",),
        capabilities=frozenset({"search", "work", "catalog", "pages", "latest"}),
        homepage_url=f"{ORIGIN}/",
        attribution="xkcd by Randall Munroe — CC BY-NC 2.5",
        default_settings=defaults.SOURCE_DEFAULT_SETTINGS["xkcd"],
        rating_scheme=None,
        book_format=None,
    )

    def __init__(
        self, http: HttpClientLike | None = None, *, clock: Callable[[], float] = time.monotonic
    ) -> None:
        self.host_classes: tuple[HostClass, ...] = host_classes_from_defaults()
        self._http = http
        self._stack: HttpStack | None = None
        self._clock = clock
        self._cached: tuple[float, _Index] | None = None  # (expiry, index)
        self._images: dict[int, str] = {}  # strip number -> image URL (a few thousand short strings at most)
        self._no_image: set[int] = set(defaults.XKCD_NO_IMAGE_STRIPS)  # grows as fetches find more
        self._index_lock = threading.Lock()  # single-flight for /archive/
        self._index_holder: Ticket | None = None

    # ---- plumbing --------------------------------------------------------------------------
    def configure(self, settings: Mapping[str, object]) -> None:
        if settings:
            raise ValueError("xkcd has no settings")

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
            raise SourceError("unavailable", "xkcd has no HTTP client bound")
        return self._http

    def status(self) -> tuple[Literal["ok", "unavailable"], str | None]:
        if self._http is None:
            return ("unavailable", "no HTTP client bound")
        err = self._http.last_transport_error()
        if err in ("tls", "connect", "refused"):
            return ("unavailable", err)
        return ("ok", None)

    # ---- strip index -----------------------------------------------------------------------
    def _index(self, ticket: Ticket | Priority) -> _Index:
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

    def _load_index(self, ticket: Ticket) -> _Index:
        cached = self._cached
        if cached is not None and self._clock() < cached[0]:
            return cached[1]
        doc = h.parse(self._client().get_text(_ARCHIVE_URL, priority=ticket, accept=_HTML))
        found: _Index = {}
        for link in doc.css("#middleContainer a"):
            url = h.attr_url(link, "href", _ARCHIVE_URL, _SITE_HOSTS)
            m = _STRIP_HREF.match(urlsplit(url).path) if url else None
            if m is None or int(m[1]) in defaults.XKCD_NO_IMAGE_STRIPS:
                continue
            found[int(m[1])] = (h.text(link), _iso_date(link.attributes.get("title") or ""))
        if not found:
            raise SourceError("parse_error", "xkcd archive page lists no strips")
        index = dict(sorted(found.items()))
        self._cached = (self._clock() + defaults.XKCD_INDEX_TTL_S, index)
        return index

    def _strips(self, volume: int, ticket: Ticket | Priority) -> list[int]:
        strips = [n for n in self._index(ticket) if _in_volume(n, volume) and n not in self._no_image]
        if not strips:
            raise SourceError("not_found", "xkcd has no such volume")
        return strips

    # ---- work / catalogue ------------------------------------------------------------------
    @staticmethod
    def _listing() -> Listing:
        return Listing(
            source_key=_WORK,
            title="xkcd",
            description=_DESCRIPTION,
            creator=_CREATOR,
            content_type="comic",
            original_language="en",
            languages=("en",),
            cover_url=defaults.XKCD_COVER_URL,
            source_url=_ARCHIVE_URL,
        )

    def _matches(self, query: str) -> bool:
        want = h.normalize_title(query).split()
        if not want:
            return False
        if all(tok == "xkcd" for tok in want):
            return True
        number = "".join(want).lstrip("#")
        index = self._index(Priority.INTERACTIVE)
        if number.isdecimal():  # also Arabic-Indic digits
            return int(number) in index
        return any(all(tok in h.normalize_title(title) for tok in want) for title, _ in index.values())

    def search(
        self, query: str, page: int, *, languages: Sequence[str], content_ratings: Sequence[str] | None = None
    ) -> SearchResult:
        english = "en" in {x.lower().split("-")[0] for x in languages}
        if page > 1 or not english or not self._matches(query):
            return SearchResult((), None)
        return SearchResult((self._listing(),), None)

    def latest(self, page: int, *, ticket: Ticket | None = None) -> SearchResult:
        """xkcd is one work, so its latest list is that work, on one page; it needs no request."""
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
        volumes: dict[int, list[tuple[int, str | None]]] = {}
        for n, (_, published) in self._index(ticket or Priority.INTERACTIVE).items():
            if n not in self._no_image:
                volumes.setdefault((n - 1) // defaults.XKCD_VOLUME_SIZE + 1, []).append((n, published))
        units = tuple(
            UnitMeta(
                source_key=f"v{volume}",
                title=f"#{(volume - 1) * defaults.XKCD_VOLUME_SIZE + 1}–#{strips[-1][0]}",
                number=str(volume),
                published_at=strips[-1][1],
                availability="available",
                page_count=len(strips),
            )
            for volume, strips in volumes.items()
        )
        return CatalogResult(units, complete=True)

    def resolve_url(self, url: str) -> str | None:
        try:
            parts = urlsplit(url.strip())
            port = parts.port
        except ValueError:
            return None
        if parts.scheme != "https" or (parts.hostname or "").lower() not in _SITE_HOSTS or port is not None:
            return None
        return _WORK if _STRIP_URL_PATH.match(parts.path) else None

    # ---- pages -----------------------------------------------------------------------------
    def page_descriptor(self, unit_key: str, *, ticket: Ticket) -> PageDescriptor:
        items = tuple(str(n) for n in self._strips(_volume(unit_key), ticket))
        return PageDescriptor(
            unit_key=unit_key,
            version=hashlib.sha256("\n".join(items).encode()).hexdigest()[:12],
            quality="orig",
            items=items,
            fetched_at=datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%S.000Z"),
        )

    def fetch_page(self, unit_key: str, desc: PageDescriptor, index: int, *, ticket: Ticket) -> FetchedImage:
        volume = _volume(unit_key)
        if not 0 <= index < len(desc.items):
            raise SourceError("not_found", f"page {index} out of range")
        item = desc.items[index]
        number = int(item) if item.isascii() and item.isdecimal() else 0
        if str(number) != item or not _in_volume(number, volume) or number in self._no_image:
            raise SourceError("not_found", "not a strip of this volume")
        url = self._images.get(number)
        if url is None:
            meta = self._client().get_json(f"{ORIGIN}/{number}/info.0.json", priority=ticket)
            raw = meta.get("img") if isinstance(meta, dict) else None
            url = _image_url(raw) if isinstance(raw, str) else None
            if url is None:
                if not isinstance(meta, dict):
                    raise SourceError("parse_error", "unexpected strip metadata")
                self._no_image.add(number)  # interactive: the next descriptor leaves it out
                raise SourceError("not_found", "this strip has no static image")
            self._images[number] = url
        res = self._client().get_bytes(
            url,
            priority=ticket,
            max_bytes=defaults.PAGE_MAX_BYTES,
            headers={"Referer": f"{ORIGIN}/{number}/"},
        )
        return FetchedImage(res.data, res.media_type)

    def fetch_cover(self, url: str, *, ticket: Ticket) -> FetchedImage:
        clean = _image_url(url)
        if clean is None:
            raise SourceError("forbidden_host", "cover is not an xkcd comic image")
        res = self._client().get_bytes(clean, priority=ticket, max_bytes=defaults.COVER_MAX_BYTES)
        return FetchedImage(*pad_to_shelf_shape(res.data, res.media_type))  # comic panels are wide

    # ---- not supported ---------------------------------------------------------------------
    def book_file(self, unit_key: str, *, ticket: Ticket | None = None) -> FileRef:
        raise SourceError("capability", "xkcd has no book files")

    def fetch_book(self, ref: FileRef, dest: Path, *, max_bytes: int, ticket: Ticket) -> int:
        raise SourceError("capability", "xkcd has no book files")
