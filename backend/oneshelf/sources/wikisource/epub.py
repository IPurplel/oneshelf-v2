"""Sections of text blocks (``wikitext.parse``), each starting its own file -> a small RTL EPUB 3. Every string is XML-escaped."""

from __future__ import annotations

import zipfile
from datetime import UTC, datetime
from html import escape
from pathlib import Path

LICENCE = "CC BY-SA 4.0"
_SPLIT_AT_HEADING = 20_000
_SPLIT_ANYWHERE = 150_000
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
        f'<html {_NS} lang="ar" xml:lang="ar" dir="rtl"><head><meta charset="utf-8"/>'
        f'<title>{escape(title)}</title></head><body dir="rtl">{body}</body></html>'
    )


def _sections(title: str, sections: list[list[tuple[str, str]]]) -> tuple[list[str], list[tuple[str, str]]]:
    files: list[str] = []
    nav: list[tuple[str, str]] = [("s0001.xhtml", title)]
    parts: list[str] = [f"<h1>{escape(title)}</h1>"]
    chars, heads, in_verse = 0, 0, False

    def close_verse() -> None:
        nonlocal in_verse
        if in_verse:
            parts.append("</div>")
            in_verse = False

    blocks = [(i > 0 and j == 0, b) for i, section in enumerate(sections) for j, b in enumerate(section)]
    for new_section, (kind, text) in blocks:
        heading = kind.startswith("h")
        if new_section or chars >= _SPLIT_ANYWHERE or (heading and chars >= _SPLIT_AT_HEADING):
            close_verse()
            files.append("".join(parts))
            parts, chars = [], 0
        if kind != "v":
            close_verse()
        if heading:
            heads += 1
            nav.append((f"s{len(files) + 1:04d}.xhtml#h{heads}", text))
            parts.append(f'<{kind} id="h{heads}">{escape(text)}</{kind}>')
        elif kind == "v":
            if not in_verse:
                parts.append('<div class="verse">')
                in_verse = True
            parts.append(f"<p>{escape(text)}</p>")
        elif kind != "vb":
            parts.append(f"<p>{escape(text)}</p>")
        chars += len(text)
    close_verse()
    files.append("".join(parts))
    return files, nav


def write_epub(
    dest: Path,
    sections: list[list[tuple[str, str]]],
    *,
    title: str,
    author: str | None,
    identifier: str,
    source_url: str,
) -> int:
    credit = f"المصدر: ويكي مصدر، {LICENCE}. {source_url}"
    files, nav = _sections(title, [*sections[:-1], [*sections[-1], ("p", credit)]])
    names = [f"s{i:04d}.xhtml" for i in range(1, len(files) + 1)]
    items = "".join(f'<li><a href="{escape(h)}">{escape(t)}</a></li>' for h, t in nav)
    manifest = "".join(
        f'<item id="s{i}" href="{n}" media-type="application/xhtml+xml"/>' for i, n in enumerate(names, 1)
    )
    spine = "".join(f'<itemref idref="s{i}"/>' for i in range(1, len(names) + 1))
    creator = f"<dc:creator>{escape(author)}</dc:creator>" if author else ""
    modified = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    opf = (
        '<?xml version="1.0" encoding="utf-8"?>\n'
        '<package xmlns="http://www.idpf.org/2007/opf" version="3.0" unique-identifier="uid" '
        'dir="rtl" xml:lang="ar"><metadata xmlns:dc="http://purl.org/dc/elements/1.1/">'
        f'<dc:identifier id="uid">urn:arwikisource:{escape(identifier)}</dc:identifier>'
        f"<dc:title>{escape(title)}</dc:title>{creator}<dc:language>ar</dc:language>"
        f"<dc:source>{escape(source_url)}</dc:source><dc:rights>{LICENCE} (Arabic Wikisource)</dc:rights>"
        f'<meta property="dcterms:modified">{modified}</meta></metadata>'
        '<manifest><item id="nav" href="nav.xhtml" media-type="application/xhtml+xml" properties="nav"/>'
        f'{manifest}</manifest><spine page-progression-direction="rtl">{spine}</spine></package>'
    )
    toc = _xhtml(title, f'<nav epub:type="toc" id="toc"><h1>{escape(title)}</h1><ol>{items}</ol></nav>')
    with zipfile.ZipFile(dest, "w") as z:
        z.writestr(zipfile.ZipInfo("mimetype"), "application/epub+zip", compress_type=zipfile.ZIP_STORED)
        entries = [
            ("META-INF/container.xml", _CONTAINER),
            ("OEBPS/content.opf", opf),
            ("OEBPS/nav.xhtml", toc),
        ]
        entries += [(f"OEBPS/{n}", _xhtml(title, body)) for n, body in zip(names, files, strict=True)]
        for name, data in entries:
            z.writestr(name, data, compress_type=zipfile.ZIP_DEFLATED)
    return dest.stat().st_size
