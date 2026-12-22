"""One OAI-PMH ``ListRecords`` page in DSpace ``xoai`` format -> book records. Parsed as data only.

A book is listed only when its ORIGINAL bundle holds a PDF under an open (Creative Commons) licence: the PDF's own
``rightsuri`` / ``rights`` decides; when the bitstream says nothing, the record's ``dc.rights`` does.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any
from urllib.parse import unquote, urlsplit

from defusedxml import ElementTree  # type: ignore[import-untyped]  # no stubs; same as Gutenberg

from oneshelf.settings import defaults
from oneshelf.sources.base import SourceError

HOST = "library.oapen.org"
PREFIX = "20.500.12657"
KEY_PAT = r"[1-9]\d{0,8}"
_BITSTREAM_PATH = re.compile(rf"^/bitstream/{re.escape(PREFIX)}/({KEY_PAT})/\d{{1,4}}/([^/]+)$")
_CC = re.compile(r"^https?://(?:www\.)?creativecommons\.org/(licenses|publicdomain)/([a-z-]+)(?:/(\d\.\d))?")
_OAI = "{http://www.openarchives.org/OAI/2.0/}"
_X = "{http://www.lyncode.com/xoai}"
# ISO 639-2 (as OAPEN writes them) -> the two-letter codes the profiles use; anything else is kept as it is.
_LANGS = {
    "ara": "ar", "eng": "en", "ger": "de", "deu": "de", "fre": "fr", "fra": "fr", "ita": "it", "spa": "es",
    "dut": "nl", "nld": "nl", "por": "pt", "rus": "ru", "pol": "pl", "swe": "sv", "dan": "da", "nor": "no",
    "fin": "fi", "tur": "tr", "per": "fa", "fas": "fa", "heb": "he", "urd": "ur", "chi": "zh", "zho": "zh",
    "jpn": "ja", "cat": "ca", "cze": "cs", "ces": "cs", "gre": "el", "ell": "el", "hun": "hu",
}  # fmt: skip


@dataclass(frozen=True)
class Book:
    key: str
    title: str
    alt_title: str | None
    authors: str | None
    languages: tuple[str, ...]
    description: str | None
    publisher: str | None
    year: str | None
    licence: str
    pdf_url: str
    size: int | None
    thumb_url: str | None = None


@dataclass(frozen=True)
class Page:
    books: tuple[Book, ...]
    removed: tuple[str, ...]  # deleted, or no longer something we list
    token: str | None
    error: str | None = None  # the OAI-PMH error code, e.g. "badResumptionToken"


def pdf_key(url: str) -> str | None:
    """The record id when ``url`` is exactly an OAPEN PDF bitstream (https, our host, no query or traversal)."""
    try:
        parts = urlsplit(url)
        port = parts.port
    except ValueError:
        return None
    if parts.scheme != "https" or parts.hostname != HOST or port is not None:
        return None
    if parts.query or parts.fragment:
        return None
    m = _BITSTREAM_PATH.fullmatch(parts.path)
    if m is None:
        return None
    name = unquote(m.group(2))
    if "/" in name or "\\" in name or ".." in name or not name.lower().endswith(".pdf"):
        return None
    return m.group(1)


def thumb_key(url: str) -> str | None:
    """The record id when ``url`` is exactly an OAPEN thumbnail bitstream (same rules as ``pdf_key``)."""
    try:
        parts = urlsplit(url)
        port = parts.port
    except ValueError:
        return None
    if parts.scheme != "https" or parts.hostname != HOST or port is not None:
        return None
    if parts.query or parts.fragment:
        return None
    m = _BITSTREAM_PATH.fullmatch(parts.path)
    if m is None:
        return None
    name = unquote(m.group(2))
    if "/" in name or "\\" in name or ".." in name or not name.lower().endswith((".jpg", ".jpeg", ".png")):
        return None
    return m.group(1)


def _clean(s: str | None) -> str:
    return " ".join(unicodedata.normalize("NFC", s or "").split())


def _licence(uri: str | None) -> str | None:
    m = _CC.match((uri or "").strip().lower())
    if m is None:
        return None
    if m.group(1) == "publicdomain":
        return "CC0" if m.group(2) == "zero" else "Public domain"
    return f"CC {m.group(2).upper()}" + (f" {m.group(3)}" if m.group(3) else "")


def _children(e: Any, name: str) -> Iterator[Any]:
    for c in e:
        if c.tag == f"{_X}element" and c.get("name") == name:
            yield c


def _fields(e: Any, *path: str, field: str = "value") -> list[str]:
    """All ``field`` texts under ``element[path...]``, whatever the language-qualifier elements in between."""
    nodes = [e]
    for name in path:
        nodes = [c for n in nodes for c in _children(n, name)]
    out = [_clean(f.text) for n in nodes for f in n.iter(f"{_X}field") if f.get("name") == field]
    return [x for x in out if x]


def _plain_title(md: Any) -> str:
    """``dc.title.<lang>``, not the ``alternative`` qualifier nested beside it."""
    for dc in _children(md, "dc"):
        for title in _children(dc, "title"):
            for qualifier in title:
                if qualifier.get("name") == "alternative":
                    continue
                for f in qualifier.findall(f"{_X}field"):
                    if f.get("name") == "value" and _clean(f.text):
                        return _clean(f.text)
    return ""


def _publisher(md: Any) -> str | None:
    for linked in _children(md, "linkedItemsMetadata"):
        for pub in _children(linked, "oapen.relation.isPublishedBy"):
            names = _fields(pub, "publisher.name")
            if names:
                return names[0]
    return None


def _pdf(md: Any) -> tuple[str, str, int | None] | None:
    """(url, licence, size) of the largest openly licensed PDF in the ORIGINAL bundle."""
    fallback = _fields(md, "dc", "rights")
    best: tuple[str, str, int | None] | None = None
    for bundles in _children(md, "bundles"):
        for bundle in _children(bundles, "bundle"):
            if not any(
                f.get("name") == "name" and f.text == "ORIGINAL" for f in bundle.findall(f"{_X}field")
            ):
                continue
            for streams in _children(bundle, "bitstreams"):
                for bs in _children(streams, "bitstream"):
                    f = {x.get("name"): (x.text or "").strip() for x in bs.findall(f"{_X}field")}
                    if f.get("format") != "application/pdf":
                        continue
                    url = re.sub(r"^http://", "https://", f.get("url", ""))
                    if pdf_key(url) is None:
                        continue
                    own = [x for x in (f.get("rightsuri"), f.get("rights")) if x]
                    found = [x for x in map(_licence, own or fallback) if x]
                    if not found:
                        continue
                    size = int(f["size"]) if f.get("size", "").isdigit() else None
                    if size is not None and size > defaults.PDF_MAX_BYTES:
                        continue
                    if best is None or (size or 0) > (best[2] or 0):
                        best = (url, found[0], size)
    return best


def _thumbnail(md: Any, key: str) -> str | None:
    """The generated image in the THUMBNAIL bundle, if the record has one."""
    for bundles in _children(md, "bundles"):
        for bundle in _children(bundles, "bundle"):
            if not any(
                f.get("name") == "name" and f.text == "THUMBNAIL" for f in bundle.findall(f"{_X}field")
            ):
                continue
            for streams in _children(bundle, "bitstreams"):
                for bs in _children(streams, "bitstream"):
                    for f in bs.findall(f"{_X}field"):
                        if f.get("name") == "url":
                            url = re.sub(r"^http://", "https://", (f.text or "").strip())
                            if thumb_key(url) == key:
                                return url
    return None


def _book(key: str, md: Any) -> Book | None:
    title = _plain_title(md)
    pdf = _pdf(md)
    if not title or pdf is None or pdf_key(pdf[0]) != key:
        return None
    alt = _fields(md, "dc", "title", "alternative")
    people = _fields(md, "dc", "contributor", "author") or _fields(md, "dc", "contributor", "editor")
    codes = _fields(md, "dc", "language")
    langs = tuple(
        dict.fromkeys(_LANGS.get(c.lower(), c.lower()) for c in codes if c.isalpha() and len(c) <= 3)
    )
    abstract = _fields(md, "dc", "description", "abstract") or _fields(md, "oapen", "abstract")
    year = _fields(md, "dc", "date", "issued")
    return Book(
        key=key,
        title=title,
        alt_title=alt[0] if alt else None,
        authors=("، " if langs[:1] == ("ar",) else "; ").join(people[:5]) or None,
        languages=langs,
        description=abstract[0][: defaults.OAPEN_DESCRIPTION_MAX_CHARS] if abstract else None,
        publisher=_publisher(md),
        year=year[0][:4] if year else None,
        licence=pdf[1],
        pdf_url=pdf[0],
        size=pdf[2],
        thumb_url=_thumbnail(md, key),
    )


def parse_page(data: bytes) -> Page:
    try:
        root = ElementTree.fromstring(data, forbid_dtd=True)
    except (ElementTree.ParseError, ValueError) as e:  # defusedxml's errors subclass ValueError
        raise SourceError("parse_error", "not an OAI-PMH answer") from e
    error = root.find(f"{_OAI}error")
    if error is not None:
        return Page((), (), None, error.get("code") or "unknown")
    listing = root.find(f"{_OAI}ListRecords")
    if listing is None:
        raise SourceError("parse_error", "no ListRecords in the answer")
    books: list[Book] = []
    removed: list[str] = []
    for rec in listing.findall(f"{_OAI}record"):
        header = rec.find(f"{_OAI}header")
        if header is None:
            continue
        ident = (header.findtext(f"{_OAI}identifier") or "").rsplit("/", 1)[-1]
        if not re.fullmatch(KEY_PAT, ident):
            continue
        sets = {(s.text or "").strip() for s in header.findall(f"{_OAI}setSpec")}
        md = rec.find(f"{_OAI}metadata/{_X}metadata")
        dark = bool(sets & set(defaults.OAPEN_HIDDEN_SETS))
        book = None if md is None or dark or header.get("status") == "deleted" else _book(ident, md)
        if book is None:
            removed.append(ident)
        else:
            books.append(book)
    token = (listing.findtext(f"{_OAI}resumptionToken") or "").strip()
    return Page(tuple(books), tuple(removed), token or None)
