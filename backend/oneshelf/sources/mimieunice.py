"""Mimi & Eunice by Nina Paley, CC BY-SA 3.0: short comic strips as page images.

One work (``source_key`` = ``mimi-eunice``). A unit is one month of posts, ``YYYY-MM``: the months come from the
site's post sitemap (one request), and a month's pages are the images of its posts, read through the site's
WordPress REST API, at the full size each strip links to. "Latest" is that one work, so it needs no feed request
(docs/source-ledger/mimieunice.md).
"""

from __future__ import annotations

import calendar
import hashlib
import re
from collections.abc import Callable, Mapping, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal
from urllib.parse import quote, unquote, urlsplit

from defusedxml import ElementTree as SafeET  # type: ignore[import-untyped]  # no stubs; same as epub.py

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

ORIGIN = "https://mimiandeunice.com"
_SITEMAP_URL = f"{ORIGIN}/wp-sitemap-posts-post-1.xml"
_SITEMAP_LOC = (
    "{http://www.sitemaps.org/schemas/sitemap/0.9}url/{http://www.sitemaps.org/schemas/sitemap/0.9}loc"
)
_WORK = "mimi-eunice"
_CREATOR = "Nina Paley"
_DESCRIPTION = "Small comic strips by Nina Paley about arguments, feelings, language and copying."
_UNIT = re.compile(r"^(20\d\d)-(0[1-9]|1[0-2])\Z")
_POST_PATH = re.compile(r"^/(20\d\d)/(0[1-9]|1[0-2])/(0[1-9]|[12]\d|3[01])/[^/]+/?\Z")
_PAGE_URL_PATH = re.compile(r"^/(?:about/?|20\d\d(?:/\d\d){0,2}(?:/[^/]+)?/?)?\Z")
_IMAGE_PATH = re.compile(r"^/wp-content/uploads/20\d\d/\d\d/[^/]+\.(?:png|jpe?g|gif)\Z", re.IGNORECASE)
_QUERY_WORDS = "mimi & and eunice nina paley"


def _check_work(key: str) -> None:
    if key != _WORK:
        raise SourceError("not_found", "unknown Mimi & Eunice work")


def _month(unit_key: str) -> tuple[int, int]:
    m = _UNIT.match(unit_key)
    if m is None:
        raise SourceError("not_found", "invalid Mimi & Eunice unit key")
    return int(m[1]), int(m[2])


def _image_path(raw: str | None) -> str | None:
    """The decoded path of an uploaded image on the site itself, else None."""
    url = h.clean_url(raw or "", ORIGIN + "/", defaults.MIMIEUNICE_HOSTS)
    path = unquote(urlsplit(url).path) if url else ""
    return path if _IMAGE_PATH.match(path) else None


def _posts_url(year: int, month: int, offset: int) -> str:
    """One page of a month's posts, oldest first. ``after`` and ``before`` are both exclusive."""
    previous = (year, month - 1) if month > 1 else (year - 1, 12)
    following = (year, month + 1) if month < 12 else (year + 1, 1)
    last = calendar.monthrange(*previous)[1]
    return (
        f"{ORIGIN}/wp-json/wp/v2/posts?per_page={defaults.MIMIEUNICE_API_PAGE_SIZE}&offset={offset}"
        f"&orderby=date&order=asc&after={previous[0]}-{previous[1]:02d}-{last}T23:59:59"
        f"&before={following[0]}-{following[1]:02d}-01T00:00:00&_fields=content"
    )


class MimiEuniceAdapter:
    info = SourceInfo(
        id="mimieunice",
        name="Mimi & Eunice",
        kinds=("comic",),
        languages=("en",),
        capabilities=frozenset({"search", "work", "catalog", "pages", "latest"}),
        homepage_url=f"{ORIGIN}/",
        attribution="Mimi & Eunice by Nina Paley — CC BY-SA 3.0",
        default_settings=defaults.SOURCE_DEFAULT_SETTINGS["mimieunice"],
        rating_scheme=None,
    )

    def __init__(self, http: HttpClientLike | None = None) -> None:
        self.host_classes: tuple[HostClass, ...] = h.build_host_classes(
            defaults.MIMIEUNICE_HOSTS, defaults.MIMIEUNICE_CLASSES
        )
        self._http = http
        self._stack: HttpStack | None = None

    # ---- plumbing --------------------------------------------------------------------------
    def configure(self, settings: Mapping[str, object]) -> None:
        if settings:
            raise ValueError("Mimi & Eunice has no settings")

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
            raise SourceError("unavailable", "Mimi & Eunice has no HTTP client bound")
        return self._http

    def status(self) -> tuple[Literal["ok", "unavailable"], str | None]:
        if self._http is None:
            return ("unavailable", "no HTTP client bound")
        err = self._http.last_transport_error()
        if err in ("tls", "connect", "refused"):
            return ("unavailable", err)
        return ("ok", None)

    # ---- work / catalogue ------------------------------------------------------------------
    @staticmethod
    def _listing() -> Listing:
        return Listing(
            source_key=_WORK,
            title="Mimi & Eunice",
            alt_titles=("Mimi and Eunice",),
            description=_DESCRIPTION,
            creator=_CREATOR,
            content_type="comic",
            original_language="en",
            languages=("en",),
            cover_url=defaults.MIMIEUNICE_COVER_URL,
            source_url=f"{ORIGIN}/",
        )

    def search(
        self, query: str, page: int, *, languages: Sequence[str], content_ratings: Sequence[str] | None = None
    ) -> SearchResult:
        english = "en" in {x.lower().split("-")[0] for x in languages}
        words = h.normalize_title(_QUERY_WORDS).split()
        matches = all(tok in words for tok in h.normalize_title(query).split())
        if page > 1 or not english or not matches:
            return SearchResult((), None)
        return SearchResult((self._listing(),), None)

    def latest(self, page: int, *, ticket: Ticket | None = None) -> SearchResult:
        """The source is one work, so its latest list is that work, on one page; it needs no request."""
        return SearchResult((self._listing(),) if page == 1 else (), None)

    def get_work(self, source_key: str) -> WorkMeta:
        _check_work(source_key)
        base = self._listing()
        return WorkMeta(
            source_key=base.source_key,
            title=base.title,
            alt_titles=base.alt_titles,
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
        body = self._client().get_text(
            _SITEMAP_URL, priority=ticket or Priority.INTERACTIVE, accept="application/xml"
        )
        try:
            locs = [el.text or "" for el in SafeET.fromstring(body.encode()).findall(_SITEMAP_LOC)]
        except (SafeET.ParseError, ValueError) as e:  # defusedxml's errors subclass ValueError
            raise SourceError("parse_error", "the Mimi & Eunice sitemap is not readable XML") from e
        newest_day: dict[tuple[str, str], str] = {}
        for loc in locs:
            m = _POST_PATH.match(urlsplit(loc.strip()).path)
            if m is not None:
                month = (m[1], m[2])
                newest_day[month] = max(m[3], newest_day.get(month, ""))
        if not newest_day:
            raise SourceError("parse_error", "no posts in the Mimi & Eunice sitemap")
        units = tuple(
            UnitMeta(
                source_key=f"{year}-{month}",
                title=f"{calendar.month_name[int(month)]} {year}",
                number=str(number),
                published_at=f"{year}-{month}-{day}T00:00:00.000Z",
                availability="available",
            )
            for number, ((year, month), day) in enumerate(sorted(newest_day.items()), start=1)
        )
        return CatalogResult(units, complete=True)

    def resolve_url(self, url: str) -> str | None:
        try:
            parts = urlsplit(url.strip())
            port = parts.port
        except ValueError:
            return None
        if parts.scheme != "https" or (parts.hostname or "").lower() not in defaults.MIMIEUNICE_HOSTS:
            return None
        return _WORK if port is None and _PAGE_URL_PATH.match(parts.path) else None

    # ---- pages -----------------------------------------------------------------------------
    def _post_bodies(self, year: int, month: int, ticket: Ticket) -> list[str]:
        out: list[str] = []
        size = defaults.MIMIEUNICE_API_PAGE_SIZE
        for offset in range(0, defaults.MIMIEUNICE_MONTH_MAX_POSTS, size):
            posts = self._client().get_json(_posts_url(year, month, offset), priority=ticket)
            try:
                out.extend(str(post["content"]["rendered"]) for post in posts)
            except (KeyError, TypeError) as e:
                raise SourceError("parse_error", "unexpected Mimi & Eunice post list") from e
            if len(posts) < size:
                break
        return out

    def page_descriptor(self, unit_key: str, *, ticket: Ticket) -> PageDescriptor:
        items: dict[str, None] = {}  # ordered, each file once: one post repeats a month's strips
        for body in self._post_bodies(*_month(unit_key), ticket):
            for img in h.parse(body).css("img"):
                link = img.parent
                full = link.attributes.get("href") if link is not None and link.tag == "a" else None
                path = _image_path(full) or _image_path(img.attributes.get("src"))
                if path and path.rsplit("/", 1)[1] not in defaults.MIMIEUNICE_SKIP_IMAGES:
                    items[path] = None
        if not items:
            raise SourceError("not_found", "no Mimi & Eunice strips in this month")
        return PageDescriptor(
            unit_key=unit_key,
            version=hashlib.sha256("\n".join(items).encode()).hexdigest()[:12],
            quality="orig",
            items=tuple(items),
            fetched_at=datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%S.000Z"),
        )

    def fetch_page(self, unit_key: str, desc: PageDescriptor, index: int, *, ticket: Ticket) -> FetchedImage:
        _month(unit_key)
        if not 0 <= index < len(desc.items):
            raise SourceError("not_found", f"page {index} out of range")
        item = desc.items[index]
        if not _IMAGE_PATH.match(item):
            raise SourceError("forbidden_host", "not a Mimi & Eunice image")
        res = self._client().get_bytes(
            ORIGIN + quote(item),
            priority=ticket,
            max_bytes=defaults.PAGE_MAX_BYTES,
            headers={"Referer": f"{ORIGIN}/"},
        )
        return FetchedImage(res.data, res.media_type)

    def fetch_cover(self, url: str, *, ticket: Ticket) -> FetchedImage:
        path = _image_path(url)
        if path is None:
            raise SourceError("forbidden_host", "cover is not a Mimi & Eunice image")
        res = self._client().get_bytes(
            ORIGIN + quote(path), priority=ticket, max_bytes=defaults.COVER_MAX_BYTES
        )
        return FetchedImage(*pad_to_shelf_shape(res.data, res.media_type))  # strips are wide

    # ---- not supported ---------------------------------------------------------------------
    def book_file(self, unit_key: str, *, ticket: Ticket | None = None) -> FileRef:
        raise SourceError("capability", "Mimi & Eunice has no book files")

    def fetch_book(self, ref: FileRef, dest: Path, *, max_bytes: int, ticket: Ticket) -> int:
        raise SourceError("capability", "Mimi & Eunice has no book files")
