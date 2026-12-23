"""One work's XHTML (untrusted) -> a flat list of blocks holding only markup written here, ruby kept.

Read: ``div.main_text``, then ``div.bibliographical_information`` (the source edition and volunteers, which Aozora
asks to keep). A gaiji picture becomes the character its file name points at (JIS X 0213 plane-row-cell); any
other picture becomes its alt text.
"""

from __future__ import annotations

import codecs
import re
from dataclasses import dataclass, replace
from html import escape
from typing import Any

from oneshelf.sources import html as h
from oneshelf.sources.base import SourceError

_DECLARED = re.compile(rb"""(?:encoding=|charset=)["']?([A-Za-z0-9_-]+)""")
_GAIJI = re.compile(r"/gaiji/[12]-\d\d/([12])-(\d\d)-(\d\d)\.png$")
_CONTROLS = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")  # not allowed in XML
_NEWLINES = re.compile(r"[\r\n\t]+")
_HEADINGS = frozenset({"h1", "h2", "h3", "h4", "h5", "h6"})
_BLOCKS = frozenset({"div", "p", "table", "tbody", "tr", "ul", "ol", "li", "blockquote", "center"})
_SKIPPED = frozenset({"script", "style", "rp", "hr"})
_INLINE = {"em": "em", "strong": "em", "sub": "sub", "sup": "sup", "b": "b", "i": "i"}
_MAX_DEPTH = 60


@dataclass(frozen=True)
class Block:
    kind: str  # "p" | "blank" | "hr" | "h3" | "h4" | "h5"
    html: str = ""
    text: str = ""  # headings only: the label for the table of contents


def decode(data: bytes) -> str:
    """By the file's own declaration: UTF-8 when it says so, else Shift_JIS (cp932, its superset in use)."""
    found = _DECLARED.search(data[:1024])
    name = "cp932"
    if data.startswith(codecs.BOM_UTF8) or (found and found[1].lower().replace(b"_", b"-") == b"utf-8"):
        name = "utf-8-sig"
    return data.decode(name, errors="replace")


def _gaiji(src: str) -> str | None:
    found = _GAIJI.search(src)
    if found is None:
        return None
    plane, row, cell = (int(g) for g in found.groups())
    if not (1 <= row <= 94 and 1 <= cell <= 94):
        return None
    code = bytes([0xA0 + row, 0xA0 + cell])
    try:
        return ((b"\x8f" + code) if plane == 2 else code).decode("euc_jis_2004")
    except UnicodeDecodeError:
        return None


def _children(node: Any) -> list[Any]:
    out = []
    child = node.child
    while child is not None:
        out.append(child)
        child = child.next
    return out


def _string(node: Any) -> str:
    return escape(_NEWLINES.sub("", node.text_content or ""), quote=True)


def _inline(node: Any, depth: int) -> str:
    """One node inside a line."""
    tag = node.tag
    if tag == "-text":
        return _string(node)
    if tag in _SKIPPED or tag.startswith(("-", "_", "!")):
        return ""
    if tag == "br":
        return "<br/>"
    if tag == "img":
        attrs = node.attributes
        char = _gaiji(attrs.get("src") or "")
        if char:
            return escape(char)
        alt = (attrs.get("alt") or "").strip()
        return f"［{escape(alt)}］" if alt else ""
    if depth >= _MAX_DEPTH:
        return escape(h.text(node))
    if tag == "ruby":
        return _ruby(node, depth)
    inner = "".join(_inline(c, depth + 1) for c in _children(node))
    if tag in _INLINE and inner:
        return f"<{_INLINE[tag]}>{inner}</{_INLINE[tag]}>"
    if "notes" in (node.attributes.get("class") or "").split() and inner:  # the transcriber's notes
        return f"<small>{inner}</small>"
    return inner


def _ruby(node: Any, depth: int) -> str:
    base, reading = "", ""
    for child in _children(node):
        if child.tag == "rt":
            reading += "".join(_inline(c, depth + 1) for c in _children(child))
        elif child.tag == "rb":
            base += "".join(_inline(c, depth + 1) for c in _children(child))
        else:
            base += _inline(child, depth + 1)
    if not reading:
        return base
    return f"<ruby>{base}<rp>（</rp><rt>{reading}</rt><rp>）</rp></ruby>"


def _plain(node: Any) -> str:
    """Heading label: the text without ruby readings."""
    copy = h.parse(node.html or "").body
    if copy is None:
        return ""
    for extra in copy.css("rt, rp, script, style"):
        extra.decompose()
    for img in copy.css("img"):
        img.replace_with(_gaiji(img.attributes.get("src") or "") or "")
    return h.text(copy)


class _Lines:
    def __init__(self) -> None:
        self.blocks: list[Block] = []
        self.line: list[str] = []

    def flush(self, *, br: bool = False) -> None:
        text = "".join(self.line)
        self.line = []
        if text.strip():
            self.blocks.append(Block("p", text))
        elif br and self.blocks and self.blocks[-1].kind == "p":
            self.blocks.append(Block("blank"))  # one empty line marks a break; more add nothing

    def walk(self, node: Any, depth: int = 0) -> None:
        for child in _children(node):
            tag = child.tag
            if tag == "br":
                # a <br> that ends a line of text only ends it; one on an empty line is a blank line
                self.flush(br=True)
            elif tag in _HEADINGS:
                self.flush()
                label = _plain(child)
                if label:
                    inner = "".join(_inline(c, depth + 1) for c in _children(child))
                    kind = tag if tag in ("h3", "h4", "h5") else "h3"
                    self.blocks.append(Block(kind, inner, label))
            elif tag in _BLOCKS and depth < _MAX_DEPTH:
                self.flush()
                self.walk(child, depth + 1)
                self.flush()
            else:
                self.line.append(_inline(child, depth + 1))


def parse_work(page: str) -> list[Block]:
    doc = h.parse(page)
    main = doc.css_first("div.main_text")
    if main is None:
        raise SourceError("parse_error", "not an Aozora text page")
    lines = _Lines()
    lines.walk(main)
    lines.flush()
    if not any(b.kind == "p" for b in lines.blocks):
        raise SourceError("parse_error", "this Aozora text is empty")
    while lines.blocks and lines.blocks[-1].kind == "blank":
        lines.blocks.pop()
    credits = doc.css_first("div.bibliographical_information")
    if credits is not None:
        lines.blocks.append(Block("hr"))
        lines.walk(credits)
        lines.flush()
    return [replace(b, html=_CONTROLS.sub("", b.html), text=_CONTROLS.sub("", b.text)) for b in lines.blocks]
