"""Diesel Sweeties by Richard Stevens 3, CC BY-NC 2.5: the 2000-2008 strips as page images, unaltered.

One work (``source_key`` = ``dieselsweeties``); a unit ``v{n}`` is strips ``(n-1)*100+1 .. n*100``, ending at
``DIESELSWEETIES_LAST_STRIP``, the last strip of 2008. The numbering is fixed, so the volume list needs no
request. A page's item is its strip number; the image address is read from ``/archive/{n}`` when that page is
fetched (docs/source-ledger/dieselsweeties.md).
"""

from __future__ import annotations

import hashlib
import re
from collections.abc import Callable, Mapping, Sequence
from datetime import UTC, datetime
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
    SearchResult,
    SourceError,
    SourceInfo,
    Ticket,
    UnitMeta,
    WorkMeta,
)
from oneshelf.sources.http import HttpStack

ORIGIN = "https://www.dieselsweeties.com"
_HTML = "text/html"
_WORK = "dieselsweeties"
_TITLE = "Diesel Sweeties"
_CREATOR = "Richard Stevens 3"
_DESCRIPTION = "A pixel art webcomic about robots and people. Strips from 2000 to 2008."
_LINK_HOSTS = (*defaults.DIESELSWEETIES_HOSTS, "dieselsweeties.com")  # the site links both forms
_UNIT = re.compile(r"^v([1-9][0-9]?)\Z")
_SITE_PATH = re.compile(r"^/(?:comics/?|archive/([1-9][0-9]{0,3})/?)?\Z")
_IMG_PATH = re.compile(r"^/hstrips(?:/\d){4}/(\d{5})\.(?:png|jpe?g|gif)\Z", re.IGNORECASE)


def _check_work(key: str) -> None:
    if key != _WORK:
        raise SourceError("not_found", "unknown Diesel Sweeties work")


def _volume(unit_key: str) -> range:
    m = _UNIT.match(unit_key)
    first = (int(m[1]) - 1) * defaults.DIESELSWEETIES_VOLUME_SIZE + 1 if m else 0
    if not 1 <= first <= defaults.DIESELSWEETIES_LAST_STRIP:
        raise SourceError("not_found", "invalid Diesel Sweeties unit key")
    end = first + defaults.DIESELSWEETIES_VOLUME_SIZE - 1
    return range(first, min(end, defaults.DIESELSWEETIES_LAST_STRIP) + 1)


def _image(raw: str | None) -> tuple[str, int] | None:
    """The address and strip number of a licensed strip image, or None for anything else."""
    url = h.clean_url(raw or "", ORIGIN + "/", defaults.DIESELSWEETIES_HOSTS)
    m = _IMG_PATH.match(urlsplit(url).path) if url else None
    if url is None or m is None or not 1 <= int(m[1]) <= defaults.DIESELSWEETIES_LAST_STRIP:
        return None
    return url, int(m[1])


class DieselSweetiesAdapter:
    info = SourceInfo(
        id=_WORK,
        name=_TITLE,
        kinds=("comic",),
        languages=("en",),
        capabilities=frozenset({"search", "work", "catalog", "pages", "latest"}),
        homepage_url=f"{ORIGIN}/",
        attribution=f"{_TITLE} by {_CREATOR} — CC BY-NC 2.5",
        default_settings=defaults.SOURCE_DEFAULT_SETTINGS["dieselsweeties"],
        rating_scheme=None,
        book_format=None,
    )

    def __init__(self, http: HttpClientLike | None = None) -> None:
        self.host_classes: tuple[HostClass, ...] = h.build_host_classes(
            defaults.DIESELSWEETIES_HOSTS, defaults.DIESELSWEETIES_CLASSES
        )
        self._http = http
        self._stack: HttpStack | None = None
        self._images: dict[int, str] = {}  # strip number -> image URL (a few thousand short strings at most)

    # ---- plumbing --------------------------------------------------------------------------
    def configure(self, settings: Mapping[str, object]) -> None:
        if settings:
            raise ValueError("Diesel Sweeties has no settings")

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
            raise SourceError("unavailable", "Diesel Sweeties has no HTTP client bound")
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
            title=_TITLE,
            description=_DESCRIPTION,
            creator=_CREATOR,
            content_type="comic",
            original_language="en",
            languages=("en",),
            cover_url=defaults.DIESELSWEETIES_COVER_URL,
            source_url=f"{ORIGIN}/archive/1",
        )

    def search(
        self, query: str, page: int, *, languages: Sequence[str], content_ratings: Sequence[str] | None = None
    ) -> SearchResult:
        want = h.normalize_title(query).split()
        if page > 1 or not want or "en" not in {x.lower().split("-")[0] for x in languages}:
            return SearchResult((), None)
        about = h.normalize_title(f"{_TITLE} {_CREATOR}").split()
        return SearchResult((self._listing(),) if all(tok in about for tok in want) else (), None)

    def latest(self, page: int, *, ticket: Ticket | None = None) -> SearchResult:
        """One finished range of one work, so its latest list is that work; it needs no request."""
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
        size = defaults.DIESELSWEETIES_VOLUME_SIZE
        volumes = [_volume(f"v{n}") for n in range(1, (defaults.DIESELSWEETIES_LAST_STRIP - 1) // size + 2)]
        units = tuple(
            UnitMeta(
                source_key=f"v{n}",
                title=f"#{strips[0]}–#{strips[-1]}",
                number=str(n),
                published_at=None,  # the archive pages carry no date
                availability="available",
                page_count=len(strips),
            )
            for n, strips in enumerate(volumes, 1)
        )
        return CatalogResult(units, complete=True)

    def resolve_url(self, url: str) -> str | None:
        try:
            parts = urlsplit(url.strip())
            port = parts.port
        except ValueError:
            return None
        if parts.scheme != "https" or port is not None or (parts.hostname or "").lower() not in _LINK_HOSTS:
            return None
        m = _SITE_PATH.match(parts.path)
        if m is None or (m[1] is not None and int(m[1]) > defaults.DIESELSWEETIES_LAST_STRIP):
            return None
        return _WORK

    # ---- pages -----------------------------------------------------------------------------
    def page_descriptor(self, unit_key: str, *, ticket: Ticket) -> PageDescriptor:
        items = tuple(str(n) for n in _volume(unit_key))
        return PageDescriptor(
            unit_key=unit_key,
            version=hashlib.sha256("\n".join(items).encode()).hexdigest()[:12],
            quality="orig",
            items=items,
            fetched_at=datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%S.000Z"),
        )

    def fetch_page(self, unit_key: str, desc: PageDescriptor, index: int, *, ticket: Ticket) -> FetchedImage:
        strips = _volume(unit_key)
        if not 0 <= index < len(desc.items):
            raise SourceError("not_found", f"page {index} out of range")
        item = desc.items[index]
        number = int(item) if item.isascii() and item.isdecimal() else 0
        if str(number) != item or number not in strips:
            raise SourceError("not_found", "not a strip of this volume")
        post = f"{ORIGIN}/archive/{number}"
        url = self._images.get(number)
        if url is None:
            doc = h.parse(self._client().get_text(post, priority=ticket, accept=_HTML))
            for img in doc.css("img"):
                found = _image(img.attributes.get("src"))
                if found is not None and found[1] == number:
                    url = found[0]
                    break
            if url is None:
                raise SourceError("unavailable", "this page has no comic image")
            self._images[number] = url
        res = self._client().get_bytes(
            url, priority=ticket, max_bytes=defaults.PAGE_MAX_BYTES, headers={"Referer": post}
        )
        return FetchedImage(res.data, res.media_type)

    def fetch_cover(self, url: str, *, ticket: Ticket) -> FetchedImage:
        found = _image(url)
        if found is None:
            raise SourceError("forbidden_host", "cover is not a licensed Diesel Sweeties strip")
        res = self._client().get_bytes(found[0], priority=ticket, max_bytes=defaults.COVER_MAX_BYTES)
        return FetchedImage(*pad_to_shelf_shape(res.data, res.media_type))  # strips are not book-shaped

    # ---- not supported ---------------------------------------------------------------------
    def book_file(self, unit_key: str, *, ticket: Ticket | None = None) -> FileRef:
        raise SourceError("capability", "Diesel Sweeties has no book files")

    def fetch_book(self, ref: FileRef, dest: Path, *, max_bytes: int, ticket: Ticket) -> int:
        raise SourceError("capability", "Diesel Sweeties has no book files")
