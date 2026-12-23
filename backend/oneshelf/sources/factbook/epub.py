"""One country profile -> EPUB 3: a title page, then one XHTML chapter per Factbook section; its fields are
headings and paragraphs. Every string from the JSON is reduced to text (``text.paragraphs``) and escaped."""

from __future__ import annotations

import zipfile
from datetime import UTC, datetime
from html import escape
from pathlib import Path
from typing import Any

from oneshelf.sources.factbook.text import paragraphs, plain

_NS = 'xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops"'
_CONTAINER = (
    '<?xml version="1.0"?><container version="1.0" '
    'xmlns="urn:oasis:names:tc:opendocument:xmlns:container"><rootfiles>'
    '<rootfile full-path="OEBPS/content.opf" media-type="application/oebps-package+xml"/>'
    "</rootfiles></container>"
)
_MAX_DEPTH = 8


def _xhtml(title: str, body: str) -> str:
    return (
        '<?xml version="1.0" encoding="utf-8"?>\n'
        f'<html {_NS} lang="en" xml:lang="en" dir="ltr"><head><meta charset="utf-8"/>'
        f'<title>{escape(title)}</title></head><body dir="ltr">{body}</body></html>'
    )


def _fields(value: Any, depth: int) -> str:
    if not isinstance(value, dict):
        return "".join(f"<p>{escape(x)}</p>" for x in paragraphs(value))
    out = []
    for key, child in value.items():
        if key in ("text", "note"):
            out.append(_fields(child, depth))
            continue
        inner = _fields(child, depth + 1) if depth < _MAX_DEPTH else ""
        if inner:
            level = min(depth, 4)
            out.append(f"<h{level}>{escape(plain(key))}</h{level}>{inner}")
    return "".join(out)


def write_epub(dest: Path, doc: dict[str, Any], *, title: str, code: str, about: list[str]) -> None:
    chapters: list[tuple[str, str, str]] = [
        ("title.xhtml", title, f"<h1>{escape(title)}</h1>" + "".join(f"<p>{escape(x)}</p>" for x in about))
    ]
    for section, fields in doc.items():
        name, inner = plain(section), _fields(fields, 2)
        if name and inner:
            chapters.append((f"s{len(chapters):02d}.xhtml", name, f"<h1>{escape(name)}</h1>{inner}"))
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
        f'<dc:identifier id="uid">urn:factbook:{code}</dc:identifier><dc:title>{escape(title)}</dc:title>'
        "<dc:creator>Central Intelligence Agency</dc:creator><dc:language>en</dc:language>"
        f'<meta property="dcterms:modified">{modified}</meta></metadata>'
        '<manifest><item id="nav" href="nav.xhtml" media-type="application/xhtml+xml" properties="nav"/>'
        f"{manifest}</manifest><spine>{spine}</spine></package>"
    )
    links = "".join(f'<li><a href="{n}">{escape(t)}</a></li>' for n, t, _ in chapters)
    nav = _xhtml(title, f'<nav epub:type="toc" id="toc"><ol>{links}</ol></nav>')
    with zipfile.ZipFile(dest, "w") as z:
        z.writestr(zipfile.ZipInfo("mimetype"), "application/epub+zip", compress_type=zipfile.ZIP_STORED)
        for name, data in (
            ("META-INF/container.xml", _CONTAINER),
            ("OEBPS/content.opf", opf),
            ("OEBPS/nav.xhtml", nav),
            *((f"OEBPS/{n}", _xhtml(t, body)) for n, t, body in chapters),
        ):
            z.writestr(name, data, compress_type=zipfile.ZIP_DEFLATED)
