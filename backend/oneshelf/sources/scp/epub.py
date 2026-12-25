"""One wiki page -> EPUB 3. The words and their plain markup are kept, what a reader unfolds by clicking
included; scripts, frames, pictures (their licences vary page by page), attributes and the wiki's controls are
left out, and a link keeps only its text. The page's own citation box is carried over as its credits."""

from __future__ import annotations

import re
import zipfile
from dataclasses import dataclass
from datetime import UTC, datetime
from html import escape
from pathlib import Path

from oneshelf.sources import html as h
from oneshelf.sources.base import SourceError

LICENCE_URL = "https://creativecommons.org/licenses/by-sa/3.0/"
_MAX_DEPTH = 40
_KEPT = frozenset(
    [
        "p",
        "h1",
        "h2",
        "h3",
        "h4",
        "h5",
        "h6",
        "em",
        "i",
        "b",
        "strong",
        "u",
        "s",
        "cite",
        "sup",
        "sub",
        "small",
        "blockquote",
        "ul",
        "ol",
        "li",
        "dl",
        "dt",
        "dd",
        "table",
        "tbody",
        "thead",
        "tr",
        "td",
        "th",
        "pre",
        "tt",
        "code",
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
        "object",
        "embed",
        "video",
        "audio",
    ]
)
# the wiki's controls and navigation, and pictures with their captions
_CHROME = (
    ".page-rate-widget-box",
    ".creditRate",
    ".creditButtonStandalone",
    ".footer-wikiwalk-nav",
    ".scp-image-block",
    ".collapsible-block-folded",
    ".collapsible-block-unfolded-link",
    "#u-adult-warning .choice",
)
# hidden until a click, and part of the text: folded blocks and the tabs behind the first one
_UNFOLDS = "collapsible-block-unfolded"
_TAB = "wiki-tab-"
_PLACEHOLDER = re.compile(r"\{\$[A-Za-z0-9_-]+\}")  # a wiki template's argument that nobody filled in
_AUTHOR = re.compile(r"[\"”] by (.+?), from the SCP Wiki")
_XML_BAD = re.compile("[^\t\n\r\x20-\ud7ff\ue000-\ufffd\U00010000-\U0010ffff]")
_NS = 'xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops"'
_CONTAINER = (
    '<?xml version="1.0"?><container version="1.0" '
    'xmlns="urn:oasis:names:tc:opendocument:xmlns:container"><rootfiles>'
    '<rootfile full-path="OEBPS/content.opf" media-type="application/oebps-package+xml"/>'
    "</rootfiles></container>"
)


def _xml(text: str) -> str:
    return escape(_XML_BAD.sub("", text), quote=True)


def _markup(node: h.Node, depth: int = 0) -> str:
    out = []
    for child in node.iter(include_text=True):
        tag = child.tag
        if tag == "-text":
            words = _PLACEHOLDER.sub("", child.text_content or "")
            out.append(escape(_XML_BAD.sub("", words), quote=False))
        elif tag is None or tag.startswith(("-", "_", "!")) or tag in _DROPPED:
            continue
        elif tag in _VOID:
            out.append(f"<{tag}/>")
        elif depth >= _MAX_DEPTH:
            out.append(escape(_XML_BAD.sub("", child.text(strip=False)), quote=False))
        elif tag in _KEPT:
            out.append(f"<{tag}>{_markup(child, depth + 1)}</{tag}>")
        else:
            out.append(_markup(child, depth + 1))
    return "".join(out)


@dataclass(frozen=True)
class Article:
    title: str
    body: str  # XHTML
    credits: str  # XHTML of the page's citation box, may be empty
    author: str | None


def _drop_hidden(content: h.Node) -> None:
    """Take out what the page itself never shows: a theme's own CSS listing, unused parts of a template, and the
    adult notice's warnings that this page does not set."""
    for warning in content.css("#u-adult-warning .content-descriptor span"):
        if "display:block" not in _style(warning):
            warning.decompose()
    for note in content.css("#u-adult-warning p"):
        if "click Continue" in h.text(note):
            note.decompose()
    hidden = [
        node
        for node in content.css("[style]")
        if "display:none" in _style(node)
        and _UNFOLDS not in (node.attributes.get("class") or "")
        and not (node.attributes.get("id") or "").startswith(_TAB)
    ]
    for node in reversed(hidden):  # inner ones first: an outer one takes its own with it
        node.decompose()


def _style(node: h.Node) -> str:
    return "".join((node.attributes.get("style") or "").lower().split())


def parse_page(source: str) -> Article:
    doc = h.parse(source)
    content = doc.css_first("#page-content")
    if content is None:
        raise SourceError("parse_error", "no article on the page")
    for selector in _CHROME:
        for node in content.css(selector):
            node.decompose()
    _drop_hidden(content)
    credit_parts, author = [], None
    for box in content.css(".licensebox"):
        for block in box.css("blockquote"):
            found = _AUTHOR.search(h.text(block))
            author = author or (found.group(1).strip(" \"'“”") if found else None)
        for note in box.css("p"):
            if "how to use this component" in h.text(note):
                note.decompose()
        credit_parts.append(_markup(box, 1))
        box.decompose()
    if not h.text(content):
        raise SourceError("parse_error", "no text on the page")
    return Article(
        h.text(doc.css_first("#page-title")), _markup(content), "".join(credit_parts), author or None
    )


def _xhtml(title: str, body: str) -> str:
    return (
        '<?xml version="1.0" encoding="utf-8"?>\n'
        f'<html {_NS} lang="en" xml:lang="en" dir="ltr"><head><meta charset="utf-8"/>'
        f'<title>{_xml(title)}</title></head><body dir="ltr">{body}</body></html>'
    )


def write_epub(dest: Path, article: Article, *, title: str, key: str) -> None:
    url = f"https://scpwiki.com/{key}"
    who = article.author or "its authors (see the page history)"
    credits_page = (
        f"<h2>Licence and credits</h2><p>“{_xml(title)}” by {_xml(who)}, from the SCP Wiki. "
        f"Source: {_xml(url)}</p>"
        f"<p>Licensed under CC BY-SA 3.0: {LICENCE_URL}</p>"
        "<p>Changed for reading here: pictures, interactive parts, links and page controls are left out and "
        f"the layout is simplified.</p>{article.credits}"
    )
    chapters = [(title, f"<h1>{_xml(title)}</h1>{article.body}"), ("Licence and credits", credits_page)]
    names = [f"s{i:04d}.xhtml" for i in range(1, len(chapters) + 1)]
    manifest = "".join(
        f'<item id="s{i}" href="{n}" media-type="application/xhtml+xml"/>' for i, n in enumerate(names, 1)
    )
    spine = "".join(f'<itemref idref="s{i}"/>' for i in range(1, len(names) + 1))
    modified = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    creator = f"<dc:creator>{_xml(article.author)}</dc:creator>" if article.author else ""
    opf = (
        '<?xml version="1.0" encoding="utf-8"?>\n'
        '<package xmlns="http://www.idpf.org/2007/opf" version="3.0" unique-identifier="uid" xml:lang="en">'
        '<metadata xmlns:dc="http://purl.org/dc/elements/1.1/">'
        f'<dc:identifier id="uid">urn:scp:{_xml(key)}</dc:identifier>'
        f"<dc:title>{_xml(title)}</dc:title>{creator}<dc:language>en</dc:language>"
        f"<dc:source>{_xml(url)}</dc:source><dc:rights>CC BY-SA 3.0 {LICENCE_URL}</dc:rights>"
        f'<meta property="dcterms:modified">{modified}</meta></metadata>'
        '<manifest><item id="nav" href="nav.xhtml" media-type="application/xhtml+xml" properties="nav"/>'
        f"{manifest}</manifest><spine>{spine}</spine></package>"
    )
    links = "".join(
        f'<li><a href="{n}">{_xml(t[:120])}</a></li>' for n, (t, _) in zip(names, chapters, strict=True)
    )
    nav = _xhtml(title, f'<nav epub:type="toc" id="toc"><ol>{links}</ol></nav>')
    with zipfile.ZipFile(dest, "w") as z:
        z.writestr(zipfile.ZipInfo("mimetype"), "application/epub+zip", compress_type=zipfile.ZIP_STORED)
        for name, data in (
            ("META-INF/container.xml", _CONTAINER),
            ("OEBPS/content.opf", opf),
            ("OEBPS/nav.xhtml", nav),
            *((f"OEBPS/{n}", _xhtml(t, body)) for n, (t, body) in zip(names, chapters, strict=True)),
        ):
            z.writestr(name, data, compress_type=zipfile.ZIP_DEFLATED)
