"""David Revoy's comics other than Pepper&Carrot, CC BY or CC BY-SA 4.0: page images.

Two works: ``mini-fantasy-theater`` (the posts tagged ``minifantasytheater``) and ``short-comics`` (his other CC
webcomic posts). A unit is one blog post, ``article{id}/{slug}``. The index is the site's ``/tag/webcomic``
listing, which shows each post's tags: only posts tagged ``cc-by`` or ``cc-by-sa`` are kept, and Pepper&Carrot
posts (the ``peppercarrot`` source) and sketches are left out. It is kept in memory for ``REVOY_INDEX_TTL_S``.
A post's pages are the images under ``/data/images/``; its licence line is checked again then. The site's
thumbnail script is disallowed by robots.txt and never fetched (docs/source-ledger/revoy.md).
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
from urllib.parse import parse_qs, quote, unquote, urlsplit

from oneshelf.core.coverpad import crop_top_to_shelf_shape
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

ORIGIN = "https://www.davidrevoy.com"
_TAG_URL = f"{ORIGIN}/tag/webcomic"
_HTML = "text/html"
_CREATOR = "David Revoy"
_MFT = "mini-fantasy-theater"
_SHORT = "short-comics"
_MFT_TAG = "minifantasytheater"
# work key -> title, description, cover, page it is listed on
_WORKS = {
    _MFT: (
        "MiniFantasyTheater",
        "Short fantasy comic strips by David Revoy.",
        defaults.REVOY_MFT_COVER_URL,
        f"{ORIGIN}/tag/minifantasytheater",
    ),
    _SHORT: (
        "Short comics by David Revoy",
        "David Revoy's stand-alone comics, outside Pepper&Carrot and MiniFantasyTheater.",
        defaults.REVOY_SHORT_COVER_URL,
        f"{ORIGIN}/categorie2/webcomics",
    ),
}
_UNIT = re.compile(r"^article\d+/(?!show\Z)[a-z0-9_-]+\Z")  # robots.txt disallows */show
_POST_PATH = re.compile(r"^/(article\d+/(?!show\Z)[a-z0-9_-]+)\Z")
_IMG_PATH = re.compile(
    r"^/data/images/(?:[A-Za-z0-9._-]+/)*[A-Za-z0-9._-]+\.(?:png|jpe?g|gif)\Z", re.IGNORECASE
)
_LICENSE = re.compile(r"^https?://creativecommons\.org/licenses/(?:by|by-sa)/[34]\.0/")
_ANY_LICENSE = "creativecommons.org/licenses/"
_MONTHS = (
    "january", "february", "march", "april", "may", "june",
    "july", "august", "september", "october", "november", "december",
)  # fmt: skip
_DATE = re.compile(r"\b(\d{1,2}) ([a-z]+) (\d{4})\b")


@dataclass(frozen=True)
class _Post:
    work: str
    key: str  # "article1192/profit-strategy"
    title: str
    published_at: str | None


def _published(raw: str) -> str | None:
    m = _DATE.search(raw.lower())
    if m is None or m[2] not in _MONTHS:
        return None
    try:
        when = datetime(int(m[3]), _MONTHS.index(m[2]) + 1, int(m[1]))
    except ValueError:
        return None
    return f"{when:%Y-%m-%d}T00:00:00.000Z"


def _image_path(raw: str | None) -> str | None:
    """The path of an image file under ``/data/images/`` on the site, else None. A thumbnail address (its
    script is disallowed) gives the path of the image it was made from."""
    url = h.clean_url(raw or "", ORIGIN + "/", defaults.REVOY_HOSTS)
    if url is None:
        return None
    parts = urlsplit(url)
    if parts.path.endswith("/plxthumbnailer.php"):
        inner = parse_qs(parts.query).get("src", [""])[0]
        return None if "plxthumbnailer" in inner else _image_path(inner)
    path = unquote(parts.path)
    return path if _IMG_PATH.match(path) and ".." not in path else None


def _check_work(key: str) -> None:
    if key not in _WORKS:
        raise SourceError("not_found", "unknown David Revoy work")


class RevoyAdapter:
    info = SourceInfo(
        id="revoy",
        name="David Revoy",
        kinds=("comic",),
        languages=("en",),
        capabilities=frozenset({"search", "work", "catalog", "pages", "latest"}),
        homepage_url=f"{ORIGIN}/",
        attribution="Comics by David Revoy — CC BY 4.0 / CC BY-SA 4.0 (AI derivation prohibited)",
        default_settings=defaults.SOURCE_DEFAULT_SETTINGS["revoy"],
        rating_scheme=None,
        book_format=None,
    )

    def __init__(
        self, http: HttpClientLike | None = None, *, clock: Callable[[], float] = time.monotonic
    ) -> None:
        self.host_classes: tuple[HostClass, ...] = h.build_host_classes(
            defaults.REVOY_HOSTS, defaults.REVOY_CLASSES
        )
        self._http = http
        self._stack: HttpStack | None = None
        self._clock = clock
        self._cached: tuple[float, tuple[_Post, ...]] | None = None  # (expiry, posts oldest first)
        self._index_lock = threading.Lock()  # single-flight for the listing
        self._index_holder: Ticket | None = None

    # ---- plumbing --------------------------------------------------------------------------
    def configure(self, settings: Mapping[str, object]) -> None:
        if settings:
            raise ValueError("David Revoy has no settings")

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
            raise SourceError("unavailable", "David Revoy has no HTTP client bound")
        return self._http

    def status(self) -> tuple[Literal["ok", "unavailable"], str | None]:
        if self._http is None:
            return ("unavailable", "no HTTP client bound")
        err = self._http.last_transport_error()
        if err in ("tls", "connect", "refused"):
            return ("unavailable", err)
        return ("ok", None)

    def _doc(self, url: str, ticket: Ticket) -> h.HTMLParser:
        return h.parse(self._client().get_text(url, priority=ticket, accept=_HTML))

    # ---- post index ------------------------------------------------------------------------
    def _index(self, ticket: Ticket | Priority) -> tuple[_Post, ...]:
        """The post list, fetched once however many callers want it. A caller that has to wait raises the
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

    def _load_index(self, ticket: Ticket) -> tuple[_Post, ...]:
        cached = self._cached
        if cached is not None and self._clock() < cached[0]:
            return cached[1]
        found: dict[str, _Post] = {}
        url = _TAG_URL
        for page in range(1, defaults.REVOY_MAX_LIST_PAGES + 1):
            doc = self._doc(url, ticket)
            for figure in doc.css("figure.thumbnail"):
                post = self._post(figure)
                if post is not None:
                    found.setdefault(post.key, post)
            url = f"{_TAG_URL}/page{page + 1}"
            link = doc.css_first("nav.pagination span.p_next a")
            if h.attr_url(link, "href", _TAG_URL, defaults.REVOY_HOSTS) != url:
                break
        if not found:
            raise SourceError("parse_error", "the David Revoy listing shows no comics")
        posts = tuple(reversed(found.values()))  # the site lists the newest first
        self._cached = (self._clock() + defaults.REVOY_INDEX_TTL_S, posts)
        return posts

    @staticmethod
    def _post(figure: h.Node) -> _Post | None:
        tags = {(a.attributes.get("href") or "").rsplit("/", 1)[-1] for a in figure.css("div.tagbox a")}
        link = figure.css_first("figcaption a")
        href = h.attr_url(link, "href", _TAG_URL, defaults.REVOY_HOSTS)
        m = _POST_PATH.match(urlsplit(href).path) if href else None
        img = figure.css_first("img")
        image = _image_path(img.attributes.get("src") if img is not None else None)
        if m is None or not tags & {"cc-by", "cc-by-sa"} or tags & set(defaults.REVOY_SKIP_TAGS):
            return None
        if image is not None and "pepper" in image.lower():
            return None  # Pepper&Carrot episodes and mini comics
        title = h.text(link)
        date = _published(h.text(figure.css_first("span.detail")))
        return _Post(_MFT if _MFT_TAG in tags else _SHORT, m[1], title, date)

    # ---- work / catalogue ------------------------------------------------------------------
    @staticmethod
    def _listing(key: str) -> Listing:
        title, description, cover, url = _WORKS[key]
        return Listing(
            source_key=key,
            title=title,
            description=description,
            creator=_CREATOR,
            content_type="comic",
            original_language="en",
            languages=("en",),
            cover_url=cover,
            source_url=url,
        )

    def search(
        self, query: str, page: int, *, languages: Sequence[str], content_ratings: Sequence[str] | None = None
    ) -> SearchResult:
        want = h.normalize_title(query).split()
        if page > 1 or not want or "en" not in {x.lower().split("-")[0] for x in languages}:
            return SearchResult((), None)
        items = []
        for key, (title, *_rest) in _WORKS.items():
            about = h.normalize_title(f"{title} {_CREATOR}")
            if all(tok in about for tok in want) or any(
                p.work == key and all(tok in h.normalize_title(p.title) for tok in want)
                for p in self._index(Priority.INTERACTIVE)
            ):
                items.append(self._listing(key))
        return SearchResult(tuple(items), None)

    def latest(self, page: int, *, ticket: Ticket | None = None) -> SearchResult:
        """The two works, on one page; it needs no request."""
        return SearchResult(tuple(self._listing(k) for k in _WORKS) if page == 1 else (), None)

    def get_work(self, source_key: str) -> WorkMeta:
        _check_work(source_key)
        base = self._listing(source_key)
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
        posts = [p for p in self._index(ticket or Priority.INTERACTIVE) if p.work == source_key]
        units = tuple(
            UnitMeta(
                source_key=p.key,
                title=p.title,
                number=str(number),
                published_at=p.published_at,
                availability="available",
            )
            for number, p in enumerate(posts, start=1)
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
        if (parts.hostname or "").lower() not in defaults.REVOY_HOSTS:
            return None
        path = parts.path.rstrip("/")
        for key, (*_rest, page) in _WORKS.items():
            if path == urlsplit(page).path:
                return key
        return None

    # ---- pages -----------------------------------------------------------------------------
    def page_descriptor(self, unit_key: str, *, ticket: Ticket) -> PageDescriptor:
        if not _UNIT.match(unit_key):
            raise SourceError("not_found", "invalid David Revoy unit key")
        url = f"{ORIGIN}/{unit_key}"
        doc = self._doc(url, ticket)
        licences = [
            href for a in doc.css("div.artfoot a") if _ANY_LICENSE in (href := a.attributes.get("href") or "")
        ]
        if not licences or not all(_LICENSE.match(href) for href in licences):
            raise SourceError("unavailable", "this post is not CC BY or CC BY-SA")
        items: dict[str, None] = {}  # ordered, each file once
        for img in doc.css("article div.content img"):
            link = img.parent
            full = link.attributes.get("href") if link is not None and link.tag == "a" else None
            path = _image_path(full) or _image_path(img.attributes.get("src"))
            if path:
                items[path] = None
        if not items:
            raise SourceError("unavailable", "this post has no comic image")
        return PageDescriptor(
            unit_key=unit_key,
            version=hashlib.sha256("\n".join(items).encode()).hexdigest()[:12],
            quality="orig",
            items=tuple(items),
            fetched_at=datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%S.000Z"),
        )

    def fetch_page(self, unit_key: str, desc: PageDescriptor, index: int, *, ticket: Ticket) -> FetchedImage:
        if not _UNIT.match(unit_key):
            raise SourceError("not_found", "invalid David Revoy unit key")
        if not 0 <= index < len(desc.items):
            raise SourceError("not_found", f"page {index} out of range")
        item = desc.items[index]
        if _image_path(ORIGIN + quote(item)) != item:
            raise SourceError("forbidden_host", "not a David Revoy image")
        res = self._client().get_bytes(
            ORIGIN + quote(item),
            priority=ticket,
            max_bytes=defaults.PAGE_MAX_BYTES,
            headers={"Referer": f"{ORIGIN}/{unit_key}"},
        )
        return FetchedImage(res.data, res.media_type)

    def fetch_cover(self, url: str, *, ticket: Ticket) -> FetchedImage:
        path = _image_path(url)
        if path is None or urlsplit(url).query:
            raise SourceError("forbidden_host", "cover is not a David Revoy image")
        res = self._client().get_bytes(
            ORIGIN + quote(path), priority=ticket, max_bytes=defaults.COVER_MAX_BYTES
        )
        return FetchedImage(*crop_top_to_shelf_shape(res.data, res.media_type))  # strips: tall or wide

    # ---- not supported ---------------------------------------------------------------------
    def book_file(self, unit_key: str, *, ticket: Ticket | None = None) -> FileRef:
        raise SourceError("capability", "David Revoy has no book files")

    def fetch_book(self, ref: FileRef, dest: Path, *, max_bytes: int, ticket: Ticket) -> int:
        raise SourceError("capability", "David Revoy has no book files")
