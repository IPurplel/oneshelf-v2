"""SciDev.Net (www.scidev.net): science-and-development journalism, the Arabic MENA edition and the English global
edition, written content under Creative Commons Attribution (docs/source-ledger/scidev.md).

A work is one section of one edition (``source_key`` = ``mena/news``), a unit is one article
(``mena/news/<slug>``), read as a small EPUB of the article's text. A section's units come from its RSS feed,
ten articles a page. Pictures are not part of the licence and are left out, as are the advertisements.
"""

from __future__ import annotations

import re
import zipfile
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from html import escape
from pathlib import Path
from typing import Any, Literal

from defusedxml import ElementTree as SafeET  # type: ignore[import-untyped]  # no stubs; same as epub.py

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

_SITE = "https://www.scidev.net"
_NAME = "SciDev.Net"
_SLUG = r"[A-Za-z0-9%_.~-]{1,700}"


@dataclass(frozen=True)
class _Edition:
    language: str
    direction: Literal["rtl", "ltr"]
    licence: str
    licence_url: str
    description: str


# the version each edition's own terms name (ledger section 3)
_EDITIONS = {
    "mena": _Edition(
        "ar",
        "rtl",
        "المشاع الإبداعي: النِّسبَة 2.0 (CC BY 2.0)",
        "https://creativecommons.org/licenses/by/2.0/",
        "صحافة العلوم والتنمية من نسخة الشرق الأوسط وشمال أفريقيا.",
    ),
    "global": _Edition(
        "en",
        "ltr",
        "Creative Commons Attribution 3.0 (CC BY 3.0)",
        "https://creativecommons.org/licenses/by/3.0/",
        "Science and development journalism from the global edition.",
    ),
}
# Arabic first. Left out: sponsored content, audio and video, data graphics, "spotlight" packages (links and
# pictures) and the practical guides (reference material, owner rule).
_SECTIONS: dict[str, str] = {
    "mena/news": "أخبار",
    "mena/features": "تحليلات",
    "mena/scidev-net-investigates": "تحقيقات معمقة",
    "mena/opinions": "مقالات رأي",
    "mena/editorials": "افتتاحيات",
    "mena/analysis-blog": "مدونات المحللين",
    "mena/scidev-net-at-large": "SciDev.Net من الحدث",
    "mena/role-models": "نماذج تُحتَذى",
    "global/news": "News",
    "global/features": "Features",
    "global/scidev-net-investigates": "In-depth",
    "global/opinions": "Opinion",
    "global/editorials": "Editorials",
    "global/scidev-net-at-large": "SciDev.Net at large",
    "global/role-models": "Role models",
}
_WORDS = {"mena": "scidev.net علوم العلوم", "global": "scidev.net science"}
_ARTICLE = re.compile(rf"(?P<section>(?:mena|global)/[a-z-]+)/(?P<slug>{_SLUG})")
_ARTICLE_URL = re.compile(rf"https://www\.scidev\.net/{_ARTICLE.pattern}/")
_SECTION_URL = re.compile(r"https://www\.scidev\.net/(mena|global)/content/([a-z-]+)/")


def _article_key(url: str) -> str | None:
    found = _ARTICLE_URL.fullmatch(url.strip())
    if found is None or found["section"] not in _SECTIONS or found["slug"] in (".", ".."):
        return None
    return f"{found['section']}/{found['slug']}"


def _section(source_key: str) -> str:
    if source_key not in _SECTIONS:
        raise SourceError("not_found", "not a SciDev.Net section")
    return source_key


def _section_url(key: str) -> str:
    edition, name = key.split("/")
    return f"{_SITE}/{edition}/content/{name}/"


def _listing(key: str) -> Listing:
    edition = _EDITIONS[key.split("/")[0]]
    return Listing(
        source_key=key,
        title=f"{_NAME}: {_SECTIONS[key]}",
        description=edition.description,
        creator=_NAME,
        content_type="book",
        original_language=edition.language,
        languages=(edition.language,),
        cover_url=None,
        source_url=_section_url(key),
        content_rating=None,
    )


# ---- one article ----------------------------------------------------------------------------
_KEPT = frozenset(
    [
        "p",
        "br",
        "em",
        "i",
        "strong",
        "b",
        "u",
        "s",
        "blockquote",
        "ul",
        "ol",
        "li",
        "h2",
        "h3",
        "h4",
        "h5",
        "hr",
        "pre",
        "code",
        "sup",
        "sub",
        "small",
        "table",
        "thead",
        "tbody",
        "tr",
        "td",
        "th",
        "div",
    ]
)
_VOID = frozenset({"br", "hr"})
_DROPPED = frozenset(
    [
        "script",
        "style",
        "iframe",
        "noscript",
        "form",
        "button",
        "input",
        "select",
        "textarea",
        "svg",
        "img",
        "figure",
        "figcaption",
        "object",
        "embed",
        "video",
        "audio",
    ]
)
_DROPPED_CLASSES = ("wp-caption", "scide-")  # a picture's caption; the site's advertisement boxes
_SHORTCODE = re.compile(r"\[related-articles[^\]]*\]")
_MAX_DEPTH = 24
_XML_BAD = re.compile("[^\t\n\r\x20-\ud7ff\ue000-\ufffd\U00010000-\U0010ffff]")


def _xml(text: str) -> str:
    return escape(_XML_BAD.sub("", text), quote=False)


def _markup(node: h.Node, depth: int = 0) -> str:
    out = []
    for child in node.iter(include_text=True):
        tag = child.tag
        if tag == "-text":
            out.append(_xml(_SHORTCODE.sub("", child.text_content or "")))
            continue
        if tag is None or tag.startswith(("-", "_", "!")) or tag in _DROPPED:
            continue
        attrs = child.attributes
        if "data-advanced-ads-id" in attrs or any(c in (attrs.get("class") or "") for c in _DROPPED_CLASSES):
            continue
        if tag in _VOID:
            out.append(f"<{tag}/>")
        elif depth >= _MAX_DEPTH:
            out.append(_xml(child.text(strip=False)))
        elif tag in _KEPT:
            out.append(f"<{tag}>{_markup(child, depth + 1)}</{tag}>")
        else:
            out.append(_markup(child, depth + 1))
    return "".join(out)


@dataclass(frozen=True)
class _Article:
    title: str
    author: str | None
    published: str | None  # yyyy-mm-dd
    body: str  # XHTML


def _parse(page: str) -> _Article:
    doc = h.parse(page)
    if doc.css_first(".republish-popup") is None:  # the licence offer every article of the site carries
        raise SourceError("capability", "SciDev.Net does not offer this page for republishing")
    title = h.text(doc.css_first("h1.fl-heading"))
    content = doc.css_first("div.fl-module-fl-post-content div.fl-module-content")
    if content is None or not title or not h.text(content):
        raise SourceError("parse_error", "no article on the SciDev.Net page")
    byline = h.text(doc.css_first("div.heading-link h4"))
    author = byline.partition(":")[2].strip() or None
    meta = h.json_ld(doc, "WebPage") or {}
    published = str(meta.get("datePublished") or "")[:10] or None
    return _Article(title, author, published, _markup(content).strip())


_NS = 'xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops"'
_CONTAINER = (
    '<?xml version="1.0"?><container version="1.0" '
    'xmlns="urn:oasis:names:tc:opendocument:xmlns:container"><rootfiles>'
    '<rootfile full-path="OEBPS/content.opf" media-type="application/oebps-package+xml"/>'
    "</rootfiles></container>"
)


def _write_epub(dest: Path, article: _Article, *, url: str, key: str) -> None:
    edition = _EDITIONS[key.split("/")[0]]
    lang, direction = edition.language, edition.direction
    arabic = lang == "ar"

    def xhtml(title: str, body: str) -> str:
        return (
            '<?xml version="1.0" encoding="utf-8"?>\n'
            f'<html {_NS} lang="{lang}" xml:lang="{lang}" dir="{direction}"><head><meta charset="utf-8"/>'
            f'<title>{_xml(title)}</title></head><body dir="{direction}">{body}</body></html>'
        )

    author = article.author or _NAME
    heading = f"<h1>{_xml(article.title)}</h1>"
    by = "".join(f"<p>{_xml(x)}</p>" for x in (article.author, article.published) if x)
    about = (
        f"{heading}{by}"
        f"<p>{'نُشر أولًا على' if arabic else 'First published by'} {_NAME}: <bdi>{_xml(url)}</bdi></p>"
        f"<p><bdi>{_SITE}/{key.split('/')[0]}/</bdi></p>"
        f"<p>{_xml(edition.licence)}: <bdi>{edition.licence_url}</bdi></p>"
        f"<p>{'النص فقط؛ حُذفت الصور والإعلانات.' if arabic else 'Text only: pictures and advertisements are left out.'}</p>"
    )
    credit = "المصدر والرخصة" if arabic else "Credit and licence"
    chapters = (
        ("article.xhtml", article.title, f"{heading}{by}{article.body}"),
        ("about.xhtml", credit, about),
    )
    manifest = "".join(
        f'<item id="c{i}" href="{n}" media-type="application/xhtml+xml"/>'
        for i, (n, _, _) in enumerate(chapters)
    )
    spine = "".join(f'<itemref idref="c{i}"/>' for i in range(len(chapters)))
    modified = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    opf = (
        '<?xml version="1.0" encoding="utf-8"?>\n'
        f'<package xmlns="http://www.idpf.org/2007/opf" version="3.0" unique-identifier="uid" xml:lang="{lang}">'
        '<metadata xmlns:dc="http://purl.org/dc/elements/1.1/">'
        f'<dc:identifier id="uid">urn:scidev:{_xml(key)}</dc:identifier>'
        f"<dc:title>{_xml(article.title)}</dc:title><dc:creator>{_xml(author)}</dc:creator>"
        f"<dc:language>{lang}</dc:language><dc:rights>{_xml(edition.licence)}</dc:rights>"
        f'<meta property="dcterms:modified">{modified}</meta></metadata>'
        '<manifest><item id="nav" href="nav.xhtml" media-type="application/xhtml+xml" properties="nav"/>'
        f'{manifest}</manifest><spine page-progression-direction="{direction}">{spine}</spine></package>'
    )
    links = "".join(f'<li><a href="{n}">{_xml(t)}</a></li>' for n, t, _ in chapters)
    nav = xhtml(article.title, f'<nav epub:type="toc" id="toc"><ol>{links}</ol></nav>')
    with zipfile.ZipFile(dest, "w") as z:
        z.writestr(zipfile.ZipInfo("mimetype"), "application/epub+zip", compress_type=zipfile.ZIP_STORED)
        for name, data in (
            ("META-INF/container.xml", _CONTAINER),
            ("OEBPS/content.opf", opf),
            ("OEBPS/nav.xhtml", nav),
            *((f"OEBPS/{n}", xhtml(t, body)) for n, t, body in chapters),
        ):
            z.writestr(name, data, compress_type=zipfile.ZIP_DEFLATED)


class ScidevAdapter:
    def __init__(self, *, http: HttpClientLike | None = None) -> None:
        self.host_classes: tuple[HostClass, ...] = h.build_host_classes(
            defaults.SCIDEV_HOSTS, defaults.SCIDEV_CLASSES
        )
        self.info = SourceInfo(
            id="scidev",
            name=_NAME,
            kinds=("book",),
            languages=("ar", "en"),
            capabilities=frozenset({"search", "work", "catalog", "book_file", "latest"}),
            homepage_url=f"{_SITE}/mena/",
            attribution="SciDev.Net and each article's author, Creative Commons Attribution",
            default_settings=defaults.SOURCE_DEFAULT_SETTINGS["scidev"],
            rating_scheme=None,
            progressive_catalog=True,
            book_format="epub",
        )
        self._http = http
        self._stack: HttpStack | None = None

    # ---- plumbing --------------------------------------------------------------------------
    def bind_http(self, http: HttpClientLike) -> None:
        self._http = http

    def bind_stack(self, stack: HttpStack) -> None:
        self._stack = stack
        self.bind_http(stack.http)

    def configure(self, settings: Mapping[str, Any]) -> None:
        if settings:
            raise ValueError("SciDev.Net has no settings")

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

    def _client(self) -> HttpClientLike:
        if self._http is None:
            raise SourceError("unavailable", "SciDev.Net has no HTTP client bound")
        return self._http

    # ---- search / latest / work ------------------------------------------------------------
    def search(
        self,
        query: str,
        page: int,
        *,
        languages: Sequence[str],
        content_ratings: Sequence[str] | None = None,
    ) -> SearchResult:
        """Matches the collections' names (no request). Article titles are not searched."""
        wanted = {x.lower().split("-")[0] for x in languages}
        linked = self.resolve_url(query)
        words = query.casefold().split()
        if page != 1 or not (linked or words):
            return SearchResult((), None)
        items = []
        for key, name in _SECTIONS.items():
            edition = key.split("/")[0]
            if wanted and _EDITIONS[edition].language not in wanted:
                continue
            haystack = f"{_WORDS[edition]} {name}".casefold()
            if key == linked or (linked is None and all(w in haystack for w in words)):
                items.append(_listing(key))
        return SearchResult(tuple(items), None)

    def latest(self, page: int, *, ticket: Ticket | None = None) -> SearchResult:
        """The collections themselves, Arabic first; no request."""
        if page != 1:
            return SearchResult((), None)
        return SearchResult(tuple(_listing(k) for k in _SECTIONS)[: defaults.LATEST_ROW_LIMIT], None)

    def resolve_url(self, url: str) -> str | None:
        url = url.strip()
        article = _article_key(url)
        if article is not None:
            return article.rsplit("/", 1)[0]
        found = _SECTION_URL.fullmatch(url)
        key = None if found is None else f"{found[1]}/{found[2]}"
        return key if key in _SECTIONS else None

    def get_work(self, source_key: str) -> WorkMeta:
        lst = _listing(_section(source_key))
        return WorkMeta(
            **{f: getattr(lst, f) for f in lst.__dataclass_fields__},
            reading_direction=_EDITIONS[source_key.split("/")[0]].direction,
        )

    # ---- catalogue -------------------------------------------------------------------------
    def list_units(
        self,
        source_key: str,
        language: str,
        *,
        ticket: Ticket | None = None,
        progress: Callable[[Sequence[UnitMeta]], bool] | None = None,
    ) -> CatalogResult:
        key = _section(source_key)
        if language.lower().split("-")[0] != _EDITIONS[key.split("/")[0]].language:
            return CatalogResult((), complete=True)
        feed = f"{_section_url(key)}feed/"
        units: dict[str, UnitMeta] = {}  # newest first, as the feed lists them
        complete = stopped = False
        for number in range(1, defaults.SCIDEV_MAX_FEED_PAGES + 1):
            url = feed if number == 1 else f"{feed}?paged={number}"
            try:
                body = self._client().get_text(
                    url, priority=ticket or Priority.INTERACTIVE, accept="application/rss+xml"
                )
            except SourceError as e:
                if e.code != "not_found" or number == 1:
                    raise
                complete = True  # past the last page
                break
            batch = [u for u in _feed_units(body) if u.source_key not in units]
            if not batch:
                if not units:
                    raise SourceError("parse_error", "no articles in the SciDev.Net feed")
                complete = True
                break
            units.update((u.source_key, u) for u in batch)
            if progress is not None and not progress(batch):
                stopped = True
                break
        return CatalogResult(tuple(reversed(units.values())), complete=complete, stopped_early=stopped)

    # ---- book file -------------------------------------------------------------------------
    def book_file(self, unit_key: str, *, ticket: Ticket | None = None) -> FileRef:
        if _article_key(f"{_SITE}/{unit_key}/") != unit_key:
            raise SourceError("not_found", "not a SciDev.Net article")
        return FileRef(url=f"{_SITE}/{unit_key}/", format="epub")

    def fetch_book(self, ref: FileRef, dest: Path, *, max_bytes: int, ticket: Ticket) -> int:
        key = _article_key(ref.url)
        if key is None:
            raise SourceError("forbidden_host", "not a SciDev.Net article address")
        if ref.format != "epub":
            raise SourceError("capability", "SciDev.Net articles are read as EPUB")
        article = _parse(self._client().get_text(ref.url, priority=ticket, accept="text/html"))
        try:
            _write_epub(dest, article, url=ref.url, key=key)
            size = dest.stat().st_size
            if size > max_bytes:
                raise SourceError("too_large", "the article exceeds the size cap")
        except (SourceError, OSError):
            dest.unlink(missing_ok=True)
            raise
        return size

    # ---- not supported ---------------------------------------------------------------------
    def fetch_cover(self, url: str, *, ticket: Ticket) -> FetchedImage:
        raise SourceError("capability", "SciDev.Net collections have no covers")

    def page_descriptor(self, unit_key: str, *, ticket: Ticket) -> PageDescriptor:
        raise SourceError("capability", "SciDev.Net articles are read as EPUB, not as page images")

    def fetch_page(self, unit_key: str, desc: PageDescriptor, index: int, *, ticket: Ticket) -> FetchedImage:
        raise SourceError("capability", "SciDev.Net articles are read as EPUB, not as page images")


def _feed_units(body: str) -> list[UnitMeta]:
    try:
        posts = SafeET.fromstring(body.encode()).findall("./channel/item")
    except (SafeET.ParseError, ValueError) as e:  # defusedxml's errors subclass ValueError
        raise SourceError("parse_error", "a SciDev.Net feed is not readable XML") from e
    out = []
    for post in posts:
        key = _article_key(post.findtext("link") or "")
        title = (post.findtext("title") or "").strip()
        if key is None or not title:
            continue
        try:
            published = parsedate_to_datetime(post.findtext("pubDate") or "").date().isoformat()
        except ValueError:
            published = None
        out.append(
            UnitMeta(
                source_key=key,
                title=title,
                unit_type="chapter",
                published_at=published,
                availability="available",
            )
        )
    return out
