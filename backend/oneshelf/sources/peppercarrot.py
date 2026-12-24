"""Pepper&Carrot (بيبر وكاروت): open webcomic by David Revoy, CC BY 4.0, with Arabic and English tracks; page images.

One work per translation track (``source_key`` = site language code, ``ar`` / ``en``). The episode list is the
site's own listing page ``/{lang}/webcomics/peppercarrot.html`` (only episodes marked ``translated`` are offered);
a unit is ``{lang}/{episode-slug}`` and its pages are the low-res web JPGs listed on the episode page. Listing
thumbnails live under ``/cache/``, which robots.txt disallows, so covers use the first episode's header image from
``/0_sources/`` instead. Everything is on ``www.peppercarrot.com`` (docs/source-ledger/peppercarrot.md).
"""

from __future__ import annotations

import hashlib
import re
from collections.abc import Callable, Mapping, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal
from urllib.parse import quote, urlsplit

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

ORIGIN = "https://www.peppercarrot.com"
_HTML = "text/html"
_SLUG = r"ep(?P<n>[0-9]{2,3})_[A-Za-z0-9._-]+"
_SLUG_RE = re.compile(rf"^{_SLUG}$")
_EPISODE_PATH = re.compile(rf"^/(?P<lang>[a-z]{{2}})/webcomic/{_SLUG}(?:__[A-Za-z0-9._-]+)?\.html$")
_LIST_PATH = re.compile(r"^/(?P<lang>[a-z]{2})/webcomics/peppercarrot\.html$")
_EP_HREF = re.compile(rf"/webcomic/(?P<slug>{_SLUG})\.html$")
_DATE = re.compile(r"Published on (\d{4}-\d{2}-\d{2})")
_IMG_NAME = r"(?P<lang>[a-z]{2})_Pepper-and-Carrot_by-David-Revoy_E[0-9]{1,3}P[0-9]{2}\.jpg"
_PAGE_PATH = re.compile(rf"^/0_sources/(?P<slug>{_SLUG})/low-res/{_IMG_NAME}$")
_COVER_PATH = re.compile(r"^/0_sources/[A-Za-z0-9._/-]+\.(?:jpg|png)$")
_TITLE = "Pepper&Carrot"
_CREATOR = "David Revoy"


def host_classes_from_defaults() -> tuple[HostClass, ...]:
    return h.build_host_classes(defaults.PEPPERCARROT_HOSTS, defaults.PEPPERCARROT_CLASSES)


def _lang(key: str) -> str:
    if key not in defaults.PEPPERCARROT_LANGS:
        raise SourceError("not_found", "unknown Pepper&Carrot language")
    return key


def _split_unit(unit_key: str) -> tuple[str, str]:
    parts = unit_key.split("/")
    if len(parts) != 2 or parts[0] not in defaults.PEPPERCARROT_LANGS or not _SLUG_RE.match(parts[1]):
        raise SourceError("not_found", "invalid Pepper&Carrot unit key")
    return parts[0], parts[1]


def _list_url(lang: str) -> str:
    return f"{ORIGIN}/{lang}/webcomics/peppercarrot.html"


def _episode_url(lang: str, slug: str) -> str:
    return f"{ORIGIN}/{lang}/webcomic/{quote(slug, safe='')}.html"


def _fold(s: str) -> str:
    return " ".join(h.normalize_title(s).replace("&", " ").split())


_LANG_NAMES = {"ar": "العربية", "en": "English"}


class PepperCarrotAdapter:
    info = SourceInfo(
        id="peppercarrot",
        name="Pepper&Carrot",
        kinds=("comic",),
        languages=defaults.PEPPERCARROT_LANGS,
        capabilities=frozenset({"search", "work", "catalog", "pages", "latest"}),
        homepage_url=f"{ORIGIN}/",
        attribution="Pepper&Carrot by David Revoy — CC BY 4.0",
        default_settings=defaults.SOURCE_DEFAULT_SETTINGS["peppercarrot"],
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
            raise ValueError("Pepper&Carrot has no settings")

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
            raise SourceError("unavailable", "Pepper&Carrot has no HTTP client bound")
        return self._http

    def status(self) -> tuple[Literal["ok", "unavailable"], str | None]:
        if self._http is None:
            return ("unavailable", "no HTTP client bound")
        err = self._http.last_transport_error()
        if err in ("tls", "connect", "refused"):
            return ("unavailable", err)
        return ("ok", None)

    def _doc(self, url: str, ticket: Ticket | Priority) -> h.HTMLParser:
        return h.parse(self._client().get_text(url, priority=ticket, accept=_HTML))

    # ---- listing ---------------------------------------------------------------------------
    def _episodes(self, lang: str, ticket: Ticket | Priority) -> tuple[h.HTMLParser, list[UnitMeta]]:
        url = _list_url(lang)
        doc = self._doc(url, ticket)
        units: list[UnitMeta] = []
        seen: set[str] = set()
        for fig in doc.css("figure.thumbnail.translated"):
            link = fig.css_first("figcaption a")
            href = h.attr_url(link, "href", url, defaults.PEPPERCARROT_HOSTS)
            m = _EP_HREF.search(urlsplit(href).path) if href else None
            if m is None or m.group("slug") in seen:
                continue
            slug = m.group("slug")
            seen.add(slug)
            d = _DATE.search(h.text(fig.css_first("span.caption-smaller")))
            units.append(
                UnitMeta(
                    source_key=f"{lang}/{slug}",
                    title=h.text(link) or None,
                    number=str(int(m.group("n"))),
                    published_at=f"{d.group(1)}T00:00:00.000Z" if d else None,
                    availability="available",
                )
            )
        units.sort(key=lambda u: int(u.number or 0))
        return doc, units

    @staticmethod
    def _cover(lang: str, units: Sequence[UnitMeta]) -> str | None:
        if not units:
            return None
        slug = units[0].source_key.split("/", 1)[1]
        n = int(units[0].number or 0)
        return f"{ORIGIN}/0_sources/{slug}/low-res/{lang}_Pepper-and-Carrot_by-David-Revoy_E{n:02d}P00.jpg"

    def _listing(self, lang: str, doc: h.HTMLParser, units: Sequence[UnitMeta]) -> Listing:
        blurb = h.text(doc.css_first(".teaser .text-glow"))
        return Listing(
            source_key=lang,
            title=f"{_TITLE} ({_LANG_NAMES.get(lang, lang)})",  # one work per language: say which
            description=blurb or None,
            creator=_CREATOR,
            content_type="comic",
            original_language="en",
            languages=(lang,),
            cover_url=self._cover(lang, units),
            source_url=_list_url(lang),
        )

    # ---- work / catalogue ------------------------------------------------------------------
    def search(
        self, query: str, page: int, *, languages: Sequence[str], content_ratings: Sequence[str] | None = None
    ) -> SearchResult:
        if page > 1:
            return SearchResult((), None)
        want = _fold(query)
        items: list[Listing] = []
        for lang in defaults.PEPPERCARROT_LANGS:
            if lang not in languages:
                continue
            doc, units = self._episodes(lang, Priority.INTERACTIVE)
            hay = " ".join([_fold(_TITLE), *(_fold(u.title or "") for u in units)])
            if all(tok in hay for tok in want.split()):
                items.append(self._listing(lang, doc, units))
        return SearchResult(tuple(items), None)

    def latest(self, page: int, *, ticket: Ticket | None = None) -> SearchResult:
        """One work per translation track (Arabic first), one page: the same listing page per track as search."""
        if page != 1:
            return SearchResult((), None)
        priority = ticket or Priority.INTERACTIVE
        items = []
        for lang in defaults.PEPPERCARROT_LANGS:
            doc, units = self._episodes(lang, priority)
            items.append(self._listing(lang, doc, units))
        return SearchResult(tuple(items), None)

    def get_work(self, source_key: str) -> WorkMeta:
        lang = _lang(source_key)
        doc, units = self._episodes(lang, Priority.INTERACTIVE)
        base = self._listing(lang, doc, units)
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
        lang = _lang(source_key)
        _, units = self._episodes(lang, ticket or Priority.INTERACTIVE)
        return CatalogResult(tuple(units), complete=True)

    def resolve_url(self, url: str) -> str | None:
        try:
            parts = urlsplit(url.strip())
            port = parts.port
        except ValueError:
            return None
        if parts.scheme != "https" or (parts.hostname or "").lower() not in defaults.PEPPERCARROT_HOSTS:
            return None
        if port is not None:
            return None
        m = _EPISODE_PATH.match(parts.path) or _LIST_PATH.match(parts.path)
        if m is None or m.group("lang") not in defaults.PEPPERCARROT_LANGS:
            return None
        return m.group("lang")

    # ---- pages -----------------------------------------------------------------------------
    def page_descriptor(self, unit_key: str, *, ticket: Ticket) -> PageDescriptor:
        lang, slug = _split_unit(unit_key)
        url = _episode_url(lang, slug)
        doc = self._doc(url, ticket)
        items: list[str] = []
        for img in doc.css("img"):
            src = h.attr_url(img, "src", url, defaults.PEPPERCARROT_HOSTS)
            path = urlsplit(src).path if src else ""
            m = _PAGE_PATH.match(path)
            if m is None or m.group("slug") != slug or path in items:
                continue
            if m.group("lang") != lang:
                # an untranslated episode page continues in English: not this language's pages
                raise SourceError("unavailable", "episode is not translated into this language")
            items.append(path)
        if not items:
            raise SourceError("unavailable", "Pepper&Carrot episode page lists no images")
        return PageDescriptor(
            unit_key=unit_key,
            version=hashlib.sha256("\n".join(items).encode()).hexdigest()[:12],
            quality="orig",
            items=tuple(items),
            fetched_at=datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%S.000Z"),
        )

    def fetch_page(self, unit_key: str, desc: PageDescriptor, index: int, *, ticket: Ticket) -> FetchedImage:
        lang, slug = _split_unit(unit_key)
        if not 0 <= index < len(desc.items):
            raise SourceError("not_found", f"page {index} out of range")
        item = desc.items[index]
        m = _PAGE_PATH.match(item)
        if m is None or m.group("slug") != slug:
            raise SourceError("forbidden_host", "image is not a low-res page of this episode")
        res = self._client().get_bytes(
            ORIGIN + item,
            priority=ticket,
            max_bytes=defaults.PAGE_MAX_BYTES,
            headers={"Referer": _episode_url(lang, slug)},
        )
        return FetchedImage(res.data, res.media_type)

    def fetch_cover(self, url: str, *, ticket: Ticket) -> FetchedImage:
        clean = h.clean_url(url, ORIGIN + "/", defaults.PEPPERCARROT_HOSTS)
        if clean is None or not _COVER_PATH.match(urlsplit(clean).path):
            raise SourceError("forbidden_host", "cover is not a Pepper&Carrot source image")
        res = self._client().get_bytes(clean, priority=ticket, max_bytes=defaults.COVER_MAX_BYTES)
        return FetchedImage(*pad_to_shelf_shape(res.data, res.media_type))  # episode headers are wide

    # ---- not supported ---------------------------------------------------------------------
    def book_file(self, unit_key: str, *, ticket: Ticket | None = None) -> FileRef:
        raise SourceError("capability", "Pepper&Carrot has no book files")

    def fetch_book(self, ref: FileRef, dest: Path, *, max_bytes: int, ticket: Ticket) -> int:
        raise SourceError("capability", "Pepper&Carrot has no book files")
