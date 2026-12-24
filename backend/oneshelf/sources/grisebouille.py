"""Grise Bouille (Gee): a French comics blog under CC BY-SA 4.0, partly translated into English; page images.

One work per comic series (``source_key`` = the French series slug); the series that are comics and their English
slugs are listed in ``defaults.GRISEBOUILLE_SERIES``. A unit is ``{fr|en}/{post-slug}`` and its pages are the images
of the post that live under the post's own path (banners from elsewhere and site artwork are left out). "Latest"
is the RSS feed (one request): each post's heading names its series. The image
alt texts are not kept: the page contract has no field for them (docs/source-ledger/grisebouille.md).
"""

from __future__ import annotations

import hashlib
import html
import re
import unicodedata
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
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

ORIGIN = "https://grisebouille.net"
_HTML = "text/html"
_CREATOR = "Gee"
_LANGS = ("fr", "en")
_NAME = "Grise Bouille"
_POST_SLUG = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]*\Z")
_RESERVED = frozenset({"en", "fr", "serie", "series", "content"})
_SERIE_PATH = re.compile(r"^/(?P<en>en/)?serie/(?P<slug>[A-Za-z0-9_-]+)/?\Z")
_LOGO_PATH = re.compile(r"^/content/img/logo-[A-Za-z0-9._-]+\.(?:png|jpg)\Z")
_IMAGE_NAME = re.compile(r"^[^/]+\.(?:png|jpe?g|gif|webp)\Z", re.IGNORECASE)
_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}\Z")
_NUMBER = re.compile(r"\((\d+)\)")
_HEADING = re.compile(r"<h1[^>]*>(.*?)</h1>", re.DOTALL)
_EPISODE = re.compile(r"\s*\(\d+\)\Z")
_SLUG_ALIASES = {"g-b-b-u": "grease-boy-bullshitgraphic-universe"}  # headings whose series slug differs


def _heading_series(description: str) -> tuple[str, str] | None:
    """(French series slug, series name) from a feed post's first heading, "Cases noisette (19)"."""
    m = _HEADING.search(description)
    if m is None:
        return None
    name = _EPISODE.sub("", " ".join(html.unescape(m.group(1)).split()))
    plain = unicodedata.normalize("NFKD", name.casefold()).encode("ascii", "ignore").decode()
    slug = re.sub(r"[^a-z0-9]+", "-", plain).strip("-")
    slug = _SLUG_ALIASES.get(slug, slug)
    return (slug, name) if slug in defaults.GRISEBOUILLE_SERIES else None


@dataclass(frozen=True)
class _Series:
    title: str
    description: str | None
    cover_url: str | None


def _split_unit(unit_key: str) -> tuple[str, str]:
    lang, sep, slug = unit_key.partition("/")
    if not sep or lang not in _LANGS or slug in _RESERVED or not _POST_SLUG.match(slug):
        raise SourceError("not_found", "invalid Grise Bouille unit key")
    return lang, slug


def _series_key(source_key: str) -> str:
    if source_key not in defaults.GRISEBOUILLE_SERIES:
        raise SourceError("not_found", "unknown Grise Bouille series")
    return source_key


def _prefix(lang: str) -> str:
    return "/en" if lang == "en" else ""


def _serie_url(lang: str, key: str) -> str:
    slug = defaults.GRISEBOUILLE_SERIES[key] if lang == "en" else key
    return f"{ORIGIN}{_prefix(lang)}/serie/{slug}/"


def _post_url(lang: str, slug: str) -> str:
    return f"{ORIGIN}{_prefix(lang)}/{slug}/"


def _is_page_path(path: str, lang: str, slug: str) -> bool:
    base = f"{_prefix(lang)}/{slug}/"
    return path.startswith(base) and _IMAGE_NAME.match(path[len(base) :]) is not None


class GriseBouilleAdapter:
    info = SourceInfo(
        id="grisebouille",
        name=_NAME,
        kinds=("comic",),
        languages=_LANGS,
        capabilities=frozenset({"search", "work", "catalog", "pages", "latest"}),
        homepage_url=f"{ORIGIN}/",
        attribution="Gee, Grise Bouille — CC BY-SA 4.0",
        default_settings=defaults.SOURCE_DEFAULT_SETTINGS["grisebouille"],
        rating_scheme=None,
    )

    def __init__(self, http: HttpClientLike | None = None) -> None:
        self.host_classes: tuple[HostClass, ...] = h.build_host_classes(
            defaults.GRISEBOUILLE_HOSTS, defaults.GRISEBOUILLE_CLASSES
        )
        self._http = http
        self._stack: HttpStack | None = None

    # ---- plumbing --------------------------------------------------------------------------
    def configure(self, settings: Mapping[str, object]) -> None:
        if settings:
            raise ValueError("Grise Bouille has no settings")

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
            raise SourceError("unavailable", "Grise Bouille has no HTTP client bound")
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

    # ---- series pages ----------------------------------------------------------------------
    def _series_index(self, lang: str) -> dict[str, _Series]:
        """The comic series of ``/series/`` (or ``/en/series/``), keyed by French slug, in the site's order."""
        url = f"{ORIGIN}{_prefix(lang)}/series/"
        doc = self._doc(url, Priority.INTERACTIVE)
        keys = {(en if lang == "en" else fr): fr for fr, en in defaults.GRISEBOUILLE_SERIES.items()}
        out: dict[str, _Series] = {}
        for item in doc.css("div.series-index-item"):
            href = h.attr_url(item.css_first("a.series-link"), "href", url, defaults.GRISEBOUILLE_HOSTS)
            m = _SERIE_PATH.match(urlsplit(href).path) if href else None
            key = keys.get(m.group("slug")) if m else None
            img = item.css_first("img")
            title = (img.attributes.get("alt") or "").strip() if img is not None else ""
            if key is None or not title:
                continue
            blurb = item.css_first("p")
            count = h.text(blurb.css_first("strong")) if blurb is not None else ""
            out[key] = _Series(
                title=title,
                description=h.text(blurb).removeprefix(count).strip() or None,
                cover_url=h.attr_url(img, "src", url, defaults.GRISEBOUILLE_HOSTS),
            )
        if not out:
            raise SourceError("parse_error", "no comic series on the Grise Bouille series page")
        return out

    @staticmethod
    def _listing(key: str, lang: str, series: _Series, alt: Sequence[str] = ()) -> Listing:
        has_en = defaults.GRISEBOUILLE_SERIES[key] is not None
        return Listing(
            source_key=key,
            title=series.title,
            alt_titles=tuple(a for a in alt if a.casefold() != series.title.casefold()),
            description=series.description,
            creator=_CREATOR,
            content_type="comic",
            original_language="fr",
            languages=_LANGS if has_en else ("fr",),
            cover_url=series.cover_url,
            source_url=_serie_url(lang, key),
        )

    # ---- work / catalogue ------------------------------------------------------------------
    def search(
        self, query: str, page: int, *, languages: Sequence[str], content_ratings: Sequence[str] | None = None
    ) -> SearchResult:
        wanted = [lang for lang in _LANGS if lang in languages]
        if page > 1 or not wanted:
            return SearchResult((), None)
        index = {lang: self._series_index(lang) for lang in wanted}
        tokens = h.normalize_title(query).split()
        items: list[Listing] = []
        for key in dict.fromkeys(k for lang in wanted for k in index[lang]):
            found = [(lang, index[lang][key]) for lang in wanted if key in index[lang]]
            hay = h.normalize_title(" ".join(f"{s.title} {s.description or ''}" for _, s in found))
            if all(tok in hay for tok in tokens):
                lang, series = found[0]
                items.append(self._listing(key, lang, series, [s.title for _, s in found]))
        return SearchResult(tuple(items), None)

    def latest(self, page: int, *, ticket: Ticket | None = None) -> SearchResult:
        """The comic series of the feed's newest posts, newest first, from one request. The feed is French and
        short (10 posts), so there is one page."""
        if page != 1:
            return SearchResult((), None)
        body = self._client().get_text(
            f"{ORIGIN}/feed.rss", priority=ticket or Priority.INTERACTIVE, accept="application/rss+xml"
        )
        try:
            posts = SafeET.fromstring(body.encode()).findall("./channel/item")
        except (SafeET.ParseError, ValueError) as e:  # defusedxml's errors subclass ValueError
            raise SourceError("parse_error", "the Grise Bouille feed is not readable XML") from e
        if not posts:
            raise SourceError("parse_error", "no posts in the Grise Bouille feed")
        found: dict[str, str] = {}
        for post in posts:
            series = _heading_series(post.findtext("description") or "")
            if series is not None:
                found.setdefault(*series)
        items = tuple(
            # the logo is the series page's own cover file
            self._listing(key, "fr", _Series(name, None, f"{ORIGIN}/content/img/logo-{key}.png"))
            for key, name in found.items()
        )
        return SearchResult(items[: defaults.LATEST_ROW_LIMIT], None)

    def get_work(self, source_key: str) -> WorkMeta:
        key = _series_key(source_key)
        series = self._series_index("fr").get(key)
        if series is None:
            raise SourceError("not_found", "series is not listed by Grise Bouille")
        base = self._listing(key, "fr", series)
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
        key = _series_key(source_key)
        if language not in _LANGS or (language == "en" and defaults.GRISEBOUILLE_SERIES[key] is None):
            return CatalogResult((), complete=True)
        url = _serie_url(language, key)
        doc = self._doc(url, ticket or Priority.INTERACTIVE)
        units: list[UnitMeta] = []
        for link in doc.css("div.episodes > a"):
            href = h.attr_url(link, "href", url, defaults.GRISEBOUILLE_HOSTS)
            path = urlsplit(href).path.strip("/") if href else ""
            slug = path.removeprefix("en/") if language == "en" else path
            if not _POST_SLUG.match(slug) or slug in _RESERVED:
                continue
            date = h.text(link.css_first(".episode-date"))
            number = _NUMBER.search(h.text(link.css_first(".episode-nb")))
            units.append(
                UnitMeta(
                    source_key=f"{language}/{slug}",
                    title=h.text(link.css_first(".episode-name")) or None,
                    number=number.group(1) if number else None,
                    published_at=f"{date}T00:00:00.000Z" if _DATE.match(date) else None,
                    availability="available",
                )
            )
        if not units:
            raise SourceError("parse_error", "no episodes on the Grise Bouille series page")
        units.reverse()  # the site lists the newest first
        return CatalogResult(tuple(units), complete=True)

    def resolve_url(self, url: str) -> str | None:
        try:
            parts = urlsplit(url.strip())
            port = parts.port
        except ValueError:
            return None
        if parts.scheme != "https" or (parts.hostname or "").lower() not in defaults.GRISEBOUILLE_HOSTS:
            return None
        m = _SERIE_PATH.match(parts.path)
        if port is not None or m is None:
            return None
        for fr, en in defaults.GRISEBOUILLE_SERIES.items():
            if m.group("slug") == (en if m.group("en") else fr):
                return fr
        return None

    # ---- pages -----------------------------------------------------------------------------
    def page_descriptor(self, unit_key: str, *, ticket: Ticket) -> PageDescriptor:
        lang, slug = _split_unit(unit_key)
        url = _post_url(lang, slug)
        doc = self._doc(url, ticket)
        items: list[str] = []
        for img in doc.css("main img"):
            src = h.attr_url(img, "src", url, defaults.GRISEBOUILLE_HOSTS)
            path = unquote(urlsplit(src).path) if src else ""
            if _is_page_path(path, lang, slug) and path not in items:
                items.append(path)
        if not items:
            raise SourceError("unavailable", "Grise Bouille post has no comic images")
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
        if not _is_page_path(item, lang, slug):
            raise SourceError("forbidden_host", "image is not a page of this post")
        res = self._client().get_bytes(
            ORIGIN + quote(item),
            priority=ticket,
            max_bytes=defaults.PAGE_MAX_BYTES,
            headers={"Referer": _post_url(lang, slug)},
        )
        return FetchedImage(res.data, res.media_type)

    def fetch_cover(self, url: str, *, ticket: Ticket) -> FetchedImage:
        clean = h.clean_url(url, ORIGIN + "/", defaults.GRISEBOUILLE_HOSTS)
        if clean is None or not _LOGO_PATH.match(urlsplit(clean).path):
            raise SourceError("forbidden_host", "cover is not a Grise Bouille series logo")
        res = self._client().get_bytes(clean, priority=ticket, max_bytes=defaults.COVER_MAX_BYTES)
        return FetchedImage(*pad_to_shelf_shape(res.data, res.media_type))  # series logos are wide banners

    # ---- not supported ---------------------------------------------------------------------
    def book_file(self, unit_key: str, *, ticket: Ticket | None = None) -> FileRef:
        raise SourceError("capability", "Grise Bouille has no book files")

    def fetch_book(self, ref: FileRef, dest: Path, *, max_bytes: int, ticket: Ticket) -> int:
        raise SourceError("capability", "Grise Bouille has no book files")
