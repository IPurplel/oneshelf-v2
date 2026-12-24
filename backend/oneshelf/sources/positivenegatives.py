"""PositiveNegatives: non-fiction comics about human rights and migration, CC BY-NC-ND 4.0; page images.

The comics offered are a checked list (``positivenegatives_works``), one work per language edition; a unit is the
path of a story page under ``/story/`` and its pages are the pictures that page shows, in its order, fetched as
uploaded (no-derivatives licence: nothing is re-encoded). Search and latest need no request. Everything is on
``positivenegatives.org`` (docs/source-ledger/positivenegatives.md).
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
from oneshelf.sources.positivenegatives_works import WORKS, Work

ORIGIN = "https://positivenegatives.org"
_CREATOR = "PositiveNegatives"
_DESCRIPTION = "Comic by PositiveNegatives. CC BY-NC-ND 4.0, shown unaltered."
_IMAGE_PATH = re.compile(r"^/wp-content/uploads/[0-9]{4}/[0-9]{2}/[^/?#]+\.(?:jpe?g|png)$", re.IGNORECASE)
_SIZE_SUFFIX = re.compile(r"-[0-9]+x[0-9]+(?=\.[A-Za-z]+$)")  # WordPress's resized copies of an upload
_STORY_PATH = re.compile(r"^/story/(?P<path>[a-z0-9/-]+?)/?$")

_WORKS = {w.key: w for w in WORKS}
_UNITS = {path: w for w in WORKS for _, path in w.chapters}
_ROOTS = {w.root: w for w in WORKS if w.root}


def host_classes_from_defaults() -> tuple[HostClass, ...]:
    return h.build_host_classes(defaults.POSITIVENEGATIVES_HOSTS, defaults.POSITIVENEGATIVES_CLASSES)


def _work(key: str) -> Work:
    work = _WORKS.get(key)
    if work is None:
        raise SourceError("not_found", "unknown PositiveNegatives comic")
    return work


def _check_unit(unit_key: str) -> None:
    if unit_key not in _UNITS:
        raise SourceError("not_found", "unknown PositiveNegatives chapter")


def _page_url(path: str) -> str:
    return f"{ORIGIN}/story/{path}/"


def _listing(work: Work) -> Listing:
    return Listing(
        source_key=work.key,
        title=work.title,
        description=_DESCRIPTION,
        creator=_CREATOR,
        content_type="comic",
        original_language="en",
        languages=(work.language,),
        cover_url=ORIGIN + work.cover,
        source_url=_page_url(work.root or work.chapters[0][1]),
    )


def _language_order(work: Work) -> int:
    return defaults.POSITIVENEGATIVES_LANGS.index(work.language)


class PositiveNegativesAdapter:
    info = SourceInfo(
        id="positivenegatives",
        name="PositiveNegatives",
        kinds=("comic",),
        languages=defaults.POSITIVENEGATIVES_LANGS,
        capabilities=frozenset({"search", "work", "catalog", "pages", "latest"}),
        homepage_url=f"{ORIGIN}/",
        attribution="PositiveNegatives — CC BY-NC-ND 4.0",
        default_settings=defaults.SOURCE_DEFAULT_SETTINGS["positivenegatives"],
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
            raise ValueError("PositiveNegatives has no settings")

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
            raise SourceError("unavailable", "PositiveNegatives has no HTTP client bound")
        return self._http

    def status(self) -> tuple[Literal["ok", "unavailable"], str | None]:
        if self._http is None:
            return ("unavailable", "no HTTP client bound")
        err = self._http.last_transport_error()
        if err in ("tls", "connect", "refused"):
            return ("unavailable", err)
        return ("ok", None)

    # ---- work / catalogue ------------------------------------------------------------------
    def search(
        self, query: str, page: int, *, languages: Sequence[str], content_ratings: Sequence[str] | None = None
    ) -> SearchResult:
        want = h.normalize_title(query).split()
        found = [
            w
            for w in sorted(WORKS, key=_language_order)
            if w.language in languages
            and all(
                tok in h.normalize_title(" ".join([w.title, *(t for t, _ in w.chapters)])) for tok in want
            )
        ]
        return self._paged(found, page)

    def latest(self, page: int, *, ticket: Ticket | None = None) -> SearchResult:
        newest = sorted(sorted(WORKS, key=_language_order), key=lambda w: w.published, reverse=True)
        return self._paged(newest, page)

    @staticmethod
    def _paged(works: Sequence[Work], page: int) -> SearchResult:
        size = defaults.POSITIVENEGATIVES_PAGE_SIZE
        start = (max(page, 1) - 1) * size
        more = len(works) > start + size
        return SearchResult(
            tuple(_listing(w) for w in works[start : start + size]), page + 1 if more else None
        )

    def get_work(self, source_key: str) -> WorkMeta:
        work = _work(source_key)
        base = _listing(work)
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
            reading_direction="rtl" if work.language == "ar" else "ltr",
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
        if language != work.language:
            return CatalogResult((), complete=True)
        units = tuple(
            UnitMeta(source_key=path, title=title, number=str(n), availability="available")
            for n, (title, path) in enumerate(work.chapters, 1)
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
        if (parts.hostname or "").lower() not in defaults.POSITIVENEGATIVES_HOSTS:
            return None
        m = _STORY_PATH.match(parts.path)
        if m is None:
            return None
        work = _UNITS.get(m.group("path")) or _ROOTS.get(m.group("path"))
        return work.key if work else None

    # ---- pages -----------------------------------------------------------------------------
    def page_descriptor(self, unit_key: str, *, ticket: Ticket) -> PageDescriptor:
        _check_unit(unit_key)
        url = _page_url(unit_key)
        doc = h.parse(self._client().get_text(url, priority=ticket, accept="text/html"))
        # A story page shows its pictures in a slider (already at reading size) or in a WordPress gallery of
        # thumbnails and resized copies, whose uploaded file has the same name without the size.
        images, resized = doc.css("#myCarousel img"), False
        if not images:
            images, resized = doc.css(".gallery .gallery-item img"), True
        items: list[str] = []
        for img in images:
            src = h.attr_url(img, "src", url, defaults.POSITIVENEGATIVES_HOSTS)
            path = urlsplit(src).path if src else ""
            if resized:
                path = _SIZE_SUFFIX.sub("", path)
            if _IMAGE_PATH.match(path) and path not in items:
                items.append(path)
        if not items:
            raise SourceError("unavailable", "PositiveNegatives story page shows no pictures")
        return PageDescriptor(
            unit_key=unit_key,
            version=hashlib.sha256("\n".join(items).encode()).hexdigest()[:12],
            quality="orig",
            items=tuple(items),
            fetched_at=datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%S.000Z"),
        )

    def fetch_page(self, unit_key: str, desc: PageDescriptor, index: int, *, ticket: Ticket) -> FetchedImage:
        _check_unit(unit_key)
        if not 0 <= index < len(desc.items):
            raise SourceError("not_found", f"page {index} out of range")
        item = desc.items[index]
        if not _IMAGE_PATH.match(item):
            raise SourceError("forbidden_host", "not a PositiveNegatives upload")
        res = self._client().get_bytes(
            ORIGIN + item,
            priority=ticket,
            max_bytes=defaults.PAGE_MAX_BYTES,
            headers={"Referer": _page_url(unit_key)},
        )
        return FetchedImage(res.data, res.media_type)

    def fetch_cover(self, url: str, *, ticket: Ticket) -> FetchedImage:
        clean = h.clean_url(url, ORIGIN + "/", defaults.POSITIVENEGATIVES_HOSTS)
        if clean is None or not _IMAGE_PATH.match(urlsplit(clean).path):
            raise SourceError("forbidden_host", "cover is not a PositiveNegatives upload")
        res = self._client().get_bytes(clean, priority=ticket, max_bytes=defaults.COVER_MAX_BYTES)
        # landscape comic pages: a margin, so the shelf does not crop the picture
        return FetchedImage(*pad_to_shelf_shape(res.data, res.media_type))

    # ---- not supported ---------------------------------------------------------------------
    def book_file(self, unit_key: str, *, ticket: Ticket | None = None) -> FileRef:
        raise SourceError("capability", "PositiveNegatives has no book files")

    def fetch_book(self, ref: FileRef, dest: Path, *, max_bytes: int, ticket: Ticket) -> int:
        raise SourceError("capability", "PositiveNegatives has no book files")
