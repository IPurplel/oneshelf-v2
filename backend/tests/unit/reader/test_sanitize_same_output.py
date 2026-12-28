"""``sanitize_xhtml`` writes byte for byte what SANITIZER_VERSION 3 wrote (chapters already on disk stay valid; a
difference here means the version has to change)."""

from __future__ import annotations

import random
import time
from io import BytesIO
from zipfile import ZipFile

import pytest

from oneshelf.reader import epub
from tests.fixtures.epub import build
from tests.unit.reader import sanitize_v3

CONTEXT = {
    "unit_id": "u",
    "index": 3,
    "item_dir": "OEBPS/text",
    "lang": 'a"r',
    "direction": "rtl",
    "resources": {"OEBPS/images/pic.png": "image/png", "OEBPS/text/a b.svg": "image/svg+xml"},
    "spine_index": {"OEBPS/text/c1.xhtml": 0, "OEBPS/text/c 2.xhtml": 1, "OEBPS/c3.xhtml": 2},
}

_TAGS = [
    "a",
    "A",
    "p",
    "P",
    "div",
    "span",
    "img",
    "IMG",
    "br",
    "BR",
    "hr",
    "td",
    "th",
    "svg",
    "image",
    "title",
    "Title",
    "script",
    "SCRIPT",
    "style",
    "textarea",
    "iframe",
    "noscript",
    "xmp",
    "noembed",
    "noframes",
    "object",
    "math",
    "form",
    "template",
    "table",
    "tr",
    "li",
    "ol",
    "h1",
    "em",
    "x:y",
    "a/b",
    "details",
    "scrıpt",
    "ſtyle",
]
_ATTRS = [
    "id",
    "href",
    "HREF",
    "src",
    "SRC",
    "data-href",
    "title",
    "lang",
    "dir",
    "onclick",
    "style",
    "xlink:href",
    "width",
    "colspan",
    "alt",
    "nothref",
]
_VALUES = (
    "x",
    "#n1",
    "#",
    "",
    "/",
    "a/",
    "c1.xhtml",
    "c1.xhtml#n2",
    "c1.xhtml?q=1#a#b",
    "c%202.xhtml#é",
    "../c3.xhtml",
    "../../../etc/passwd",
    "/c3.xhtml",
    "//evil.test/x",
    "http://e.test/?a=1&b=2",
    " HTTPS://e.test/\n",
    "h&#116;tp://e.test/",
    "&#32;&#x68;ttps://e.test",
    "&Tab;mailto:a@e.test",
    "mailto:a@e.test",
    "java&#115;cript:alert(1)",
    "javascript:alert(1)",
    "haus.xhtml",
    "../images/pic.png",
    "a%20b.svg",
    "data:text/html,<script>",
    "a>b",
    "/>",
    "<b/>",
    "<!--",
    "-->",
    "\u00a0http://e.test",
    "\x1chttp://e.test",
)
_LOOSE = (
    "<",
    ">",
    "/>",
    "</",
    "'",
    '"',
    "=",
    "/",
    " ",
    "\n",
    "\x00",
    "\u2028",
    "&amp;",
    "&lt;script/&gt;",
    "&",
    "<!--",
    "-->",
    "<!-->",
    "--!>",
    "<![CDATA[",
    "]]>",
    "<?xml version='1.0'?>",
    "<?pi a/>",
    "<!DOCTYPE html [<!ENTITY a 'b'>]>",
    "text",
    "نص",
    "\U0001f4d6",
    "<a",
    "<a ",
    "<a href=",
    "<svg><image href='../images/pic.png'/></svg>",
    "<svg viewBox='0 0 1 1'><title>t</title><image xlink:href=\"http://e.test/&amp;\"></image></svg>",
    "</script >",
    "</STYLE>",
    "</title/>",
)


def _tag(r: random.Random) -> str:
    name = r.choice(_TAGS)
    if r.random() < 0.3:
        return f"</{name}{r.choice(('', ' ', '/', ' x'))}>"
    out = f"<{name}"
    for _ in range(r.choice((0, 0, 1, 1, 2, 3))):
        quote = r.choice(('"', '"', '"', "'", "'", ""))
        close = quote if r.random() < 0.96 else ""
        eq = r.choice(("=", "=", "=", " = ", "=\n"))
        out += f"{r.choice((' ', ' ', '  ', '\n', '/', ''))}{r.choice(_ATTRS)}{eq}{quote}{r.choice(_VALUES)}{close}"
    return out + r.choice((">", ">", ">", "/>", "/>", " />", "\n/ >", "//>", "", " "))


def hostile(r: random.Random) -> str:
    parts = [_tag(r) if r.random() < 0.6 else r.choice(_LOOSE) for _ in range(r.randrange(1, 25))]
    if r.random() < 0.1:  # cut in the middle of anything
        joined = "".join(parts)
        return joined[: r.randrange(len(joined) + 1)]
    return "".join(parts)


def _same(raw: str) -> None:
    assert epub.sanitize_xhtml(raw, **CONTEXT) == sanitize_v3.sanitize_xhtml(raw, **CONTEXT), repr(raw)  # type: ignore[arg-type]
    # the first pass alone too: the parser behind it could hide a difference
    assert epub._expand_self_closed(raw) == sanitize_v3._expand_self_closed(raw), repr(raw)  # noqa: SLF001


@pytest.mark.parametrize("book", [build.valid(), build.hostile()], ids=["valid", "hostile"])
def test_fixture_books_are_sanitised_as_before(book: bytes) -> None:
    with ZipFile(BytesIO(book)) as z:
        for name in z.namelist():
            _same(z.read(name).decode("utf-8", "replace"))


def test_generated_hostile_and_malformed_xhtml_is_sanitised_as_before() -> None:
    r = random.Random(20261228)
    for _ in range(4000):
        _same(hostile(r))


def test_a_long_tag_name_costs_one_scan() -> None:
    """A start tag that turns out not to be self-closed must not be tried again from every shorter name."""
    raw = "<" + "a" * 200_000 + ' title="' + "b" * 200_000 + '">x</a><br/>'
    t0 = time.perf_counter()
    epub._expand_self_closed(raw)  # noqa: SLF001
    assert time.perf_counter() - t0 < 1.0
