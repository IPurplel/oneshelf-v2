"""EPUB reading (ARCHITECTURE 8.3): manifest/TOC parsing (defusedxml), sanitising (nh3), zip handle LRU.

Everything derived from the book is computed once and stored in the ``book_html`` namespace (RAM tier first):
the manifest JSON (``manifest:{unit}:{SANITIZER_VERSION}``) and each sanitised spine item
(``spine:{unit}:{SANITIZER_VERSION}:{index}``, ``text/html; charset=utf-8``). Book images are kept in the RAM
tier only (``book_res``): the zip on disk is already their disk copy. SVG images are served as PNG
(``core.svg_raster``, P-11), rasterised on first request; refused ones are left out of the manifest.
"""

from __future__ import annotations

import html
import posixpath
import re
import threading
import zipfile
import zlib
from collections import OrderedDict
from collections.abc import Callable
from pathlib import Path, PurePosixPath
from typing import Any, Literal
from urllib.parse import quote, unquote

import nh3
from defusedxml import ElementTree as SafeET  # type: ignore[import-untyped]
from selectolax.lexbor import LexborHTMLParser as HTMLParser
from selectolax.lexbor import LexborNode as Node

from oneshelf.core.caches import Caches
from oneshelf.core.diskcache import CachedFile
from oneshelf.core.imagecheck import check_image
from oneshelf.core.svg_raster import SvgError, rasterize_svg, unsafe_svg_reason
from oneshelf.files.types import LocalFile
from oneshelf.reader.books import BookInvalid, safe_member
from oneshelf.reader.parsed import ParsedEntries
from oneshelf.settings import defaults
from oneshelf.sources.base import SourceError

Source = Literal["ram", "disk", "miss"]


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
# The first quoted ``href`` of a link. A link without one is read up to its ``>`` and passed over: no ``<a`` inside that
# stretch can have one either, and trying each of them again would read a malformed chapter once per ``<a``.
_A_HREF = re.compile(r"""(<a\b)(?:([^>]*?\s)href\s*=\s*("([^"]*)"|'([^']*)')|[^>]*)""", re.I)
# Finds every document in which ``_A_HREF`` could meet a URL to show (``&``: the scheme may be written in entities).
# It starts at the ``=``, which is rare in a text, so it is one fast scan whatever the tags look like.
_MAYBE_SHOWN = re.compile(r"""=(?:(?<=href=)|(?<=\s=))\s*["']\s*[hm&]""", re.I)
_VOID_TAGS = _words("area base br col embed hr img input link meta source track wbr")
# A comment, CDATA section or raw-text element (kept as it is), or one self-closed start tag. Attribute values may
# hold ``>``; ``<`` ends every unquoted or quoted part, so an unterminated tag costs one linear scan, and a tag that
# is not self-closed needs no match of its own: nothing inside it can start another one.
_XHTML_TOKEN = re.compile(
    r"""<!--(?:.*?-->|.*\Z)
      | <!\[CDATA\[(?:.*?\]\]>|.*\Z)
      | <(?P<raw>script|style|textarea|title|xmp|iframe|noembed|noframes|noscript)(?=[\s/>])
          (?:[^<>"']|"[^<"]*"|'[^<']*')*(?<!/)>(?:.*?</(?P=raw)\s*>|.*\Z)
      | <(?P<name>[A-Za-z][^\s/<>"']*+)(?P<attrs>(?:[^<>"']|"[^<"]*"|'[^<']*')*+)(?<=/)>""",
    re.I | re.S | re.X,
)
# An inline <svg> that only wraps one bitmap or SVG file (the usual EPUB cover page).
_SVG_WRAPPER = re.compile(
    r"<svg(?=[\s>])[^<>]*>\s*(?:<(title|desc)>[^<]*</\1>\s*)*<image\s([^<>]*)>\s*(?:</image>\s*)?</svg>"
)
_IMAGE_HREF = re.compile(r"""(?:^|\s)(?:xlink:)?href\s*=\s*(?:"([^"]*)"|'([^']*)')""")
_RTL_LANGS = ("ar", "he", "fa", "ur")
_MAX_MEMBER_BYTES = 64 * 2**20


class ResourceNotFound(Exception):
    """A spine index or resource path that the book does not have (404)."""


def _ident(local: LocalFile | None) -> str:
    """The file identity inside book-derived keys: a downloaded edition never mixes with the cached one."""
    return local.version if local is not None else "c"


def manifest_key(unit_id: str, local: LocalFile | None = None) -> str:
    return f"manifest:{unit_id}:{defaults.SANITIZER_VERSION}:{_ident(local)}"


def spine_key(unit_id: str, index: int, local: LocalFile | None = None) -> str:
    return f"spine:{unit_id}:{defaults.SANITIZER_VERSION}:{_ident(local)}:{index}"


def res_key(unit_id: str, path: str, local: LocalFile | None = None) -> str:
    return f"res:{unit_id}:{_ident(local)}:{path}"


def _resolve(base_dir: str, href: str) -> str | None:
    """A zip path from a (possibly relative, possibly percent-encoded) href; None for URLs and escapes."""
    if not href or _SCHEME.match(href) or href.startswith("//"):
        return None
    path = unquote(href.split("#", 1)[0].split("?", 1)[0])
    full = posixpath.normpath(posixpath.join(base_dir, path)) if path else None
    if full is None or full.startswith("..") or full.startswith("/"):
        return None
    return full


def _read(z: zipfile.ZipFile, name: str) -> bytes:
    try:
        info = z.getinfo(name)
    except KeyError as e:
        raise BookInvalid(f"missing {name}") from e
    if info.file_size > _MAX_MEMBER_BYTES:
        raise BookInvalid("an entry is too large")
    try:
        return z.read(info)
    except (zlib.error, zipfile.BadZipFile, RuntimeError) as e:  # RuntimeError: encrypted, unsupported method
        raise BookInvalid(f"unreadable entry {name}") from e


def _expand_self_closed(raw: str) -> str:
    """XHTML ``<x/>`` -> ``<x></x>``. The HTML5 parsers below ignore the slash on non-void elements, so a
    ``<title/>`` or ``<script/>`` would swallow the rest of the document."""

    def expand(m: re.Match[str]) -> str:
        name, attrs = m.group("name"), m.group("attrs")
        if name is None or name.lower() in _VOID_TAGS:
            return m.group(0)
        head = attrs[:-1]
        if head and not (head[-1].isspace() or head[-1] in "\"'"):
            return m.group(0)  # the slash ends an unquoted value (href=a/)
        return f"<{name}{head.rstrip()}></{name}>"

    end = raw.rfind("/>") + 2  # nothing changes after the last one, so the scan stops there
    return raw if end < 2 else _XHTML_TOKEN.sub(expand, raw[:end]) + raw[end:]


def _show_external_links(source: str) -> str:
    """The sanitiser drops an external ``href``; the URL stays visible as ``data-href`` text."""

    def show(m: re.Match[str]) -> str:
        if m.group(3) is None:
            return m.group(0)
        url = html.unescape(m.group(4) if m.group(4) is not None else m.group(5)).strip()
        if _SHOWN_URL.match(url):
            return f'{m.group(1)}{m.group(2)}data-href="{html.escape(url, quote=True)}" href={m.group(3)}'
        return m.group(0)

    return _A_HREF.sub(show, source) if _MAYBE_SHOWN.search(source) else source


def _unwrap_svg_image(m: re.Match[str]) -> str:
    """``<svg><image href=X/></svg>`` -> ``<img src=X>``; X still passes the sanitiser's ``src`` filter."""
    href = _IMAGE_HREF.search(m.group(2))
    if href is None:
        return m.group(0)
    url = html.unescape(href.group(1) if href.group(1) is not None else href.group(2))
    return f'<img src="{html.escape(url, quote=True)}" alt="">'


def _safe_svg(z: zipfile.ZipFile, name: str) -> bool:
    try:
        if z.getinfo(name).file_size > defaults.SVG_MAX_BYTES:
            return False
        return unsafe_svg_reason(_read(z, name)) is None
    except (KeyError, BookInvalid):
        return False  # a broken picture never blocks reading


def _text(node: Any) -> str:
    return " ".join("".join(node.itertext()).split()) if node is not None else ""


def parse_book(z: zipfile.ZipFile) -> dict[str, Any]:
    """Container -> OPF -> manifest, spine, direction, TOC. Raises BookInvalid."""
    try:
        container = SafeET.fromstring(_read(z, "META-INF/container.xml"))
        rootfile = container.find(".//{*}rootfile")
        opf_path = rootfile.get("full-path") if rootfile is not None else None
        if not opf_path or not safe_member(opf_path):
            raise BookInvalid("no package document")
        opf = SafeET.fromstring(_read(z, opf_path))
    except (SafeET.ParseError, ValueError) as e:  # defusedxml also raises on entity/DTD abuse
        raise BookInvalid("unreadable package document") from e
    opf_dir = posixpath.dirname(opf_path)
    items: dict[str, dict[str, str]] = {}
    for it in opf.iterfind(".//{*}manifest/{*}item"):
        iid, href = it.get("id"), it.get("href")
        path = _resolve(opf_dir, href or "")
        if iid and path:
            items[iid] = {"path": path, "media": it.get("media-type", ""), "props": it.get("properties", "")}
    spine_el = opf.find(".//{*}spine")
    if spine_el is None:
        raise BookInvalid("no spine")
    spine: list[dict[str, Any]] = []
    for ref in spine_el.iterfind("{*}itemref"):
        item = items.get(ref.get("idref", ""))
        if item is not None:
            spine.append({"path": item["path"], "linear": ref.get("linear", "yes") != "no"})
    if not spine:
        raise BookInvalid("empty spine")
    title = _text(opf.find(".//{*}metadata/{*}title"))
    language = _text(opf.find(".//{*}metadata/{*}language")) or None
    ppd = (spine_el.get("page-progression-direction") or "").lower()
    rtl = ppd == "rtl" or (ppd == "" and bool(language) and language.lower().split("-")[0] in _RTL_LANGS)  # type: ignore[union-attr]
    index_of = {s["path"]: i for i, s in enumerate(spine)}
    toc = _parse_toc(z, items, spine_el, index_of)
    resources = {
        i["path"]: i["media"]
        for i in items.values()
        if i["media"].startswith("image/") and ("svg" not in i["media"] or _safe_svg(z, i["path"]))
    }
    return {
        "title": title,
        "language": language,
        "direction": "rtl" if rtl else "ltr",
        "spine": spine,
        "toc": toc,
        "resources": resources,
    }


def _toc_target(base_dir: str, href: str, index_of: dict[str, int]) -> tuple[int, str | None] | None:
    path = _resolve(base_dir, href)
    if path is None or path not in index_of:
        return None
    frag = unquote(href.split("#", 1)[1]) if "#" in href else None
    return index_of[path], frag or None


def _parse_toc(
    z: zipfile.ZipFile, items: dict[str, dict[str, str]], spine_el: Any, index_of: dict[str, int]
) -> list[dict[str, Any]]:
    nav = next((i for i in items.values() if "nav" in i["props"].split()), None)
    try:
        if nav is not None:
            return _toc_from_nav(
                _read(z, nav["path"]).decode("utf-8", "replace"), posixpath.dirname(nav["path"]), index_of
            )
        ncx = items.get(spine_el.get("toc", "")) or next(
            (i for i in items.values() if i["media"] == "application/x-dtbncx+xml"), None
        )
        if ncx is not None:
            return _toc_from_ncx(_read(z, ncx["path"]), posixpath.dirname(ncx["path"]), index_of)
    except (BookInvalid, SafeET.ParseError, ValueError):
        return []  # a broken table of contents never blocks reading
    return []


def _toc_from_nav(text: str, base_dir: str, index_of: dict[str, int]) -> list[dict[str, Any]]:
    tree = HTMLParser(_expand_self_closed(text))
    nav = next((n for n in tree.css("nav") if "toc" in (n.attributes.get("epub:type") or "").split()), None)
    out: list[dict[str, Any]] = []

    def walk(ol: Node, depth: int) -> None:
        for li in ol.iter(include_text=False):
            if li.tag != "li":
                continue
            link = next((c for c in li.iter(include_text=False) if c.tag in ("a", "span")), None)
            if link is not None and link.tag == "a":
                target = _toc_target(base_dir, link.attributes.get("href") or "", index_of)
                label = " ".join((link.text() or "").split())
                if target is not None and label:
                    out.append(
                        {"label": label, "spine_index": target[0], "fragment": target[1], "depth": depth}
                    )
            for sub in li.iter(include_text=False):
                if sub.tag == "ol":
                    walk(sub, depth + 1)

    if nav is not None:
        top = next((c for c in nav.iter(include_text=False) if c.tag == "ol"), None)
        if top is not None:
            walk(top, 0)
    return out


def _toc_from_ncx(raw: bytes, base_dir: str, index_of: dict[str, int]) -> list[dict[str, Any]]:
    root = SafeET.fromstring(raw)
    out: list[dict[str, Any]] = []

    def walk(parent: Any, depth: int) -> None:
        for p in parent.iterfind("{*}navPoint"):
            content = p.find("{*}content")
            target = _toc_target(base_dir, content.get("src", "") if content is not None else "", index_of)
            label = _text(p.find("{*}navLabel/{*}text"))
            if target is not None and label:
                out.append({"label": label, "spine_index": target[0], "fragment": target[1], "depth": depth})
            walk(p, depth + 1)

    nav_map = root.find("{*}navMap")
    if nav_map is not None:
        walk(nav_map, 0)
    return out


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
    targets: dict[str, int | None] = {}  # link path -> spine index: a chapter's notes all point at one file

    def attribute_filter(tag: str, attr: str, value: str) -> str | None:
        if tag == "img" and attr == "src":
            path = _resolve(item_dir, value)
            if path is not None and path in resources:
                return f"/api/reader/units/{unit_id}/book/res/{quote(path)}"
            return None
        if tag == "a" and attr == "href":
            if value.startswith("#"):
                return f"#os:{index}:{value[1:]}"
            link, _, frag = value.partition("#")
            if link not in targets:
                targets[link] = spine_index.get(_resolve(item_dir, link) or "")
            if (target := targets[link]) is not None:
                return f"#os:{target}:{frag}"
            return None  # external or unknown: the link loses its href
        if tag == "a" and attr == "data-href":
            return value if _SHOWN_URL.match(value) else None
        return value

    source = _show_external_links(_expand_self_closed(raw))
    cleaned = nh3.clean(
        _SVG_WRAPPER.sub(_unwrap_svg_image, source),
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


def _as_manifest(raw: Any) -> dict[str, Any]:
    if not isinstance(raw, dict):
        raise TypeError("not a manifest")
    return raw


class EpubStore:
    def __init__(self, caches: Caches) -> None:
        self._caches = caches
        self._manifests = ParsedEntries(caches.book_html, _as_manifest)
        self._zips: OrderedDict[str, zipfile.ZipFile] = OrderedDict()
        self._zip_lock = threading.Lock()
        self._locks = [threading.Lock() for _ in range(32)]
        self.path_of: Callable[[LocalFile], Path] | None = None  # set by ReaderFetcher.attach_local

    def _lock_for(self, key: str) -> threading.Lock:
        return self._locks[hash(key) % len(self._locks)]

    # ---- zip handles (LRU of EPUB_OPEN_HANDLES) ------------------------------------------------
    def _zip(self, unit_id: str, local: LocalFile | None = None) -> zipfile.ZipFile:
        if local is not None and self.path_of is not None:
            path = self.path_of(local)
        else:
            got = self._caches.books.get(f"book:{unit_id}")  # stat + 16 bytes, never the body
            if got is None:
                raise SourceError("unavailable", "book file not cached")
            path = got.path
        key = f"{path}:{_ident(local)}"
        with self._zip_lock:
            z = self._zips.get(key)
            if z is not None:
                self._zips.move_to_end(key)
                return z
            try:
                z = zipfile.ZipFile(path)
            except FileNotFoundError as e:
                raise SourceError("unavailable", "book file missing") from e
            except zipfile.BadZipFile as e:
                raise BookInvalid("not a valid zip") from e
            self._zips[key] = z
            while len(self._zips) > defaults.EPUB_OPEN_HANDLES:
                _, old = self._zips.popitem(last=False)
                old.close()
            return z

    def _from_zip[T](self, unit_id: str, local: LocalFile | None, use: Callable[[zipfile.ZipFile], T]) -> T:
        """``use(handle)``. Another thread may evict and close the handle between lookup and read (ValueError):
        once more with a fresh one, then the book is reported unreadable, never a 500."""
        for attempt in (0, 1):
            z = self._zip(unit_id, local)
            try:
                return use(z)
            except (BookInvalid, ValueError) as e:  # parse_book reports a closed handle as BookInvalid
                if attempt == 1 or z.fp is not None:  # still open: the error is about the book itself
                    if isinstance(e, BookInvalid):
                        raise
                    raise BookInvalid("unreadable") from e
        raise AssertionError("unreachable")  # pragma: no cover

    def forget(self, unit_id: str) -> None:
        """The cached book file was replaced: drop what was made from the old one (open zip, manifest, chapters,
        pictures). The new edition may have other chapters under the same numbers."""
        old = self.manifest_cached(unit_id)
        got = self._caches.books.get(f"book:{unit_id}")
        if got is not None:
            with self._zip_lock:
                z = self._zips.pop(f"{got.path}:{_ident(None)}", None)
            if z is not None:
                z.close()
        self._caches.book_html.evict(manifest_key(unit_id))
        if old is None:  # its size is unknown: the new one's chapters are the only ones that can be asked for
            try:
                old = self.manifest(unit_id)
            except (BookInvalid, SourceError):
                return
        for i in range(len(old["spine"])):
            self._caches.book_html.evict(spine_key(unit_id, i))
        for path in old["resources"]:
            self._caches.mem.discard("book_res", res_key(unit_id, path))

    def close(self) -> None:
        with self._zip_lock:
            for z in self._zips.values():
                z.close()
            self._zips.clear()

    # ---- manifest ------------------------------------------------------------------------------
    def manifest_cached(self, unit_id: str, local: LocalFile | None = None) -> dict[str, Any] | None:
        """Shared with other requests: read it, never change it."""
        return self._manifests.get(manifest_key(unit_id, local))

    def manifest(self, unit_id: str, local: LocalFile | None = None) -> dict[str, Any]:
        cached = self.manifest_cached(unit_id, local)
        if cached is not None:
            return cached
        with self._lock_for(manifest_key(unit_id, local)):
            cached = self.manifest_cached(unit_id, local)
            if cached is not None:
                return cached
            parsed = self._from_zip(unit_id, local, parse_book)
            self._caches.book_html.put_json(manifest_key(unit_id, local), parsed)
            return parsed

    # ---- spine ---------------------------------------------------------------------------------
    def spine_cached(self, unit_id: str, index: int, local: LocalFile | None = None) -> bool:
        return self._caches.book_html.contains(spine_key(unit_id, index, local))

    def spine(self, unit_id: str, index: int, local: LocalFile | None = None) -> tuple[CachedFile, Source]:
        key = spine_key(unit_id, index, local)
        hit = self._caches.book_html.get(key)
        if hit is not None:
            return hit, hit.tier
        man = self.manifest(unit_id, local)
        if not 0 <= index < len(man["spine"]):
            raise ResourceNotFound(f"spine item {index}")
        with self._lock_for(key):
            hit = self._caches.book_html.get(key)
            if hit is not None:
                return hit, hit.tier
            path = man["spine"][index]["path"]
            raw = self._from_zip(unit_id, local, lambda z: _read(z, path)).decode("utf-8", "replace")
            doc = sanitize_xhtml(
                raw,
                unit_id=unit_id,
                index=index,
                item_dir=posixpath.dirname(path),
                lang=man.get("language"),
                direction=man["direction"],
                resources=man["resources"],
                spine_index={s["path"]: i for i, s in enumerate(man["spine"])},
            )
            cf = self._caches.book_html.put_bytes(key, doc.encode(), "text/html; charset=utf-8")
            return cf, "miss"

    def warm(self, unit_id: str, index: int, local: LocalFile | None = None) -> None:
        man = self.manifest(unit_id, local)
        if 0 <= index < len(man["spine"]):
            self.spine(unit_id, index, local)

    # ---- images --------------------------------------------------------------------------------
    def resource(self, unit_id: str, path: str, local: LocalFile | None = None) -> tuple[CachedFile, Source]:
        norm = posixpath.normpath(path)
        key = res_key(unit_id, norm, local)
        hit = self._caches.mem.get("book_res", key)
        if hit is not None:
            return CachedFile(Path(), hit.media_type, len(hit.data), "ram", hit.data), "ram"
        man = self.manifest(unit_id, local)
        if norm not in man["resources"] or not safe_member(norm):
            raise ResourceNotFound(path)
        if "svg" in man["resources"][norm]:
            return self._svg_resource(unit_id, norm, key, local)
        data = self._from_zip(unit_id, local, lambda z: _read(z, norm))
        info = check_image(data, max_bytes=defaults.PAGE_MAX_BYTES)
        self._caches.mem.put("book_res", key, data, info.media_type)
        return CachedFile(Path(norm), info.media_type, len(data), "disk", data), "miss"

    def _svg_resource(
        self, unit_id: str, norm: str, key: str, local: LocalFile | None
    ) -> tuple[CachedFile, Source]:
        with self._lock_for(key):  # single-flight: one render worker per picture
            hit = self._caches.mem.get("book_res", key)
            if hit is not None:
                return CachedFile(Path(), hit.media_type, len(hit.data), "ram", hit.data), "ram"
            try:
                raw = self._from_zip(unit_id, local, lambda z: _read(z, norm))
                data = rasterize_svg(raw, width=defaults.SVG_RASTER_WIDTH)
            except SvgError as e:
                raise ResourceNotFound(norm) from e
            self._caches.mem.put("book_res", key, data, "image/png")
            return CachedFile(Path(norm), "image/png", len(data), "disk", data), "miss"


__all__ = ["BookInvalid", "EpubStore", "PurePosixPath", "ResourceNotFound", "sanitize_xhtml"]
