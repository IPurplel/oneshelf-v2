"""A book's HTML pages -> EPUB 3. The words and their plain markup are kept; scripts, forms, pictures,
attributes and the site's page furniture are left out, and a link keeps only its text."""

from __future__ import annotations

import re
import zipfile
from dataclasses import dataclass
from datetime import UTC, datetime
from html import escape
from pathlib import Path

from oneshelf.sources import html as h
from oneshelf.sources.base import SourceError

_SPLIT_AT_HEADING = 20_000
_SPLIT_ANYWHERE = 120_000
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
        "header",
        "footer",
        "nav",
    ]
)
_HEADINGS = ("h1", "h2", "h3")
# markup inside a sentence: words beside it, outside any paragraph, belong to the same line
_INLINE = frozenset(
    ["a", "b", "big", "cite", "em", "font", "i", "s", "small", "span", "strong", "sub", "sup", "u"]
)
_WRAPPERS = frozenset(["article", "center", "div", "main", "section"])
_SIBLING = re.compile(r"(?!\.)[A-Za-z0-9_.-]{1,80}\.html")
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
            out.append(escape(_XML_BAD.sub("", child.text_content or ""), quote=False))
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
class Block:
    html: str  # XHTML of one top-level element (or run of text)
    heading: str | None  # its text, when it is a heading
    size: int


@dataclass(frozen=True)
class Page:
    blocks: tuple[Block, ...]
    siblings: tuple[str, ...]  # other .html pages of the same folder the page links to, in order


def _blocks(section: h.Node) -> list[Block]:
    out: list[Block] = []
    line: list[str] = []  # a run of words and inline markup outside any paragraph

    def end_line() -> None:
        while line and line[-1] == "<br/>":
            line.pop()
        if line:
            body = "".join(line).strip()
            out.append(Block(f"<p>{body}</p>", None, len(body)))
            line.clear()

    for child in section.iter(include_text=True):
        tag = child.tag
        if tag == "-text":
            words = child.text_content or ""
            if line or words.strip():
                line.append(escape(_XML_BAD.sub("", words), quote=False))
            continue
        if tag is None or tag.startswith(("-", "_", "!")) or tag in _DROPPED:
            continue
        if tag == "br" and line:
            line.append("<br/>")
            continue
        if tag in _INLINE and (line or child.text().strip()):
            body = _markup(child, 1)
            line.append(f"<{tag}>{body}</{tag}>" if tag in _KEPT else body)
            continue
        end_line()
        if tag in _VOID:
            out.append(Block(f"<{tag}/>", None, 0))
            continue
        if not child.text().strip():
            continue
        body = _markup(child, 1)
        if tag in _WRAPPERS and len(body) > _SPLIT_AT_HEADING:
            out.extend(_blocks(child))  # a wrapper around a whole book: its chapters can be told apart
            continue
        xhtml = f"<{tag}>{body}</{tag}>" if tag in _KEPT else f"<div>{body}</div>"
        out.append(Block(xhtml, h.text(child) if tag in _HEADINGS else None, len(body)))
    end_line()
    return out


def _inside_section(node: h.Node) -> bool:
    parent = node.parent
    while parent is not None:
        if parent.tag == "section":
            return True
        parent = parent.parent
    return False


def parse_page(source: str) -> Page:
    doc = h.parse(source)
    # a section inside a section (notes, an appendix) already comes with the outer one
    sections = [
        n for n in doc.css("section") if n.attributes.get("id") != "metadata" and not _inside_section(n)
    ]
    if not sections and doc.body is not None:
        sections = [doc.body]  # an older page without the site's sections
    blocks = [b for section in sections for b in _blocks(section)]
    if not any(b.size for b in blocks):
        raise SourceError("parse_error", "no book on the page")
    siblings: dict[str, None] = {}
    for link in doc.css("a"):
        name = (link.attributes.get("href") or "").split("#", 1)[0]
        if _SIBLING.fullmatch(name):
            siblings[name] = None
    return Page(tuple(blocks), tuple(siblings))


def _xhtml(title: str, body: str) -> str:
    return (
        '<?xml version="1.0" encoding="utf-8"?>\n'
        f'<html {_NS} lang="en" xml:lang="en" dir="ltr"><head><meta charset="utf-8"/>'
        f'<title>{_xml(title)}</title></head><body dir="ltr">{body}</body></html>'
    )


def _chapters(title: str, pages: list[Page]) -> list[tuple[str, str]]:
    """(chapter title, body): a page starts a new chapter, and so does a heading once one is long."""
    out: list[tuple[str, str]] = []
    for page in pages:
        parts: list[str] = []
        size, name = 0, None
        for block in page.blocks:
            split = size >= _SPLIT_ANYWHERE or (block.heading and size >= _SPLIT_AT_HEADING)
            if split:
                out.append((name or f"{title} ({len(out) + 1})", "".join(parts)))
                parts, size, name = [], 0, None
            name = name or block.heading
            parts.append(block.html)
            size += block.size
        out.append((name or f"{title} ({len(out) + 1})", "".join(parts)))
    return out


def write_epub(
    dest: Path, pages: list[Page], *, title: str, author: str | None, published: str, url: str, key: str
) -> None:
    by = f"<p>{_xml(author)}</p>" if author else ""
    about = (
        f"<h1>{_xml(title)}</h1>{by}<p>{_xml(published)}</p>"
        f"<p>Edition of A Celebration of Women Writers: {_xml(url)}</p>"
        "<p>Public domain in the United States (copyright expired). Pictures are not included.</p>"
    )
    chapters = [(title, about), *_chapters(title, pages)]
    names = [f"s{i:04d}.xhtml" for i in range(1, len(chapters) + 1)]
    manifest = "".join(
        f'<item id="s{i}" href="{n}" media-type="application/xhtml+xml"/>' for i, n in enumerate(names, 1)
    )
    spine = "".join(f'<itemref idref="s{i}"/>' for i in range(1, len(names) + 1))
    modified = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    creator = f"<dc:creator>{_xml(author)}</dc:creator>" if author else ""
    opf = (
        '<?xml version="1.0" encoding="utf-8"?>\n'
        '<package xmlns="http://www.idpf.org/2007/opf" version="3.0" unique-identifier="uid" xml:lang="en">'
        '<metadata xmlns:dc="http://purl.org/dc/elements/1.1/">'
        f'<dc:identifier id="uid">urn:womenwriters:{_xml(key)}</dc:identifier>'
        f"<dc:title>{_xml(title)}</dc:title>{creator}<dc:language>en</dc:language>"
        f"<dc:source>{_xml(url)}</dc:source><dc:rights>Public domain in the United States</dc:rights>"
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
