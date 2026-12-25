"""Sections of text blocks (``wikitext.parse``), each starting its own file -> a small EPUB 3 in the wiki's language.
Every string is XML-escaped."""

from __future__ import annotations

import zipfile
from datetime import UTC, datetime
from html import escape
from pathlib import Path

from oneshelf.sources.wikisource.project import WikiProject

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


def _xhtml(title: str, body: str, lang: str, direction: str) -> str:
    return (
        '<?xml version="1.0" encoding="utf-8"?>\n'
        f'<html {_NS} lang="{lang}" xml:lang="{lang}" dir="{direction}"><head><meta charset="utf-8"/>'
        f'<title>{escape(title)}</title></head><body dir="{direction}">{body}</body></html>'
    )


def _sections(title: str, sections: list[list[tuple[str, str]]]) -> tuple[list[str], list[tuple[str, str]]]:
    files: list[str] = []
    nav: list[tuple[str, str]] = [("s0001.xhtml", title)]
    parts: list[str] = [f"<h1>{escape(title)}</h1>"]
    chars, heads, in_verse = 0, 0, False
    above = title  # the heading just written, while nothing has followed it

    def close_verse() -> None:
        nonlocal in_verse
        if in_verse:
            parts.append("</div>")
            in_verse = False

    blocks = [(i > 0 and j == 0, b) for i, section in enumerate(sections) for j, b in enumerate(section)]
    for new_section, (kind, text) in blocks:
        heading = kind.startswith("h")
        if heading and not new_section and text == above:
            continue  # the page opens with its own title again
        above = text if heading else ""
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
    project: WikiProject,
) -> int:
    lang, direction = project.language, project.direction
    comma = "، " if direction == "rtl" else ", "
    credit = f"{project.credit}{comma}{LICENCE}. {source_url}"
    return write_text_epub(
        dest,
        sections,
        title=title,
        author=author,
        identifier=f"{project.db}:{identifier}",
        source_url=source_url,
        lang=lang,
        direction=direction,
        credit=credit,
        rights=f"{LICENCE} ({project.wiki_name})",
    )


def write_text_epub(
    dest: Path,
    sections: list[list[tuple[str, str]]],
    *,
    title: str,
    author: str | None,
    identifier: str,
    source_url: str,
    lang: str,
    direction: str,
    credit: str,
    rights: str | None = None,
) -> int:
    """Generate an EPUB from plain text. Only include a rights statement supplied by the source."""
    rights_xml = f"<dc:rights>{escape(rights)}</dc:rights>" if rights else ""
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
        f'dir="{direction}" xml:lang="{lang}"><metadata xmlns:dc="http://purl.org/dc/elements/1.1/">'
        f'<dc:identifier id="uid">urn:{escape(identifier)}</dc:identifier>'
        f"<dc:title>{escape(title)}</dc:title>{creator}<dc:language>{lang}</dc:language>"
        f"<dc:source>{escape(source_url)}</dc:source>{rights_xml}"
        f'<meta property="dcterms:modified">{modified}</meta></metadata>'
        '<manifest><item id="nav" href="nav.xhtml" media-type="application/xhtml+xml" properties="nav"/>'
        f'{manifest}</manifest><spine page-progression-direction="{direction}">{spine}</spine></package>'
    )
    nav_body = f'<nav epub:type="toc" id="toc"><h1>{escape(title)}</h1><ol>{items}</ol></nav>'
    toc = _xhtml(title, nav_body, lang, direction)
    with zipfile.ZipFile(dest, "w") as z:
        z.writestr(zipfile.ZipInfo("mimetype"), "application/epub+zip", compress_type=zipfile.ZIP_STORED)
        entries = [
            ("META-INF/container.xml", _CONTAINER),
            ("OEBPS/content.opf", opf),
            ("OEBPS/nav.xhtml", toc),
        ]
        entries += [
            (f"OEBPS/{n}", _xhtml(title, body, lang, direction)) for n, body in zip(names, files, strict=True)
        ]
        for name, data in entries:
            z.writestr(name, data, compress_type=zipfile.ZIP_DEFLATED)
    return dest.stat().st_size
