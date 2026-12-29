"""The sanitiser as it was when SANITIZER_VERSION 3 shipped, kept word for word as the reference for
``test_sanitize_same_output``: chapters stored under that version must be what the current code would write."""

from __future__ import annotations

import html
import posixpath
import re
from urllib.parse import quote, unquote

import nh3


def _words(s: str) -> frozenset[str]:
    return frozenset(s.split())


ALLOWED_TAGS = _words(
    "a abbr article aside b bdi bdo blockquote br caption cite code col colgroup dd del details dfn div dl dt em "
    "figcaption figure footer h1 h2 h3 h4 h5 h6 header hr i img ins kbd li mark ol p pre q rp rt ruby s samp "
    "section small span strong sub summary sup table tbody td tfoot th thead time tr u ul"
)
CLEAN_CONTENT_TAGS = _words("script style title head svg math object embed iframe noscript template form")
ATTRIBUTES: dict[str, set[str]] = {
    "*": {"id", "lang", "dir", "title"},
    "img": {"alt", "width", "height", "src"},
    "td": {"colspan", "rowspan"},
    "th": {"colspan", "rowspan"},
    "a": {"href", "data-href"},
}
_SCHEME = re.compile(r"^[a-zA-Z][a-zA-Z0-9+.\-]*:")
_SHOWN_URL = re.compile(r"^(https?://|mailto:)", re.I)
_SRCLESS_IMG = re.compile(r"<img(?![^>]*\ssrc=)[^>]*>")
_A_HREF = re.compile(r"""(<a\b[^>]*?\s)href\s*=\s*("([^"]*)"|'([^']*)')""", re.I)
_VOID_TAGS = _words("area base br col embed hr img input link meta source track wbr")
# A comment, CDATA section or raw-text element (kept as it is), or one start tag. Attribute values may hold ``>``;
# ``<`` ends every unquoted or quoted part, so an unterminated tag costs one linear scan.
_XHTML_TOKEN = re.compile(
    r"""<!--(?:.*?-->|.*\Z)
      | <!\[CDATA\[(?:.*?\]\]>|.*\Z)
      | <(?P<raw>script|style|textarea|title|xmp|iframe|noembed|noframes|noscript)(?=[\s/>])
          (?:[^<>"']|"[^<"]*"|'[^<']*')*(?<!/)>(?:.*?</(?P=raw)\s*>|.*\Z)
      | <(?P<name>[A-Za-z][^\s/<>"']*)(?P<attrs>(?:[^<>"']|"[^<"]*"|'[^<']*')*)>""",
    re.I | re.S | re.X,
)
# An inline <svg> that only wraps one bitmap or SVG file (the usual EPUB cover page).
_SVG_WRAPPER = re.compile(
    r"<svg(?=[\s>])[^<>]*>\s*(?:<(title|desc)>[^<]*</\1>\s*)*<image\s([^<>]*)>\s*(?:</image>\s*)?</svg>"
)
_IMAGE_HREF = re.compile(r"""(?:^|\s)(?:xlink:)?href\s*=\s*(?:"([^"]*)"|'([^']*)')""")


def _resolve(base_dir: str, href: str) -> str | None:
    """A zip path from a (possibly relative, possibly percent-encoded) href; None for URLs and escapes."""
    if not href or _SCHEME.match(href) or href.startswith("//"):
        return None
    path = unquote(href.split("#", 1)[0].split("?", 1)[0])
    full = posixpath.normpath(posixpath.join(base_dir, path)) if path else None
    if full is None or full.startswith("..") or full.startswith("/"):
        return None
    return full


def _expand_self_closed(raw: str) -> str:
    """XHTML ``<x/>`` -> ``<x></x>``. The HTML5 parsers below ignore the slash on non-void elements, so a
    ``<title/>`` or ``<script/>`` would swallow the rest of the document."""

    def expand(m: re.Match[str]) -> str:
        name, attrs = m.group("name"), m.group("attrs")
        if name is None or name.lower() in _VOID_TAGS or not attrs.endswith("/"):
            return m.group(0)
        head = attrs[:-1]
        if head and not (head[-1].isspace() or head[-1] in "\"'"):
            return m.group(0)  # the slash ends an unquoted value (href=a/)
        return f"<{name}{head.rstrip()}></{name}>"

    return _XHTML_TOKEN.sub(expand, raw)


def _unwrap_svg_image(m: re.Match[str]) -> str:
    """``<svg><image href=X/></svg>`` -> ``<img src=X>``; X still passes the sanitiser's ``src`` filter."""
    href = _IMAGE_HREF.search(m.group(2))
    if href is None:
        return m.group(0)
    url = html.unescape(href.group(1) if href.group(1) is not None else href.group(2))
    return f'<img src="{html.escape(url, quote=True)}" alt="">'


def sanitize_xhtml(
    raw: str,
    *,
    unit_id: str,
    index: int,
    item_dir: str,
    lang: str | None,
    direction: str,
    resources: dict[str, str],
    spine_index: dict[str, int],
) -> str:
    """One spine item -> the final XHTML document served by E33 (docs/plan/phase-1.md, P3 EPUB rules)."""

    def attribute_filter(tag: str, attr: str, value: str) -> str | None:
        if tag == "img" and attr == "src":
            path = _resolve(item_dir, value)
            if path is not None and path in resources:
                return f"/api/reader/units/{unit_id}/book/res/{quote(path)}"
            return None
        if tag == "a" and attr == "href":
            if value.startswith("#"):
                return f"#os:{index}:{value[1:]}"
            path = _resolve(item_dir, value)
            if path is not None and path in spine_index:
                frag = value.split("#", 1)[1] if "#" in value else ""
                return f"#os:{spine_index[path]}:{frag}"
            return None  # external or unknown: the link loses its href
        if tag == "a" and attr == "data-href":
            return value if _SHOWN_URL.match(value) else None
        return value

    def show_external(m: re.Match[str]) -> str:
        url = html.unescape(m.group(3) if m.group(3) is not None else m.group(4) or "").strip()
        if _SHOWN_URL.match(url):  # the sanitiser drops the href; the URL stays visible as data-href text
            return f'{m.group(1)}data-href="{html.escape(url, quote=True)}" href={m.group(2)}'
        return m.group(0)

    cleaned = nh3.clean(
        _SVG_WRAPPER.sub(_unwrap_svg_image, _A_HREF.sub(show_external, _expand_self_closed(raw))),
        tags=set(ALLOWED_TAGS),
        clean_content_tags=set(CLEAN_CONTENT_TAGS),
        attributes={k: set(v) for k, v in ATTRIBUTES.items()},
        attribute_filter=attribute_filter,
        link_rel=None,
        url_schemes=set(),
        strip_comments=True,
    )
    cleaned = _SRCLESS_IMG.sub(
        "", cleaned
    )  # an image we refused to point anywhere is dropped, not left empty
    return (
        f'<!doctype html><html lang="{html.escape(lang or "und", quote=True)}" dir="{direction}">'
        f'<head><meta charset="utf-8"></head><body>{cleaned}</body></html>'
    )
