"""A book's HTML page -> EPUB 3. The words are kept, with the site's title block and licence line at the top;
scripts, pictures, links and the site's navigation banner are left out."""

from __future__ import annotations

import re
import zipfile
from datetime import UTC, datetime
from pathlib import Path

from oneshelf.sources import html as h
from oneshelf.sources.base import SourceError

# the same cleaning rules as the other HTML-to-EPUB source
from oneshelf.sources.womenwriters.epub import _CONTAINER, Page, _blocks, _chapters, _xhtml, _xml

_BANNER = re.compile(
    r"<!--\s*ebook header include\s*-->.*?<!--\s*END ebook header include\s*-->", re.I | re.S
)
_TERMS = (
    "Project Gutenberg Australia eBooks are public domain in Australia unless the book says otherwise. Copyright "
    "laws differ between countries: check yours before downloading or redistributing. In Saudi Arabia the term "
    "is the life of the author plus 50 years. Licence: https://gutenberg.net.au/licence.html"
)


def parse_page(data: bytes) -> Page:
    try:
        source = data.decode("utf-8")
    except UnicodeDecodeError:
        source = data.decode("cp1252", errors="replace")
    doc = h.parse(_BANNER.sub("", source, count=1))
    blocks = [] if doc.body is None else _blocks(doc.body)
    if not any(b.size for b in blocks):
        raise SourceError("parse_error", "no book on the page")
    return Page(tuple(blocks), ())


def write_epub(dest: Path, page: Page, *, title: str, author: str | None, url: str, key: str) -> None:
    by = f"<p>{_xml(author)}</p>" if author else ""
    about = (
        f"<h1>{_xml(title)}</h1>{by}<p>From Project Gutenberg Australia: {_xml(url)}</p>"
        f"<p>{_xml(_TERMS)}</p><p>Pictures are not included.</p>"
    )
    chapters = [(title, about), *_chapters(title, [page])]
    names = [f"s{i:04d}.xhtml" for i in range(1, len(chapters) + 1)]
    manifest = "".join(
        f'<item id="s{i}" href="{n}" media-type="application/xhtml+xml"/>' for i, n in enumerate(names, 1)
    )
    spine = "".join(f'<itemref idref="s{i}"/>' for i in range(1, len(names) + 1))
    modified = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    creator = f"<dc:creator>{_xml(author)}</dc:creator>" if author else ""
    opf = (
        '<?xml version="1.0" encoding="utf-8"?>\n'
        '<package xmlns="http://www.idpf.org/2007/opf" version="3.0" unique-identifier="uid" xml:lang="en">'
        '<metadata xmlns:dc="http://purl.org/dc/elements/1.1/">'
        f'<dc:identifier id="uid">urn:pgau:{_xml(key)}</dc:identifier>'
        f"<dc:title>{_xml(title)}</dc:title>{creator}<dc:language>en</dc:language>"
        f"<dc:source>{_xml(url)}</dc:source><dc:rights>Public domain in Australia</dc:rights>"
        f'<meta property="dcterms:modified">{modified}</meta></metadata>'
        '<manifest><item id="nav" href="nav.xhtml" media-type="application/xhtml+xml" properties="nav"/>'
        f"{manifest}</manifest><spine>{spine}</spine></package>"
    )
    links = "".join(
        f'<li><a href="{n}">{_xml(t)}</a></li>' for n, (t, _) in zip(names, chapters, strict=True)
    )
    nav = _xhtml(title, f'<nav epub:type="toc"><ol>{links}</ol></nav>')
    with zipfile.ZipFile(dest, "w") as z:
        z.writestr("mimetype", "application/epub+zip", compress_type=zipfile.ZIP_STORED)
        for name, data in (
            ("META-INF/container.xml", _CONTAINER),
            ("OEBPS/content.opf", opf),
            ("OEBPS/nav.xhtml", nav),
            *((f"OEBPS/{n}", _xhtml(t, body)) for n, (t, body) in zip(names, chapters, strict=True)),
        ):
            z.writestr(name, data, compress_type=zipfile.ZIP_DEFLATED)
