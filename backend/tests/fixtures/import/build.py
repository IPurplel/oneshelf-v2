"""Deterministic builders for import fixtures (good and hostile). Nothing is committed as a binary blob."""

from __future__ import annotations

import stat
import zipfile
from collections.abc import Callable
from io import BytesIO
from pathlib import Path

from PIL import Image

from oneshelf.files.cbz import ComicInfo, comic_info_xml
from tests.fixtures.epub.build import epub as _epub

PDF_DIR = Path(__file__).resolve().parents[1] / "pdf"


def jpeg(colour: int = 0, size: int = 8) -> bytes:
    buf = BytesIO()
    Image.new("RGB", (size, size), (colour % 256, 40, 40)).save(buf, "JPEG")
    return buf.getvalue()


def png(size: int = 6) -> bytes:
    buf = BytesIO()
    Image.new("RGB", (size, size), (10, 90, 60)).save(buf, "PNG")
    return buf.getvalue()


def _zip(entries: list[tuple[str | zipfile.ZipInfo, bytes]], *, deflate: bool = False) -> bytes:
    buf = BytesIO()
    comp = zipfile.ZIP_DEFLATED if deflate else zipfile.ZIP_STORED
    with zipfile.ZipFile(buf, "w", comp) as z:
        for name, data in entries:
            if isinstance(name, zipfile.ZipInfo):
                name.compress_type = comp
            z.writestr(name, data)
    return buf.getvalue()


def cbz(pages: int = 3, *, info: ComicInfo | None = None) -> bytes:
    entries: list[tuple[str | zipfile.ZipInfo, bytes]] = []
    if info is not None:
        entries.append(("ComicInfo.xml", comic_info_xml(info)))
    entries += [(f"page{n:02d}.jpg", jpeg(n * 20)) for n in range(1, pages + 1)]
    return _zip(entries)


def epub(title: str = "Fixture Book", language: str = "en", creator: str | None = None) -> bytes:
    data = _epub({"c1.xhtml": "<p>one</p>"}, language=language, title=title)
    if creator is None:
        return data
    src = zipfile.ZipFile(BytesIO(data))
    out = BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for i in src.infolist():
            body = src.read(i)
            if i.filename.endswith(".opf"):
                body = body.replace(b"</metadata>", f"<dc:creator>{creator}</dc:creator></metadata>".encode())
            z.writestr(i.filename, body)
    return out.getvalue()


def pdf(name: str = "text.pdf") -> bytes:
    return (PDF_DIR / name).read_bytes()


# ---- hostile ---------------------------------------------------------------------------------------------
def _bomb() -> bytes:
    return _zip([("0001.png", b"\x00" * (8 * 1024 * 1024))], deflate=True)


def _traversal() -> bytes:
    return _zip([("../evil.jpg", jpeg()), ("0001.jpg", jpeg())])


def _symlink() -> bytes:
    zi = zipfile.ZipInfo("0001.jpg")
    zi.external_attr = (stat.S_IFLNK | 0o777) << 16
    return _zip([(zi, b"/etc/passwd")])


def _nested_zip() -> bytes:
    return _zip([("0001.jpg", jpeg()), ("inner.zip", _zip([("a.jpg", jpeg())]))])


def _svg_page() -> bytes:
    svg = b'<svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script></svg>'
    return _zip([("0001.png", svg)])


def _html_page() -> bytes:
    return _zip([("0001.jpg", b"<html><script>alert(1)</script></html>")])


def _encrypted_entry() -> bytes:
    data = bytearray(cbz(1))
    # set the "encrypted" general-purpose flag bit in the local and central headers
    for sig, off in ((b"PK\x03\x04", 6), (b"PK\x01\x02", 8)):
        pos = bytes(data).find(sig)
        data[pos + off] |= 0x1
    return bytes(data)


def _too_many_entries() -> bytes:
    return _zip([(f"{n:05d}.txt", b"x") for n in range(4100)] + [("0001.jpg", jpeg())])


def _no_images() -> bytes:
    return _zip([("readme.txt", b"hello")])


def _oversized_dimensions() -> bytes:
    buf = BytesIO()
    Image.new("1", (70_000, 4)).save(buf, "PNG")  # side > IMAGE_MAX_SIDE (65_535)
    return _zip([("0001.png", buf.getvalue())])


def _epub_bomb() -> bytes:
    good = _epub({"c1.xhtml": "<p>one</p>"})
    src = zipfile.ZipFile(BytesIO(good))
    out = BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for i in src.infolist():
            z.writestr(i.filename, src.read(i))
        z.writestr("OEBPS/big.xhtml", b"\x00" * (8 * 1024 * 1024))
    return out.getvalue()


HOSTILE: dict[str, tuple[str, Callable[[], bytes]]] = {
    "bomb": ("cbz", _bomb),
    "traversal": ("cbz", _traversal),
    "symlink": ("cbz", _symlink),
    "nested_zip": ("cbz", _nested_zip),
    "svg_page": ("cbz", _svg_page),
    "html_page": ("cbz", _html_page),
    "encrypted_entry": ("cbz", _encrypted_entry),
    "too_many_entries": ("cbz", _too_many_entries),
    "no_images": ("cbz", _no_images),
    "oversized_dimensions": ("cbz", _oversized_dimensions),
    "epub_bomb": ("epub", _epub_bomb),
    "not_an_epub": ("epub", lambda: cbz(2)),
    "encrypted_pdf": ("pdf", lambda: pdf("encrypted.pdf")),
    "truncated_pdf": ("pdf", lambda: pdf("truncated.pdf")),
    "not_a_pdf": ("pdf", lambda: pdf("not_a_pdf.pdf")),
}
