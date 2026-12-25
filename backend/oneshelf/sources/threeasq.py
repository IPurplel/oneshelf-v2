"""3asq (العاشق) adapter: a Madara WordPress site; Arabic manga/manhwa/manhua translations.

Everything here is plain HTTP through the injected ``HttpClientLike`` (SourceHttp in production, which owns
robots, egress policy, governor, headers). No cookies, no browser, no tokens. The site is unrated, so the
profile content filter does not apply (ARCHITECTURE §4.5, O-8).
"""

from __future__ import annotations

import hashlib
import re
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any, Literal
from urllib.parse import quote, unquote, urlsplit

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

ORIGIN = "https://3asq.online"
_HOST = "3asq.online"
_UPLOADS = "/wp-content/uploads/"
_MAX_SEARCH_PAGE = 50
_HTML = "text/html"

_SLUG = re.compile(r"^[^/?#\\\s]+$")
_NUMBER = re.compile(r"^([0-9]+(?:[.][0-9]+)?)(?:$|[ :\-])")
_DATE = re.compile(r"(\d{1,2})\s+([^\s\d،,]+)[،,]?\s+(\d{4})")
_NAME_SPLIT = re.compile(r"[,،;]")

_MONTHS = {
    "يناير": 1, "فبراير": 2, "مارس": 3, "أبريل": 4, "ابريل": 4, "إبريل": 4, "مايو": 5, "ماي": 5,
    "يونيو": 6, "يونيه": 6, "يوليو": 7, "يوليه": 7, "أغسطس": 8, "اغسطس": 8, "سبتمبر": 9,
    "أكتوبر": 10, "اكتوبر": 10, "نوفمبر": 11, "ديسمبر": 12,
}  # fmt: skip


def host_classes_from_defaults() -> tuple[HostClass, ...]:
    return h.build_host_classes(defaults.THREEASQ_HOSTS, defaults.THREEASQ_CLASSES)


def _q(part: str) -> str:
    return quote(part, safe="")


def _valid_part(part: str) -> bool:
    return bool(_SLUG.match(part)) and part not in (".", "..")


def _work_url(slug: str) -> str:
    return f"{ORIGIN}/manga/{_q(slug)}/"


def _split_unit(unit_key: str) -> tuple[str, str]:
    parts = unit_key.split("/")
    if len(parts) != 2 or not all(_valid_part(p) for p in parts):
        raise SourceError("not_found", "invalid 3asq unit key")
    return parts[0], parts[1]


def _check_slug(slug: str) -> str:
    if not _valid_part(slug):
        raise SourceError("not_found", "invalid 3asq work key")
    return slug


def _content_type(label: str) -> str:
    low = label.strip().lower()
    if "مانهوا" in low or "manhwa" in low or "ويبتون" in low or "webtoon" in low:
        return "manhwa"
    if "مانها" in low or "manhua" in low:
        return "manhua"
    return "manga"


def _names(value: str) -> tuple[str, ...]:
    return tuple(n for n in (p.strip() for p in _NAME_SPLIT.split(value)) if n)


def _parse_date(value: str) -> str | None:
    m = _DATE.search(value)
    if not m:
        return None
    month = _MONTHS.get(m.group(2))
    if month is None:
        return None
    try:
        day, year = int(m.group(1)), int(m.group(3))
    except ValueError:
        return None
    if not (1 <= day <= 31):
        return None
    return f"{year:04d}-{month:02d}-{day:02d}T00:00:00.000Z"


def _summary_fields(doc: Any) -> dict[str, str]:
    """Madara ``.post-content_item`` blocks keyed by role (alternative, type, author)."""
    roles: dict[str, str] = {}
    for item in doc.css(".post-content_item"):
        classes = (item.attributes.get("class") or "").split()
        heading = h.text(item.css_first(".summary-heading"))
        value = h.text(item.css_first(".summary-content"))
        if not value:
            continue
        role = None
        if "mg_alternative" in classes or heading in ("أسماء أخرى", "Alternative", "Alternative Names"):
            role = "alt"
        elif "mg_type" in classes or "mg_format" in classes or heading in ("النوع", "Type"):
            role = "type"
        elif "mg_author" in classes or heading in ("الكتاب", "المؤلف", "Author(s)", "Author"):
            role = "author"
        if role and role not in roles:
            roles[role] = value
    return roles


class ThreeAsqAdapter:
    info = SourceInfo(
        id="3asq",
        name="العاشق · 3asq",
        kinds=("manga", "manhwa", "manhua"),
        languages=("ar",),
        capabilities=frozenset({"search", "work", "catalog", "pages", "latest"}),
        homepage_url=f"{ORIGIN}/",
        attribution="3asq",
        default_settings=defaults.SOURCE_DEFAULT_SETTINGS["3asq"],
        rating_scheme=None,
        progressive_catalog=True,
    )

    def __init__(self, http: HttpClientLike | None = None) -> None:
        self.host_classes: tuple[HostClass, ...] = host_classes_from_defaults()
        self._http = http
        self._stack: HttpStack | None = None

    def bind_http(self, http: HttpClientLike) -> None:
        """The registry builds ``SourceHttp`` from ``self.host_classes`` and binds it here."""
        self._http = http

    # ---- plumbing --------------------------------------------------------------------------
    def _client(self) -> HttpClientLike:
        if self._http is None:
            raise SourceError("unavailable", "3asq has no HTTP client bound")
        return self._http

    def configure(self, settings: Mapping[str, Any]) -> None:
        if settings:
            raise ValueError("3asq has no settings")

    def bind_stack(self, stack: HttpStack) -> None:
        """Bind a registry-built stack and own its connection pool (released by ``close``)."""
        self._stack = stack
        self._http = stack.http

    def close(self) -> None:
        if self._stack is not None:
            self._stack.close()
            self._stack = None

    def status(self) -> tuple[Literal["ok", "unavailable"], str | None]:
        if self._http is None:
            return ("unavailable", "no HTTP client bound")
        err = self._http.last_transport_error()
        if err in ("tls", "connect", "refused"):
            return ("unavailable", err)
        return ("ok", None)

    def _page(self, url: str, ticket: Ticket | Priority) -> Any:
        return h.parse(self._client().get_text(url, priority=ticket, accept=_HTML))

    # ---- search ----------------------------------------------------------------------------
    def search(
        self, query: str, page: int, *, languages: Sequence[str], content_ratings: Sequence[str] | None = None
    ) -> SearchResult:
        q = query.strip()
        if not q:
            return SearchResult((), None)
        page = max(1, page)
        qs = f"s={quote(q)}&post_type=wp-manga"
        url = f"{ORIGIN}/?{qs}" if page == 1 else f"{ORIGIN}/page/{page}/?{qs}"
        doc = self._page(url, Priority.INTERACTIVE)
        items: list[Listing] = []
        seen: set[str] = set()
        for card in doc.css("div.c-tabs-item__content"):
            link = card.css_first("div.post-title a[href*='/manga/']")
            href = h.attr_url(link, "href", url, defaults.THREEASQ_HOSTS)
            slug = self._slug_of(href) if href else None
            title = h.text(link)
            if not slug or not title or slug in seen:
                continue
            seen.add(slug)
            fields = _summary_fields(card)
            items.append(
                Listing(
                    source_key=slug,
                    title=title,
                    alt_titles=_names(fields.get("alt", "")),
                    creator=fields.get("author") or None,
                    content_type=_content_type(fields.get("type", "")),
                    original_language=None,
                    languages=("ar",),
                    cover_url=self._cover(card.css_first("div.tab-thumb img"), url),
                    source_url=_work_url(slug),
                )
            )
        has_next = doc.css_first("a.nextpostslink, a.next.page-numbers, link[rel='next']") is not None
        return SearchResult(tuple(items), page + 1 if has_next and page < _MAX_SEARCH_PAGE else None)

    # ---- latest (E43; robots V-6) ----------------------------------------------------------
    def latest(self, page: int, *, ticket: Ticket | None = None) -> SearchResult:
        """The site's own newest-updates list: ``/manga/?m_orderby=latest`` (page 1), ``/manga/page/{p}/...``."""
        page = max(1, page)
        qs = "m_orderby=latest"
        url = f"{ORIGIN}/manga/?{qs}" if page == 1 else f"{ORIGIN}/manga/page/{page}/?{qs}"
        doc = self._page(url, ticket if ticket is not None else Priority.INTERACTIVE)
        items: list[Listing] = []
        seen: set[str] = set()
        for card in doc.css("div.page-item-detail"):
            link = card.css_first("div.post-title a[href*='/manga/']")
            href = h.attr_url(link, "href", url, defaults.THREEASQ_HOSTS)
            slug = self._slug_of(href) if href else None
            title = h.text(link)
            if not slug or not title or slug in seen:
                continue
            seen.add(slug)
            items.append(
                Listing(
                    source_key=slug,
                    title=title,
                    alt_titles=(),
                    creator=None,
                    content_type="manga",
                    original_language=None,
                    languages=("ar",),
                    cover_url=self._cover(card.css_first("div.item-thumb img"), url),
                    source_url=_work_url(slug),
                )
            )
        has_next = doc.css_first("a.nextpostslink, a.next.page-numbers, link[rel='next']") is not None
        return SearchResult(tuple(items), page + 1 if has_next and page < defaults.LATEST_MAX_PAGE else None)

    @staticmethod
    def _cover(img: Any, base: str) -> str | None:
        if img is None:
            return None
        # lazy-loading markup keeps the real URL in data-src and a theme placeholder in src
        return h.attr_url(img, "data-src", base, defaults.THREEASQ_HOSTS) or (
            None
            if "dflazy" in (img.attributes.get("src") or "")
            else h.attr_url(img, "src", base, defaults.THREEASQ_HOSTS)
        )

    @staticmethod
    def _slug_of(url: str) -> str | None:
        m = re.match(r"^/manga/([^/]+)/?", urlsplit(url).path)
        if not m:
            return None
        slug = unquote(m.group(1))
        return slug if slug != "page" and _valid_part(slug) else None

    def resolve_url(self, url: str) -> str | None:
        try:
            parts = urlsplit(url.strip())
            port = parts.port
        except ValueError:
            return None
        if parts.scheme != "https" or (parts.hostname or "").lower() != _HOST or port is not None:
            return None
        return self._slug_of(parts.geturl())

    # ---- work ------------------------------------------------------------------------------
    def get_work(self, source_key: str) -> WorkMeta:
        slug = _check_slug(source_key)
        url = _work_url(slug)
        doc = self._page(url, Priority.INTERACTIVE)
        title = h.og(doc, "og:title") or h.text(doc.css_first("h1")) or h.text(doc.css_first("title"))
        if not title:
            raise SourceError("parse_error", "3asq work page has no title")
        fields = _summary_fields(doc)
        description = h.text(doc.css_first(".description-summary .summary__content")) or h.og(
            doc, "og:description"
        )
        cover = h.clean_url(h.og(doc, "og:image") or "", url, defaults.THREEASQ_HOSTS)
        return WorkMeta(
            source_key=slug,
            title=title,
            alt_titles=_names(fields.get("alt", "")),
            description=description or None,
            creator=fields.get("author") or None,
            content_type=_content_type(fields.get("type", "")),
            languages=("ar",),
            cover_url=cover,
            source_url=url,
            reading_direction="auto",
        )

    # ---- catalogue -------------------------------------------------------------------------
    @staticmethod
    def _parse_chapters(doc: Any, slug: str, base: str) -> list[UnitMeta]:
        units: list[UnitMeta] = []
        for li in doc.css("li.wp-manga-chapter"):
            a = li.css_first("a")
            href = h.attr_url(a, "href", base, defaults.THREEASQ_HOSTS)
            if not href:
                continue
            m = re.match(r"^/manga/([^/]+)/([^/]+)/?$", urlsplit(href).path)
            if not m:
                continue
            chapter = unquote(m.group(2))
            if not _valid_part(chapter):
                continue
            title = h.text(a)
            num = _NUMBER.match(title)
            units.append(
                UnitMeta(
                    source_key=f"{slug}/{chapter}",
                    title=title or None,
                    number=num.group(1) if num else None,
                    published_at=_parse_date(h.text(li.css_first("span.chapter-release-date i"))),
                    availability="available",
                )
            )
        return units

    def list_units(
        self,
        source_key: str,
        language: str,
        *,
        ticket: Ticket | None = None,
        progress: Callable[[Sequence[UnitMeta]], bool] | None = None,
    ) -> CatalogResult:
        slug = _check_slug(source_key)
        work_url = _work_url(slug)
        http = self._client()
        head = ticket or Ticket(Priority.INTERACTIVE)
        background = Ticket(Priority.BACKGROUND)
        headers = {"X-Requested-With": "XMLHttpRequest", "Referer": work_url}
        seen: set[str] = set()
        newest_first: list[UnitMeta] = []
        complete = False
        stopped = False
        for n in range(1, defaults.THREEASQ_MAX_LIST_PAGES + 1):
            try:
                body = http.post_form(
                    f"{ORIGIN}/manga/{_q(slug)}/ajax/chapters/?t={n}",
                    {},
                    priority=head if n <= defaults.CATALOG_INTERACTIVE_PAGES else background,
                    accept=_HTML,
                    headers=headers,
                    idempotent=True,
                )
            except SourceError as e:
                if n == 1 and e.code == "robots_disallowed":
                    return self._chapters_from_work_page(slug, work_url, head, progress, e)
                if n == 1:
                    raise
                break  # a later page failed: keep what we have, incomplete
            batch = [
                u for u in self._parse_chapters(h.parse(body), slug, work_url) if u.source_key not in seen
            ]
            if not batch:
                complete = True  # empty page, or a site that ignores ?t= and repeated its list
                break
            seen.update(u.source_key for u in batch)
            newest_first.extend(batch)
            if progress is not None and not progress(tuple(batch)):
                stopped = True
                break
        return CatalogResult(tuple(reversed(newest_first)), complete=complete, stopped_early=stopped)

    def _chapters_from_work_page(
        self,
        slug: str,
        work_url: str,
        ticket: Ticket,
        progress: Callable[[Sequence[UnitMeta]], bool] | None,
        cause: SourceError,
    ) -> CatalogResult:
        """ARCHITECTURE §7.3 fallback: robots forbids ajax/chapters, so read a list embedded in the work page."""
        units = self._parse_chapters(self._page(work_url, ticket), slug, work_url)
        if not units:
            raise cause
        if progress is not None:
            progress(tuple(units))
        return CatalogResult(tuple(reversed(units)), complete=True)

    # ---- pages -----------------------------------------------------------------------------
    @staticmethod
    def _chapter_url(slug: str, chapter: str) -> str:
        return f"{ORIGIN}/manga/{_q(slug)}/{_q(chapter)}/"

    def page_descriptor(self, unit_key: str, *, ticket: Ticket) -> PageDescriptor:
        slug, chapter = _split_unit(unit_key)
        url = self._chapter_url(slug, chapter)
        doc = self._page(url, ticket)
        items: list[str] = []
        for img in doc.css("div.reading-content img.wp-manga-chapter-img"):
            raw = (img.attributes.get("data-src") or img.attributes.get("src") or "").strip()
            clean = h.clean_url(raw, url, defaults.THREEASQ_HOSTS) if raw else None
            if clean and urlsplit(clean).path.startswith(_UPLOADS):
                p = urlsplit(clean)
                items.append(p.path + (f"?{p.query}" if p.query else ""))
            else:
                items.append(
                    raw
                )  # off-host / odd image: kept so numbering stays right; fetch_page refuses it
        if not items:
            raise SourceError("unavailable", "3asq chapter page lists no images")
        version = hashlib.sha256("\n".join(items).encode()).hexdigest()[:12]
        return PageDescriptor(
            unit_key=unit_key,
            version=version,
            quality="orig",
            items=tuple(items),
            fetched_at=_now(),
        )

    def fetch_page(self, unit_key: str, desc: PageDescriptor, index: int, *, ticket: Ticket) -> FetchedImage:
        slug, chapter = _split_unit(unit_key)
        if not 0 <= index < len(desc.items):
            raise SourceError("not_found", f"page {index} out of range")
        item = desc.items[index]
        if not item:
            raise SourceError("not_found", "page has no image URL")
        if not item.startswith(_UPLOADS):
            raise SourceError("forbidden_host", "image is not on the 3asq uploads path")
        res = self._client().get_bytes(
            ORIGIN + item,
            priority=ticket,
            max_bytes=defaults.PAGE_MAX_BYTES,
            headers={"Referer": self._chapter_url(slug, chapter)},
        )
        return FetchedImage(res.data, res.media_type)

    def fetch_cover(self, url: str, *, ticket: Ticket) -> FetchedImage:
        clean = h.clean_url(url, ORIGIN + "/", defaults.THREEASQ_HOSTS)
        if clean is None:
            raise SourceError("forbidden_host", "cover is not on a 3asq host")
        res = self._client().get_bytes(clean, priority=ticket, max_bytes=defaults.COVER_MAX_BYTES)
        return FetchedImage(res.data, res.media_type)

    # ---- not supported ---------------------------------------------------------------------
    def book_file(self, unit_key: str, *, ticket: Ticket | None = None) -> FileRef:
        raise SourceError("capability", "3asq has no book files")

    def fetch_book(self, ref: FileRef, dest: Path, *, max_bytes: int, ticket: Ticket) -> int:
        raise SourceError("capability", "3asq has no book files")


def _now() -> str:
    from oneshelf.core import clock

    return clock.now_iso()
