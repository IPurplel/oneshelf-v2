"""A book page's HTML -> the XHTML chapters of an EPUB 3. The words and their plain markup are kept; scripts, forms,
pictures, attributes and links are left out (a link keeps only its text)."""

from __future__ import annotations

import re
from dataclasses import dataclass
from html import escape

from oneshelf.sources import html as h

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
