"""Blocks (``text.parse_work``) -> a small EPUB 3 in Japanese, horizontal. Block html is markup we wrote."""

from __future__ import annotations

import zipfile
from datetime import UTC, datetime
from html import escape
from pathlib import Path

from oneshelf.sources.aozora.text import Block

_SPLIT_AT_HEADING = 20_000
_SPLIT_ANYWHERE = 100_000
_HEADINGS = ("h3", "h4", "h5")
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
        f'<html {_NS} lang="ja" xml:lang="ja" dir="ltr"><head><meta charset="utf-8"/>'
        f'<title>{escape(title)}</title></head><body dir="ltr">{body}</body></html>'
    )


def _sections(title: str, author: str, blocks: list[Block]) -> tuple[list[str], list[tuple[str, str]]]:
    files: list[str] = []
    nav = [("s0001.xhtml", title)]
    parts = [f"<h1>{escape(title)}</h1><p>{escape(author)}</p>"]
    size, heads = 0, 0
    for b in blocks:
        if size >= _SPLIT_ANYWHERE or (b.kind in _HEADINGS and size >= _SPLIT_AT_HEADING):
            files.append("".join(parts))
            parts, size = [], 0
        if b.kind in _HEADINGS:
            heads += 1
            nav.append((f"s{len(files) + 1:04d}.xhtml#h{heads}", b.text))
            parts.append(f'<{b.kind} id="h{heads}">{b.html}</{b.kind}>')
        elif b.kind == "hr":
            parts.append("<hr/>")
        elif b.kind == "blank":
            parts.append("<p><br/></p>")
        else:
            parts.append(f"<p>{b.html}</p>")
        size += len(b.html)
    files.append("".join(parts))
    return files, nav


def write_epub(
    dest: Path, blocks: list[Block], *, title: str, author: str, identifier: str, source_url: str
) -> int:
    credit = Block("p", escape(f"青空文庫（Aozora Bunko） {source_url}"))
    files, nav = _sections(title, author, [*blocks, credit])
    names = [f"s{i:04d}.xhtml" for i in range(1, len(files) + 1)]
    items = "".join(f'<li><a href="{escape(h)}">{escape(t)}</a></li>' for h, t in nav)
    manifest = "".join(
        f'<item id="s{i}" href="{n}" media-type="application/xhtml+xml"/>' for i, n in enumerate(names, 1)
    )
    spine = "".join(f'<itemref idref="s{i}"/>' for i in range(1, len(names) + 1))
    modified = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    opf = (
        '<?xml version="1.0" encoding="utf-8"?>\n'
        '<package xmlns="http://www.idpf.org/2007/opf" version="3.0" unique-identifier="uid" '
        'dir="ltr" xml:lang="ja"><metadata xmlns:dc="http://purl.org/dc/elements/1.1/">'
        f'<dc:identifier id="uid">urn:aozora:{escape(identifier)}</dc:identifier>'
        f"<dc:title>{escape(title)}</dc:title><dc:creator>{escape(author)}</dc:creator>"
        "<dc:language>ja</dc:language>"
        f"<dc:source>{escape(source_url)}</dc:source><dc:rights>パブリックドメイン（青空文庫）</dc:rights>"
        f'<meta property="dcterms:modified">{modified}</meta></metadata>'
        '<manifest><item id="nav" href="nav.xhtml" media-type="application/xhtml+xml" properties="nav"/>'
        f'{manifest}</manifest><spine page-progression-direction="ltr">{spine}</spine></package>'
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
