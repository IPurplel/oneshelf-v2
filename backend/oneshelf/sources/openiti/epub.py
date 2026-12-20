"""OpenITI mARkdown -> EPUB 3 (pure Python, streamed section by section).

Header block dropped; ``### |`` headings become headings and contents entries; ``# `` lines start a paragraph and
``~~`` lines continue it; page markers (``PageV01P001``), milestones (``ms12``), poetry ``%`` separators and inline
OpenITI tags are removed; every character of text is HTML-escaped (source text is untrusted data).
Small sections are coalesced into one XHTML file and very long runs are split, so the spine stays a sane size.
"""

from __future__ import annotations

import re
import zipfile
from datetime import UTC, datetime
from html import escape
from pathlib import Path

from oneshelf.settings import defaults
from oneshelf.sources.base import SourceError

MAGIC = "######OpenITI#"
HEADER_END = "#META#Header#End#"
MIN_FILE_CHARS = (
    20_000  # a new XHTML file starts at the next heading once this much text is in the current one
)
MAX_FILE_CHARS = 150_000  # ... or at the next paragraph once this much is
LICENCE = "CC BY-NC-SA 4.0"

_PAGE = re.compile(r"(?<!\w)PageV\w+P\d+(?!\w)")
_MILESTONE = re.compile(r"(?<!\w)ms\d+(?!\w)")
_TAG = re.compile(r"\$[A-Za-z_]+\$|@[A-Za-z_]+@")
_POETRY = re.compile(r"\s*%\s*")
_CTRL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]")
_SPACE = re.compile(r"\s+")
_PAGE_HEADING = re.compile(r"^\[[^\]]{0,12}\d+\]$")
_NS = 'xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops"'


def _clean(s: str) -> str:
    s = _PAGE.sub(" ", s)
    s = _MILESTONE.sub(" ", s)
    s = _TAG.sub(" ", s)
    s = _POETRY.sub(" ", s)
    s = _CTRL.sub("", s)
    return _SPACE.sub(" ", s.replace("~~", " ")).strip()


def _xhtml(title: str, body: str) -> str:
    return (
        '<?xml version="1.0" encoding="utf-8"?>\n'
        f'<html {_NS} lang="ar" xml:lang="ar" dir="rtl"><head><meta charset="utf-8"/>'
        f"<title>{escape(title)}</title></head>"
        f'<body dir="rtl">{body}</body></html>'
    )


class _Writer:
    def __init__(self, z: zipfile.ZipFile, title: str) -> None:
        self.z = z
        self.title = title
        self.files: list[str] = []
        self.nav: list[tuple[str, str]] = []  # (href, text)
        self._parts: list[str] = []
        self._chars = 0
        self._heads = 0
        self._preface = False  # paragraphs seen before the first heading
        self.paragraphs = 0

    def _flush(self) -> None:
        if not self._parts:
            return
        name = f"s{len(self.files) + 1:04d}.xhtml"
        self.z.writestr(f"OEBPS/{name}", _xhtml(self.title, "".join(self._parts)), zipfile.ZIP_DEFLATED)
        self.files.append(name)
        self._parts, self._chars = [], 0

    def _next_name(self) -> str:
        return f"s{len(self.files) + 1:04d}.xhtml"

    def heading(self, level: int, text: str) -> None:
        if self._chars >= MIN_FILE_CHARS:
            self._flush()
        self._heads += 1
        anchor = f"h{self._heads}"
        self.nav.append((f"{self._next_name()}#{anchor}", text))
        n = min(level, 3) + 1
        self._parts.append(f'<h{n} id="{anchor}">{escape(text)}</h{n}>')
        self._chars += len(text)

    def paragraph(self, text: str) -> None:
        for piece in _split_long(text, defaults.OPENITI_EPUB_MAX_PARA_CHARS):
            if self._chars >= MAX_FILE_CHARS:
                self._flush()
            if not self._heads:
                self._preface = True
            self._parts.append(f"<p>{escape(piece)}</p>")
            self._chars += len(piece)
            self.paragraphs += 1

    def finish(self) -> list[tuple[str, str]]:
        self._flush()
        nav = list(self.nav)
        if not nav or self._preface:
            nav.insert(0, (f"{self.files[0]}", self.title))
        return nav


def _split_long(text: str, limit: int) -> list[str]:
    """``text`` in pieces of at most ``limit`` characters, cut at the last whitespace before the limit when there
    is one (a text with no line breaks must not become one huge XHTML paragraph)."""
    out: list[str] = []
    while len(text) > limit:
        cut = text.rfind(" ", 0, limit)
        if cut <= limit // 2:
            cut = limit
        out.append(text[:cut].strip())
        text = text[cut:].lstrip()
    if text:
        out.append(text)
    return [p for p in out if p]


def markdown_to_epub(src: Path, dest: Path, *, title: str, author: str | None, identifier: str) -> int:
    """Convert the mARkdown file ``src`` into the EPUB ``dest``; returns its size. ``SourceError("unavailable")``
    when ``src`` is not OpenITI mARkdown text (HTML error page, binary, empty) or holds no text."""
    title = _clean(title) or identifier
    author = (_clean(author) or None) if author else None
    with src.open("rb") as fh:
        head = fh.read(4096)
    if b"\x00" in head or not head.lstrip(b"\xef\xbb\xbf").lstrip().startswith(MAGIC.encode()):
        raise SourceError("unavailable", "the download is not an OpenITI text")
    try:
        with zipfile.ZipFile(dest, "w", allowZip64=True) as z:
            z.writestr(zipfile.ZipInfo("mimetype"), "application/epub+zip", compress_type=zipfile.ZIP_STORED)
            z.writestr(
                "META-INF/container.xml",
                '<?xml version="1.0"?><container version="1.0" '
                'xmlns="urn:oasis:names:tc:opendocument:xmlns:container"><rootfiles>'
                '<rootfile full-path="OEBPS/content.opf" media-type="application/oebps-package+xml"/>'
                "</rootfiles></container>",
                compress_type=zipfile.ZIP_DEFLATED,
            )
            w = _Writer(z, title)
            _convert(src, w)
            if not w.paragraphs:
                raise SourceError("unavailable", "the text is empty")
            nav = w.finish()
            z.writestr("OEBPS/nav.xhtml", _nav(title, nav), zipfile.ZIP_DEFLATED)
            z.writestr("OEBPS/content.opf", _opf(title, author, identifier, w.files), zipfile.ZIP_DEFLATED)
    except BaseException:
        dest.unlink(missing_ok=True)
        raise
    return dest.stat().st_size


def _convert(src: Path, w: _Writer) -> None:
    in_header = True
    para: list[str] = []
    para_chars = 0
    limit = defaults.OPENITI_EPUB_MAX_PARA_CHARS

    def end_para() -> None:
        nonlocal para_chars
        if para:
            text = _clean(" ".join(para))
            if text:
                w.paragraph(text)
            para.clear()
        para_chars = 0

    def add(s: str) -> None:
        nonlocal para_chars
        para.append(s)
        para_chars += len(s)
        if para_chars >= limit:  # a long run of continuation lines is written out in bounded pieces
            end_para()

    with src.open("r", encoding="utf-8", errors="replace", newline=None) as fh:
        for raw in fh:
            line = raw.rstrip("\n").lstrip("\ufeff")
            if in_header:
                if line.startswith(HEADER_END):
                    in_header = False
                    continue
                if not line.strip() or line.startswith(("######OpenITI#", "#META#")):
                    continue
                in_header = False  # no end marker: the text starts at the first non-header line
            if not line.strip():
                end_para()
            elif line.startswith("~~"):
                add(line[2:])
            elif line.startswith("### |"):
                end_para()
                rest = line[4:]
                level = len(rest) - len(rest.lstrip("|"))
                text = _clean(rest.replace("|", " "))
                if text and text.upper() != "PARATEXT" and not _PAGE_HEADING.match(text):
                    w.heading(level, text)
            elif line.startswith("###"):
                end_para()  # other structural tags carry no text
            elif line.startswith("#"):
                end_para()
                add(line.lstrip("#").lstrip())
            else:
                end_para()
                add(line)
        end_para()


def _nav(title: str, entries: list[tuple[str, str]]) -> str:
    items = "".join(f'<li><a href="{escape(h)}">{escape(t)}</a></li>' for h, t in entries)
    return _xhtml(title, f'<nav epub:type="toc" id="toc"><h1>{escape(title)}</h1><ol>{items}</ol></nav>')


def _opf(title: str, author: str | None, identifier: str, files: list[str]) -> str:
    manifest = "".join(
        f'<item id="s{i}" href="{f}" media-type="application/xhtml+xml"/>' for i, f in enumerate(files, 1)
    )
    spine = "".join(f'<itemref idref="s{i}"/>' for i in range(1, len(files) + 1))
    creator = f"<dc:creator>{escape(author)}</dc:creator>" if author else ""
    modified = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    return (
        '<?xml version="1.0" encoding="utf-8"?>\n'
        '<package xmlns="http://www.idpf.org/2007/opf" version="3.0" unique-identifier="uid" '
        'dir="rtl" xml:lang="ar"><metadata xmlns:dc="http://purl.org/dc/elements/1.1/">'
        f'<dc:identifier id="uid">urn:openiti:{escape(identifier)}</dc:identifier>'
        f"<dc:title>{escape(title)}</dc:title>{creator}<dc:language>ar</dc:language>"
        f"<dc:rights>{LICENCE} (OpenITI / KITAB)</dc:rights>"
        f'<meta property="dcterms:modified">{modified}</meta></metadata>'
        '<manifest><item id="nav" href="nav.xhtml" media-type="application/xhtml+xml" properties="nav"/>'
        f'{manifest}</manifest><spine page-progression-direction="rtl">{spine}</spine></package>'
    )
