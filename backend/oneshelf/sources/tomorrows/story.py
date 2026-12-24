"""Reading the site's HTML (month listing, story page) and writing one story as EPUB 3.

The licence has no-derivatives: the story's words and their markup are kept as written. Only what the reader
must not run or cannot show is left out (scripts, forms, embeds, pictures, attributes; a link keeps its text).
"""

from __future__ import annotations

import re
import zipfile
from dataclasses import dataclass
from datetime import UTC, datetime
from html import escape
from pathlib import Path

from oneshelf.sources import html as h
from oneshelf.sources.base import SourceError

LICENSE_NAME = "Creative Commons Attribution-NonCommercial-NoDerivs 3.0"
LICENSE_URL = "https://creativecommons.org/licenses/by-nc-nd/3.0/"

STORY_PATH = re.compile(r"(?P<y>\d{4})/(?P<m>\d{2})/(?P<d>\d{2})/(?P<slug>[a-z0-9_%-]{1,200})")
_STORY_URL = re.compile(rf"https://365tomorrows\.com/{STORY_PATH.pattern}/")
_AUTHOR = re.compile(r"^Author\s*:\s*(.+)$", re.IGNORECASE)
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
        "hr",
        "pre",
        "code",
        "sup",
        "sub",
        "div",
        "small",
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
        "object",
        "embed",
        "video",
        "audio",
    ]
)
_MAX_DEPTH = 24
_XML_BAD = re.compile("[^\t\n\r\x20-\ud7ff\ue000-\ufffd\U00010000-\U0010ffff]")


def story_path(url: str) -> str | None:
    """``yyyy/mm/dd/slug`` of a story's address, else None."""
    found = _STORY_URL.fullmatch(url.strip())
    return None if found is None else "/".join(found.group("y", "m", "d", "slug"))


@dataclass(frozen=True)
class Entry:
    path: str  # yyyy/mm/dd/slug
    title: str
    author: str | None


def _author(article: h.Node) -> str | None:
    for para in article.css("p strong"):
        found = _AUTHOR.match(h.text(para))
        if found:
            return found.group(1).strip() or None
    return None


def month_entries(doc: h.HTMLParser) -> list[Entry]:
    """The stories of one page of a month's listing, in the page's order (newest first)."""
    out: list[Entry] = []
    for article in doc.css("article.et_pb_post"):
        link = article.css_first("h2.entry-title a")
        path = None if link is None else story_path(link.attributes.get("href") or "")
        title = h.text(link)
        if path is not None and title:
            out.append(Entry(path, title, _author(article)))
    return out


def has_older(doc: h.HTMLParser) -> bool:
    return doc.css_first("div.pagination div.alignleft a") is not None


def _xml(text: str) -> str:
    return escape(_XML_BAD.sub("", text), quote=False)


def _markup(node: h.Node, depth: int) -> str:
    out = []
    for child in node.iter(include_text=True):
        tag = child.tag
        if tag == "-text":
            out.append(_xml(child.text_content or ""))
        elif tag is None or tag.startswith(("-", "_", "!")) or tag in _DROPPED:
            continue
        elif tag in _VOID:
            out.append(f"<{tag}/>")
        elif depth >= _MAX_DEPTH:
            out.append(_xml(child.text(strip=False)))
        elif tag in _KEPT:
            out.append(f"<{tag}>{_markup(child, depth + 1)}</{tag}>")
        else:
            out.append(_markup(child, depth + 1))
    return "".join(out)


@dataclass(frozen=True)
class Story:
    title: str
    author: str | None
    body: str  # XHTML


def parse_story(page: str) -> Story:
    article = h.parse(page).css_first("article")
    content = None if article is None else article.css_first("div.entry-content")
    if article is None or content is None:
        raise SourceError("parse_error", "no story on the 365tomorrows page")
    title = h.text(article.css_first("h1.entry-title"))
    if not title or not h.text(content):
        raise SourceError("parse_error", "an empty story on the 365tomorrows page")
    return Story(title, _author(article), _markup(content, 0).strip())


_NS = 'xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops"'
_CONTAINER = (
    '<?xml version="1.0"?><container version="1.0" '
    'xmlns="urn:oasis:names:tc:opendocument:xmlns:container"><rootfiles>'
    '<rootfile full-path="OEBPS/content.opf" media-type="application/oebps-package+xml"/>'
    "</rootfiles></container>"
)


def _xhtml(title: str, body: str) -> str:
    return (
        '<?xml version="1.0" encoding="utf-8"?>\n'
        f'<html {_NS} lang="en" xml:lang="en" dir="ltr"><head><meta charset="utf-8"/>'
        f'<title>{_xml(title)}</title></head><body dir="ltr">{body}</body></html>'
    )


def write_epub(dest: Path, story: Story, *, url: str, key: str) -> None:
    author = story.author or "365tomorrows"
    by = f"<p>{_xml(story.author)}</p>" if story.author else ""
    about = (
        f"<h1>{_xml(story.title)}</h1>{by}"
        f"<p>First published by 365tomorrows: {_xml(url)}</p>"
        f"<p>Licence: {LICENSE_NAME} ({LICENSE_URL}). Shown without changes.</p>"
    )
    chapters = (
        ("story.xhtml", story.title, f"<h1>{_xml(story.title)}</h1>{story.body}"),
        ("about.xhtml", "Credit and licence", about),
    )
    manifest = "".join(
        f'<item id="c{i}" href="{n}" media-type="application/xhtml+xml"/>'
        for i, (n, _, _) in enumerate(chapters)
    )
    spine = "".join(f'<itemref idref="c{i}"/>' for i in range(len(chapters)))
    modified = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    opf = (
        '<?xml version="1.0" encoding="utf-8"?>\n'
        '<package xmlns="http://www.idpf.org/2007/opf" version="3.0" unique-identifier="uid" xml:lang="en">'
        '<metadata xmlns:dc="http://purl.org/dc/elements/1.1/">'
        f'<dc:identifier id="uid">urn:365tomorrows:{_xml(key)}</dc:identifier>'
        f"<dc:title>{_xml(story.title)}</dc:title><dc:creator>{_xml(author)}</dc:creator>"
        f"<dc:language>en</dc:language><dc:rights>{LICENSE_NAME}</dc:rights>"
        f'<meta property="dcterms:modified">{modified}</meta></metadata>'
        '<manifest><item id="nav" href="nav.xhtml" media-type="application/xhtml+xml" properties="nav"/>'
        f"{manifest}</manifest><spine>{spine}</spine></package>"
    )
    links = "".join(f'<li><a href="{n}">{_xml(t)}</a></li>' for n, t, _ in chapters)
    nav = _xhtml(story.title, f'<nav epub:type="toc" id="toc"><ol>{links}</ol></nav>')
    with zipfile.ZipFile(dest, "w") as z:
        z.writestr(zipfile.ZipInfo("mimetype"), "application/epub+zip", compress_type=zipfile.ZIP_STORED)
        for name, data in (
            ("META-INF/container.xml", _CONTAINER),
            ("OEBPS/content.opf", opf),
            ("OEBPS/nav.xhtml", nav),
            *((f"OEBPS/{n}", _xhtml(t, body)) for n, t, body in chapters),
        ):
            z.writestr(name, data, compress_type=zipfile.ZIP_DEFLATED)
