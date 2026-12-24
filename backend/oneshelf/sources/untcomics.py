"""UNT Digital Library, Government Comics: U.S. government comics (public domain) read as page images.

The comics offered are a checked list (``untcomics_works``): one work per pamphlet, and one work for PS Magazine
whose units are its issues. Search and latest need no request. A unit's pages are the pictures its IIIF
Presentation manifest lists, fetched from the library's IIIF image server (docs/source-ledger/untcomics.md).
"""

from __future__ import annotations

import hashlib
import json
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
from oneshelf.sources.untcomics_works import PS_ISSUES, PS_KEY, PS_PUBLISHER, PS_TITLE, WORKS, Work

ORIGIN = "https://digital.library.unt.edu"
_ARK = "ark:/67531"
_ARK_PATH = re.compile(r"^/ark:/67531/(metadc[0-9]+)(?:/m1/[0-9]+)?/?$")
_PAGE = re.compile(r"^m1/[0-9]+$")
_SERVICE = re.compile(rf"^{re.escape(ORIGIN)}/iiif/{_ARK}/(metadc[0-9]+)/(m1/[0-9]+)$")
_COVER_PATH = re.compile(
    rf"^/iiif/{_ARK}/metadc[0-9]+/m1/1/full/{defaults.UNTCOMICS_COVER_WIDTH},/0/default\.jpg$"
)
_NOTE = (
    "A work of the U.S. government, public domain in the United States. Scanned by the UNT Digital Library."
)

_PS = Work(PS_KEY, PS_TITLE, PS_PUBLISHER, PS_ISSUES[-1].published[:4])
_WORKS = {w.key: w for w in (*WORKS, _PS)}
_ISSUES = {i.key: i for i in PS_ISSUES}
_UNITS = {w.key for w in WORKS} | set(_ISSUES)


def host_classes_from_defaults() -> tuple[HostClass, ...]:
    return h.build_host_classes(defaults.UNTCOMICS_HOSTS, defaults.UNTCOMICS_CLASSES)


def _work(key: str) -> Work:
    work = _WORKS.get(key)
    if work is None:
        raise SourceError("not_found", "unknown UNT government comic")
    return work


def _check_unit(unit_key: str) -> None:
    if unit_key not in _UNITS:
        raise SourceError("not_found", "unknown UNT government comic")


def _cover_url(key: str) -> str:
    ark = PS_ISSUES[-1].key if key == PS_KEY else key
    return f"{ORIGIN}/iiif/{_ARK}/{ark}/m1/1/full/{defaults.UNTCOMICS_COVER_WIDTH},/0/default.jpg"


def _record_url(ark: str) -> str:
    return f"{ORIGIN}/{_ARK}/{ark}/"


def _listing(work: Work) -> Listing:
    return Listing(
        source_key=work.key,
        title=work.title,
        description=f"{work.publisher}, {work.year}. {_NOTE}",
        creator=work.publisher,
        content_type="comic",
        original_language="en",
        languages=("en",),
        cover_url=_cover_url(work.key),
        source_url=f"{ORIGIN}/explore/collections/GOVCOM/" if work.key == PS_KEY else _record_url(work.key),
    )


class UntComicsAdapter:
    info = SourceInfo(
        id="untcomics",
        name="US Government Comics (UNT)",
        kinds=("comic",),
        languages=("en",),
        capabilities=frozenset({"search", "work", "catalog", "pages", "latest"}),
        homepage_url=f"{ORIGIN}/explore/collections/GOVCOM/",
        attribution="UNT Libraries Government Documents Department — UNT Digital Library",
        default_settings=defaults.SOURCE_DEFAULT_SETTINGS["untcomics"],
        rating_scheme=None,
        book_format=None,
    )

    def __init__(self, http: HttpClientLike | None = None) -> None:
        self.host_classes: tuple[HostClass, ...] = host_classes_from_defaults()
        self._http = http
        self._stack: HttpStack | None = None

    # ---- plumbing --------------------------------------------------------------------------
    def configure(self, settings: Mapping[str, object]) -> None:
        if settings:
            raise ValueError("UNT Government Comics has no settings")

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
            raise SourceError("unavailable", "UNT Government Comics has no HTTP client bound")
        return self._http

    def status(self) -> tuple[Literal["ok", "unavailable"], str | None]:
        if self._http is None:
            return ("unavailable", "no HTTP client bound")
        err = self._http.last_transport_error()
        if err in ("tls", "connect"):
            return ("unavailable", err)
        return ("ok", None)

    # ---- work / catalogue ------------------------------------------------------------------
    def search(
        self, query: str, page: int, *, languages: Sequence[str], content_ratings: Sequence[str] | None = None
    ) -> SearchResult:
        if "en" not in languages:
            return SearchResult((), None)
        want = h.normalize_title(query).split()
        found = [
            w
            for w in _WORKS.values()
            if all(tok in h.normalize_title(f"{w.title} {w.publisher}") for tok in want)
        ]
        return self._paged(found, page)

    def latest(self, page: int, *, ticket: Ticket | None = None) -> SearchResult:
        return self._paged(sorted(_WORKS.values(), key=lambda w: w.year, reverse=True), page)

    @staticmethod
    def _paged(works: Sequence[Work], page: int) -> SearchResult:
        size = defaults.UNTCOMICS_PAGE_SIZE
        start = (max(page, 1) - 1) * size
        more = len(works) > start + size
        return SearchResult(
            tuple(_listing(w) for w in works[start : start + size]), page + 1 if more else None
        )

    def get_work(self, source_key: str) -> WorkMeta:
        base = _listing(_work(source_key))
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
        work = _work(source_key)
        if language != "en":
            return CatalogResult((), complete=True)
        if work.key == PS_KEY:
            units = tuple(
                UnitMeta(
                    source_key=i.key,
                    title=f"Issue {i.number}",
                    number=str(i.number),
                    published_at=i.published,
                    availability="available",
                )
                for i in PS_ISSUES
            )
        else:
            units = (
                UnitMeta(
                    source_key=work.key,
                    title=work.title,
                    unit_type="one_shot",
                    published_at=work.year,
                    availability="available",
                ),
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
        if (parts.hostname or "").lower() not in defaults.UNTCOMICS_HOSTS:
            return None
        m = _ARK_PATH.match(parts.path)
        if m is None or m.group(1) not in _UNITS:
            return None
        return PS_KEY if m.group(1) in _ISSUES else m.group(1)

    # ---- pages -----------------------------------------------------------------------------
    def page_descriptor(self, unit_key: str, *, ticket: Ticket) -> PageDescriptor:
        _check_unit(unit_key)
        text = self._client().get_text(
            f"{_record_url(unit_key)}manifest/", priority=ticket, accept="application/json"
        )
        try:
            canvases = [c for s in json.loads(text)["sequences"] for c in s["canvases"]]
            services = [str(c["images"][0]["resource"]["service"]["@id"]) for c in canvases]
        except (ValueError, KeyError, IndexError, TypeError) as exc:
            raise SourceError("parse_error", "UNT manifest is not the expected IIIF shape") from exc
        items = tuple(m.group(2) for s in services if (m := _SERVICE.match(s)) and m.group(1) == unit_key)
        if not items or len(items) != len(services):
            raise SourceError("unavailable", "UNT manifest lists no readable pages")
        return PageDescriptor(
            unit_key=unit_key,
            version=hashlib.sha256("\n".join(items).encode()).hexdigest()[:12],
            quality="orig",
            items=items,
            fetched_at=datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%S.000Z"),
        )

    def fetch_page(self, unit_key: str, desc: PageDescriptor, index: int, *, ticket: Ticket) -> FetchedImage:
        _check_unit(unit_key)
        if not 0 <= index < len(desc.items):
            raise SourceError("not_found", f"page {index} out of range")
        item = desc.items[index]
        if not _PAGE.match(item):
            raise SourceError("forbidden_host", "not a UNT page")
        res = self._client().get_bytes(
            f"{ORIGIN}/iiif/{_ARK}/{unit_key}/{item}/full/max/0/default.jpg",
            priority=ticket,
            max_bytes=defaults.PAGE_MAX_BYTES,
        )
        return FetchedImage(res.data, res.media_type)

    def fetch_cover(self, url: str, *, ticket: Ticket) -> FetchedImage:
        clean = h.clean_url(url, ORIGIN + "/", defaults.UNTCOMICS_HOSTS)
        if clean is None or not _COVER_PATH.match(urlsplit(clean).path):
            raise SourceError("forbidden_host", "not a UNT cover")
        res = self._client().get_bytes(clean, priority=ticket, max_bytes=defaults.COVER_MAX_BYTES)
        # some booklets are landscape: a margin, so the shelf does not crop the picture
        return FetchedImage(*pad_to_shelf_shape(res.data, res.media_type))

    # ---- not supported ---------------------------------------------------------------------
    def book_file(self, unit_key: str, *, ticket: Ticket | None = None) -> FileRef:
        raise SourceError("capability", "UNT Government Comics has no book files")

    def fetch_book(self, ref: FileRef, dest: Path, *, max_bytes: int, ticket: Ticket) -> int:
        raise SourceError("capability", "UNT Government Comics has no book files")
