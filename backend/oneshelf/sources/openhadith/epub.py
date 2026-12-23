"""One hadith book -> EPUB 3: one XHTML file per chapter of ``size`` hadiths, so the reader opens one small file.
Every character of the source text is HTML-escaped (source text is untrusted data)."""

from __future__ import annotations

import zipfile
from datetime import UTC, datetime
from html import escape
from itertools import groupby
from pathlib import Path

ATTRIBUTION = "Open-Hadith-Data (ODbL 1.0)"
LICENCE_URLS = (
    "http://opendatacommons.org/licenses/odbl/1.0/",
    "http://opendatacommons.org/licenses/dbcl/1.0/",
)
_NS = 'xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops"'


def chapter_title(index: int, size: int, last: int) -> str:
    """``index`` counts from 0; ``last`` is the book's last hadith number."""
    return f"الأحاديث {index * size + 1}–{min((index + 1) * size, last)}"


def _xhtml(title: str, body: str) -> str:
    return (
        '<?xml version="1.0" encoding="utf-8"?>\n'
        f'<html {_NS} lang="ar" xml:lang="ar" dir="rtl"><head><meta charset="utf-8"/>'
        f"<title>{escape(title)}</title></head>"
        f'<body dir="rtl">{body}</body></html>'
    )


def build_epub(
    dest: Path,
    hadiths: list[tuple[int, str]],
    *,
    size: int,
    title: str,
    author: str,
    identifier: str,
    source_url: str,
) -> int:
    """``hadiths`` in number order. Returns the file's size."""
    last = hadiths[-1][0]
    groups = [(i, list(g)) for i, g in groupby(hadiths, key=lambda h: (h[0] - 1) // size)]
    credit = f'<p dir="ltr">{escape(ATTRIBUTION)} · {escape(source_url)} · {" · ".join(LICENCE_URLS)}</p>'
    files: list[str] = []
    nav: list[str] = []
    with zipfile.ZipFile(dest, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr(zipfile.ZipInfo("mimetype"), "application/epub+zip", compress_type=zipfile.ZIP_STORED)
        z.writestr(
            "META-INF/container.xml",
            '<?xml version="1.0"?><container version="1.0" '
            'xmlns="urn:oasis:names:tc:opendocument:xmlns:container"><rootfiles>'
            '<rootfile full-path="OEBPS/content.opf" media-type="application/oebps-package+xml"/>'
            "</rootfiles></container>",
        )
        for index, group in groups:
            name = f"c{len(files) + 1:04d}.xhtml"
            heading = chapter_title(index, size, last)
            body = f"<h2>{escape(heading)}</h2>" + "".join(
                f"<p><b>{n}</b> {escape(text)}</p>" for n, text in group
            )
            if index == groups[-1][0]:
                body += credit
            z.writestr(f"OEBPS/{name}", _xhtml(title, body))
            files.append(name)
            nav.append(f'<li><a href="{name}">{escape(heading)}</a></li>')
        toc = f'<nav epub:type="toc" id="toc"><h1>{escape(title)}</h1><ol>{"".join(nav)}</ol></nav>'
        z.writestr("OEBPS/nav.xhtml", _xhtml(title, toc))
        manifest = "".join(
            f'<item id="c{i}" href="{f}" media-type="application/xhtml+xml"/>' for i, f in enumerate(files, 1)
        )
        spine = "".join(f'<itemref idref="c{i}"/>' for i in range(1, len(files) + 1))
        modified = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
        z.writestr(
            "OEBPS/content.opf",
            '<?xml version="1.0" encoding="utf-8"?>\n'
            '<package xmlns="http://www.idpf.org/2007/opf" version="3.0" unique-identifier="uid" '
            'dir="rtl" xml:lang="ar"><metadata xmlns:dc="http://purl.org/dc/elements/1.1/">'
            f'<dc:identifier id="uid">urn:openhadith:{escape(identifier)}</dc:identifier>'
            f"<dc:title>{escape(title)}</dc:title><dc:creator>{escape(author)}</dc:creator>"
            f"<dc:language>ar</dc:language><dc:source>{escape(source_url)}</dc:source>"
            f"<dc:rights>{escape(ATTRIBUTION)}</dc:rights>"
            f'<meta property="dcterms:modified">{modified}</meta></metadata>'
            '<manifest><item id="nav" href="nav.xhtml" media-type="application/xhtml+xml" properties="nav"/>'
            f'{manifest}</manifest><spine page-progression-direction="rtl">{spine}</spine></package>',
        )
    return dest.stat().st_size
