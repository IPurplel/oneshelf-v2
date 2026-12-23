"""قصص Global Storybooks: the 40 African Storybook stories in Arabic (vowelled) and English, CC BY / BY-NC per
story, built into an EPUB on the server.

Everything is read from the project's own public repositories on ``raw.githubusercontent.com``: each language's
``index.html`` (the catalogue, kept in memory for ``STORYBOOKS_CATALOG_TTL_S``), one story page per book, and
the pictures of ``gsn-imagebank``. The pages are parsed as data only. A work is a story (``NNNN``) with one unit
per language (``NNNN-ar`` / ``NNNN-en``). Ledger: ``docs/source-ledger/storybooks.md``.
"""

from __future__ import annotations

import logging
import re
import threading
import time
import zipfile
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from html import escape
from pathlib import Path
from typing import Any, Literal

from oneshelf.core.imagecheck import check_image
from oneshelf.core.text import normalize_key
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

log = logging.getLogger("oneshelf.storybooks")

_RAW = "https://raw.githubusercontent.com/global-asp"
_SITE = "https://global-asp.github.io"  # only for links shown to the reader; never requested
_REPOS = {"ar": "storybooks-arabic", "en": "storybooks-english"}  # language -> repository, Arabic first
_ACCEPT = "text/plain"  # what raw.githubusercontent.com serves every text file as
_RECHECK_S = 600.0
_KEY = re.compile(r"\d{4}")
_UNIT = re.compile(r"(\d{4})-(ar|en)")
_IMAGE = re.compile(re.escape(f"{_RAW}/gsn-imagebank/master/") + r"\d{4}/\d{2,3}\.jpg")
_STORY_URL = re.compile(
    re.escape(_RAW) + r"/storybooks-(?:arabic|english)/master/stories/(ar|en)/(\d{4})/index\.html"
)
_SHOWN_URL = re.compile(re.escape(_SITE) + r"/storybooks-(?:arabic|english)/stories/(?:ar|en)/(\d{4})/?")
_LICENCE = re.compile(r"https?://creativecommons\.org/licenses/(by|by-nc)/(3\.0|4\.0)(?:/[\w.]*)?")
_LEVEL = {"ar": "المستوى", "en": "Level"}
_LICENCE_LABEL = {"ar": "الرخصة", "en": "Licence"}
_CREDITS = {"ar": "شكر وتقدير", "en": "Credits"}


def _story_url(key: str, lang: str) -> str:
    return f"{_RAW}/{_REPOS[lang]}/master/stories/{lang}/{key}/index.html"


def _shown_url(key: str, lang: str) -> str:
    return f"{_SITE}/{_REPOS[lang]}/stories/{lang}/{key}/"


def _clean(text: str) -> str:
    return " ".join(text.split())


@dataclass(frozen=True)
class _Card:
    title: str
    level: str
    cover_url: str | None


def _parse_index(lang: str, body: str) -> dict[str, _Card]:
    link = re.compile(rf"(?:/storybooks-\w+)?/stories/{lang}/(\d{{4}})/")
    level = re.compile(r"/level(\d)$")
    out: dict[str, _Card] = {}
    for card in h.parse(body).css("div.card"):
        key = next(
            (m.group(1) for a in card.css("a") if (m := link.fullmatch(a.attributes.get("href") or ""))), None
        )
        title_el = card.css_first("h3.card-title")
        title = _clean(title_el.text()) if title_el is not None else ""
        if key is None or not title:
            continue
        grade = next(
            (m.group(1) for a in card.css("a") if (m := level.search(a.attributes.get("href") or ""))), ""
        )
        img = card.css_first("img")
        cover = (img.attributes.get("src") or "") if img is not None else ""
        out[key] = _Card(title, grade, cover if _IMAGE.fullmatch(cover) else None)
    if not out:
        raise SourceError("parse_error", "not a Storybooks story list")
    return out


@dataclass(frozen=True)
class _Story:
    title: str
    pages: tuple[tuple[str, tuple[str, ...]], ...]  # (picture URL, paragraphs); the first is the cover
    credits: tuple[str, ...]  # the colophon lines, as the site words them
    author: str | None
    licence: str
    licence_url: str
    original_url: str | None


def _parse_story(body: str) -> _Story:
    def bad(what: str) -> SourceError:
        return SourceError("parse_error", f"Storybooks story page: {what}")

    tree = h.parse(body)
    pages: list[tuple[str, tuple[str, ...]]] = []
    for i in range(1, defaults.STORYBOOKS_MAX_PAGES + 2):
        section = tree.css_first(f"#text{i:02d}")
        if section is None:
            break
        if i > defaults.STORYBOOKS_MAX_PAGES:
            raise bad("too many pages")
        img = section.css_first("img.img-responsive")
        src = (img.attributes.get("src") or "") if img is not None else ""
        if not _IMAGE.fullmatch(src):
            raise bad("a page without its picture")
        # ``.def`` is the page's own language; ``.l1`` beside it is the parallel text the site can switch to
        text = section.css_first("div.def")
        lines = tuple(x for x in map(_clean, (text.text() if text is not None else "").split("\n")) if x)
        pages.append((src, lines))
    title_el = tree.css_first("#text01 h1 span.def")
    title = _clean(title_el.text()) if title_el is not None else ""
    if not title or len(pages) < 2:
        raise bad("no title or no pages")
    colophon = tree.css_first("#colophon")
    if colophon is None:
        raise bad("no credits")
    found = set()
    for a in colophon.css("a"):
        if (a.attributes.get("rel") or "") == "license":
            m = _LICENCE.fullmatch(a.attributes.get("href") or "")
            found.add((m.group(1), m.group(2)) if m else None)
    one = next(iter(found)) if len(found) == 1 else None
    if one is None:
        raise bad("no single CC BY or CC BY-NC licence")
    kind, version = one
    credits: list[str] = []
    author = original = None
    for line in colophon.css("h5"):
        head = line.css_first("span.colophon-heading")
        if head is None:
            continue
        links = [a.attributes.get("href") or "" for a in line.css("a")]
        if any(re.search(r"/stories/\w+/?$", x) for x in links):
            continue  # the "language" line
        original = next((x for x in links if x.startswith("https://africanstorybook.org/reader")), original)
        label = _clean(head.text())
        value = _clean(line.text()).removeprefix(label).strip()
        if value:
            if not credits:
                author = value  # the writer comes first
            credits.append(f"{label} {value}")
    if not credits:
        raise bad("no credits")
    return _Story(
        title=title,
        pages=tuple(pages),
        credits=tuple(credits),
        author=author,
        licence=f"CC {kind.upper()} {version}",
        licence_url=f"https://creativecommons.org/licenses/{kind}/{version}/",
        original_url=original,
    )


# ---- the EPUB -----------------------------------------------------------------------------------
_NS = 'xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops"'
_CONTAINER = (
    '<?xml version="1.0"?><container version="1.0" '
    'xmlns="urn:oasis:names:tc:opendocument:xmlns:container"><rootfiles>'
    '<rootfile full-path="OEBPS/content.opf" media-type="application/oebps-package+xml"/>'
    "</rootfiles></container>"
)


def _xhtml(lang: str, title: str, body: str) -> str:
    direction = "rtl" if lang == "ar" else "ltr"
    return (
        '<?xml version="1.0" encoding="utf-8"?>\n'
        f'<html {_NS} lang="{lang}" xml:lang="{lang}" dir="{direction}"><head><meta charset="utf-8"/>'
        f'<title>{escape(title)}</title></head><body dir="{direction}">{body}</body></html>'
    )


def _write_epub(dest: Path, story: _Story, images: Sequence[bytes], *, key: str, lang: str) -> None:
    direction = "rtl" if lang == "ar" else "ltr"
    shown = _shown_url(key, lang)
    names = [f"p{i:02d}.xhtml" for i in range(1, len(story.pages) + 1)]
    bodies = []
    for i, (_, lines) in enumerate(story.pages):
        picture = f'<div><img src="img/{i + 1:02d}.jpg" alt=""/></div>'
        heading = f"<h1>{escape(story.title)}</h1>" if i == 0 else ""
        bodies.append(picture + heading + "".join(f"<p>{escape(x)}</p>" for x in lines if i))
    colophon = [*story.credits, f"{_LICENCE_LABEL[lang]}: {story.licence} {story.licence_url}"]
    colophon += [x for x in (story.original_url, shown) if x]
    names.append("credits.xhtml")
    bodies.append(f"<h2>{_CREDITS[lang]}</h2>" + "".join(f"<p>{escape(x)}</p>" for x in colophon))
    manifest = "".join(
        f'<item id="s{i}" href="{n}" media-type="application/xhtml+xml"/>' for i, n in enumerate(names)
    ) + "".join(
        f'<item id="i{i}" href="img/{i:02d}.jpg" media-type="image/jpeg"'
        f"{' properties="cover-image"' if i == 1 else ''}/>"
        for i in range(1, len(images) + 1)
    )
    spine = "".join(f'<itemref idref="s{i}"/>' for i in range(len(names)))
    creator = f"<dc:creator>{escape(story.author)}</dc:creator>" if story.author else ""
    modified = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    opf = (
        '<?xml version="1.0" encoding="utf-8"?>\n'
        '<package xmlns="http://www.idpf.org/2007/opf" version="3.0" unique-identifier="uid" '
        f'dir="{direction}" xml:lang="{lang}"><metadata xmlns:dc="http://purl.org/dc/elements/1.1/">'
        f'<dc:identifier id="uid">urn:globalstorybooks:{key}-{lang}</dc:identifier>'
        f"<dc:title>{escape(story.title)}</dc:title>{creator}<dc:language>{lang}</dc:language>"
        f"<dc:source>{escape(shown)}</dc:source><dc:rights>{story.licence} {story.licence_url}</dc:rights>"
        f'<meta property="dcterms:modified">{modified}</meta></metadata>'
        '<manifest><item id="nav" href="nav.xhtml" media-type="application/xhtml+xml" properties="nav"/>'
        f'{manifest}</manifest><spine page-progression-direction="{direction}">{spine}</spine></package>'
    )
    toc = _xhtml(
        lang,
        story.title,
        f'<nav epub:type="toc" id="toc"><ol><li><a href="p01.xhtml">{escape(story.title)}</a></li>'
        f'<li><a href="credits.xhtml">{_CREDITS[lang]}</a></li></ol></nav>',
    )
    with zipfile.ZipFile(dest, "w") as z:
        z.writestr(zipfile.ZipInfo("mimetype"), "application/epub+zip", compress_type=zipfile.ZIP_STORED)
        for name, data in (("META-INF/container.xml", _CONTAINER), ("OEBPS/content.opf", opf)):
            z.writestr(name, data, compress_type=zipfile.ZIP_DEFLATED)
        z.writestr("OEBPS/nav.xhtml", toc, compress_type=zipfile.ZIP_DEFLATED)
        for name, body in zip(names, bodies, strict=True):
            z.writestr(f"OEBPS/{name}", _xhtml(lang, story.title, body), compress_type=zipfile.ZIP_DEFLATED)
        for i, image in enumerate(images, 1):
            z.writestr(f"OEBPS/img/{i:02d}.jpg", image, compress_type=zipfile.ZIP_STORED)


class StorybooksAdapter:
    def __init__(
        self, http: HttpClientLike | None = None, *, clock: Callable[[], float] = time.monotonic
    ) -> None:
        self.host_classes: tuple[HostClass, ...] = h.build_host_classes(
            defaults.STORYBOOKS_HOSTS, defaults.STORYBOOKS_CLASSES
        )
        self.info = SourceInfo(
            id="storybooks",
            name="قصص Global Storybooks",
            kinds=("book",),
            languages=tuple(_REPOS),
            capabilities=frozenset({"search", "work", "catalog", "book_file"}),
            homepage_url="https://globalstorybooks.net/",
            attribution="Global Storybooks / African Storybook — Creative Commons licence per story",
            default_settings=defaults.SOURCE_DEFAULT_SETTINGS["storybooks"],
            rating_scheme=None,
            book_format="epub",
        )
        self._http = http
        self._stack: HttpStack | None = None
        self._clock = clock
        self._down: tuple[str, float] | None = None
        self._lists: dict[str, dict[str, _Card]] = {}
        self._expires = 0.0
        self._lock = threading.Lock()
        self.book_progress: Callable[[int, int | None], None] | None = None

    # ---- plumbing --------------------------------------------------------------------------
    def bind_http(self, http: HttpClientLike) -> None:
        self._http = http

    def bind_stack(self, stack: HttpStack) -> None:
        self._stack = stack
        self._http = stack.http

    def configure(self, settings: Mapping[str, Any]) -> None:
        if settings:
            raise ValueError("Global Storybooks has no settings")

    def close(self) -> None:
        if self._stack is not None:
            self._stack.close()
            self._stack = None

    def status(self) -> tuple[Literal["ok", "unavailable"], str | None]:
        if self._http is None:
            return ("unavailable", "no HTTP client bound")
        if self._down is not None:
            return ("unavailable", self._down[0])
        return ("ok", None)

    def _call(self, fn: Callable[[HttpClientLike], Any]) -> Any:
        """Transport failures mark the source down; while down nothing is sent until ``_RECHECK_S`` passed."""
        http = self._http
        if http is None:
            raise SourceError("unavailable", "Global Storybooks has no HTTP client bound")
        if self._down is not None and self._clock() - self._down[1] < _RECHECK_S:
            raise SourceError("unavailable", f"Global Storybooks unreachable ({self._down[0]})")
        try:
            result = fn(http)
        except SourceError:
            err = http.last_transport_error()
            if err in ("tls", "connect"):
                self._down = (err, self._clock())
            raise
        self._down = None
        return result

    def _text(self, url: str, ticket: Ticket | Priority) -> str:
        return str(self._call(lambda c: c.get_text(url, priority=ticket, accept=_ACCEPT)))

    # ---- catalogue -------------------------------------------------------------------------
    def _catalog(self, ticket: Ticket | Priority) -> dict[str, dict[str, _Card]]:
        """language -> story -> card. Single-flight; a list that cannot be read keeps its old copy (or is left
        out) and is tried again after ``_RECHECK_S``."""
        if not self._lock.acquire(blocking=not self._lists):
            return self._lists
        try:
            if self._lists and self._clock() < self._expires:
                return self._lists
            fresh = dict(self._lists)
            failed: SourceError | None = None
            for lang, repo in _REPOS.items():
                try:
                    fresh[lang] = _parse_index(lang, self._text(f"{_RAW}/{repo}/master/index.html", ticket))
                except SourceError as e:
                    log.warning("Storybooks %s list: %s", lang, e)
                    failed = e
            if failed is not None and not fresh:
                raise failed
            self._lists = {lang: fresh[lang] for lang in _REPOS if lang in fresh}  # Arabic stays first
            ttl = defaults.STORYBOOKS_CATALOG_TTL_S if failed is None else _RECHECK_S
            self._expires = self._clock() + ttl
            return self._lists
        finally:
            self._lock.release()

    def _cards(self, key: str, ticket: Ticket | Priority) -> dict[str, _Card]:
        """One story's cards by language, Arabic first."""
        if not isinstance(key, str) or not _KEY.fullmatch(key):
            raise SourceError("not_found", "not a Storybooks story key")
        cards = {lang: stories[key] for lang, stories in self._catalog(ticket).items() if key in stories}
        if not cards:
            raise SourceError("not_found", "no such story")
        return cards

    def _listing(self, key: str, cards: Mapping[str, _Card]) -> Listing:
        lang, first = next(iter(cards.items()))
        return Listing(
            source_key=key,
            title=first.title,
            alt_titles=tuple(c.title for c in list(cards.values())[1:]),
            description=f"{_LEVEL[lang]} {first.level}" if first.level else None,
            content_type="book",
            languages=tuple(cards),
            cover_url=first.cover_url,
            source_url=_shown_url(key, lang),
        )

    def search(
        self, query: str, page: int, *, languages: Sequence[str], content_ratings: Sequence[str] | None = None
    ) -> SearchResult:
        words = normalize_key(query).split()
        wanted = {x.lower().split("-")[0] for x in languages}
        if not words or page < 1 or (wanted and not wanted & set(_REPOS)):
            return SearchResult((), None)
        lists = self._catalog(Priority.INTERACTIVE)
        hits: list[Listing] = []
        for key in dict.fromkeys(k for stories in lists.values() for k in stories):
            cards = {lang: s[key] for lang, s in lists.items() if key in s}
            haystack = normalize_key(" ".join(c.title for c in cards.values()))
            if all(w in haystack for w in words) and (not wanted or wanted & set(cards)):
                hits.append(self._listing(key, cards))
        size = defaults.STORYBOOKS_SEARCH_PAGE_SIZE
        end = page * size
        return SearchResult(tuple(hits[end - size : end]), page + 1 if end < len(hits) else None)

    def latest(self, page: int, *, ticket: Ticket | None = None) -> SearchResult:
        raise SourceError("capability", "this source has no latest list")

    def resolve_url(self, url: str) -> str | None:
        clean = url.strip()
        if m := _SHOWN_URL.fullmatch(clean):
            return m.group(1)
        if m := _STORY_URL.fullmatch(clean):
            return m.group(2)
        return None

    def get_work(self, source_key: str) -> WorkMeta:
        """The list entry plus the story page's credits and licence."""
        cards = self._cards(source_key, Priority.INTERACTIVE)
        base = self._listing(source_key, cards)
        lang = next(iter(cards))
        story = _parse_story(self._text(_story_url(source_key, lang), Priority.INTERACTIVE))
        about = (base.description, *story.credits, f"{_LICENCE_LABEL[lang]}: {story.licence}")
        fields = {f: getattr(base, f) for f in base.__dataclass_fields__}
        fields.update(creator=story.author, description="\n".join(x for x in about if x))
        # "auto": the reader takes each EPUB's own direction (Arabic right-to-left, English left-to-right)
        return WorkMeta(**fields, reading_direction="auto")

    def list_units(
        self,
        source_key: str,
        language: str,
        *,
        ticket: Ticket | None = None,
        progress: Callable[[Sequence[UnitMeta]], bool] | None = None,
    ) -> CatalogResult:
        card = self._cards(source_key, ticket or Priority.INTERACTIVE).get(language)
        units: tuple[UnitMeta, ...] = ()
        if card is not None:
            units = (
                UnitMeta(
                    source_key=f"{source_key}-{language}",
                    title=card.title,
                    unit_type="one_shot",
                    availability="available",
                ),
            )
        if progress is not None and units:
            progress(units)
        return CatalogResult(units, complete=True)

    # ---- the book and the cover ------------------------------------------------------------
    def book_file(self, unit_key: str, *, ticket: Ticket | None = None) -> FileRef:
        m = _UNIT.fullmatch(unit_key) if isinstance(unit_key, str) else None
        if m is None:
            raise SourceError("not_found", "not a Storybooks unit key")
        return FileRef(url=_story_url(m.group(1), m.group(2)), format="epub")

    def _image(self, url: str, ticket: Ticket) -> FetchedImage:
        cap = defaults.STORYBOOKS_IMAGE_MAX_BYTES
        res = self._call(lambda c: c.get_bytes(url, priority=ticket, max_bytes=cap))
        return FetchedImage(res.data, check_image(res.data, max_bytes=cap).media_type)

    def fetch_book(self, ref: FileRef, dest: Path, *, max_bytes: int, ticket: Ticket) -> int:
        if ref.format != "epub":
            raise SourceError("capability", "Storybooks are read as EPUB")
        m = _STORY_URL.fullmatch(ref.url)
        if m is None or ref.url != _story_url(m.group(2), m.group(1)):
            raise SourceError("forbidden_host", "not a Storybooks story page")
        lang, key = m.group(1), m.group(2)
        cap = min(max_bytes, defaults.BOOK_MAX_BYTES)
        story = _parse_story(self._text(ref.url, ticket))
        images: list[bytes] = []
        total = 0
        for url, _ in story.pages:
            if ticket.aborted:
                raise SourceError("preempted", "stopped by the download engine")
            image = self._image(url, ticket)
            if image.media_type != "image/jpeg":
                raise SourceError("parse_error", "a story picture that is not a JPEG")
            total += len(image.data)
            if total > cap:
                raise SourceError("too_large", "the story exceeds the size cap")
            images.append(image.data)
            if self.book_progress is not None:
                self.book_progress(total, None)
        try:
            _write_epub(dest, story, images, key=key, lang=lang)
            size = dest.stat().st_size
            if size > cap:
                raise SourceError("too_large", "the story exceeds the size cap")
        except (SourceError, OSError):
            dest.unlink(missing_ok=True)
            raise
        return size

    def fetch_cover(self, url: str, *, ticket: Ticket) -> FetchedImage:
        if not _IMAGE.fullmatch(url):
            raise SourceError("forbidden_host", "cover is not a Storybooks picture")
        return self._image(url, ticket)

    def page_descriptor(self, unit_key: str, *, ticket: Ticket) -> PageDescriptor:
        raise SourceError("capability", "Storybooks are read as EPUB, not as page images")

    def fetch_page(self, unit_key: str, desc: PageDescriptor, index: int, *, ticket: Ticket) -> FetchedImage:
        raise SourceError("capability", "Storybooks are read as EPUB, not as page images")
