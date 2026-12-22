"""CBZ writer and inspector (CONTRACT FILE; plan 4.3). Downloads write; the reader and the importer read.

A CBZ is a ZIP of page images, ``ZIP_STORED`` so a page is one seek and one read, no inflate. Archives from outside
are untrusted: ``inspect_cbz`` refuses before anything is read into memory, and members are only ever read *by
name* from the archive, never extracted to a path taken from it (P-11).
"""

from __future__ import annotations

import hashlib
import os
import re
import stat
import zipfile
import zlib
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from xml.etree import ElementTree as ET  # noqa: S405  (building our own XML only; parsing uses defusedxml)

from defusedxml import ElementTree as safe_et  # type: ignore[import-untyped]  # no stubs; same as epub.py

from oneshelf.core.diskcache import sniff_media_type
from oneshelf.files.types import CbzInvalid, StagedFile
from oneshelf.reader.books import safe_member
from oneshelf.settings import defaults

_IMAGE_SUFFIXES = (".jpg", ".jpeg", ".png", ".webp", ".gif")
_NESTED = (".zip", ".cbz", ".rar", ".cbr", ".7z", ".cb7")
_EXT_FOR = {"image/jpeg": "jpg", "image/png": "png", "image/webp": "webp", "image/gif": "gif"}
_COMIC_INFO = "comicinfo.xml"
_DIGITS = re.compile(r"(\d+)")


@dataclass(frozen=True)
class ComicInfo:
    title: str | None = None
    series: str | None = None
    number: str | None = None
    volume: str | None = None
    language_iso: str | None = None
    web: str | None = None
    manga_rtl: bool | None = None  # True: Manga=YesAndRightToLeft; False: No; None: unknown/Yes


@dataclass(frozen=True)
class CbzInfo:
    page_names: tuple[str, ...]
    comic_info: ComicInfo | None


# ---- ComicInfo.xml ---------------------------------------------------------------------------------------
_FIELDS = (
    ("Title", "title"),
    ("Series", "series"),
    ("Number", "number"),
    ("Volume", "volume"),
    ("LanguageISO", "language_iso"),
    ("Web", "web"),
)


def comic_info_xml(info: ComicInfo) -> bytes:
    root = ET.Element("ComicInfo")
    for tag, attr in _FIELDS:
        value = getattr(info, attr)
        if value:
            ET.SubElement(root, tag).text = str(value)
    if info.manga_rtl is not None:
        ET.SubElement(root, "Manga").text = "YesAndRightToLeft" if info.manga_rtl else "No"
    return b'<?xml version="1.0" encoding="utf-8"?>\n' + ET.tostring(root, encoding="utf-8")


def parse_comic_info(data: bytes) -> ComicInfo | None:
    """None for anything that is not a well-formed ComicInfo (entity expansion and DTDs are refused)."""
    try:
        root = safe_et.fromstring(data, forbid_dtd=True)
    except Exception:  # noqa: BLE001  (defusedxml and expat raise several types; every one means "ignore it")
        return None

    def text(tag: str) -> str | None:
        el = root.find(tag)
        value = (el.text or "").strip() if el is not None else ""
        return value or None

    manga = (text("Manga") or "").lower()
    rtl = True if manga == "yesandrighttoleft" else False if manga == "no" else None
    return ComicInfo(
        title=text("Title"),
        series=text("Series"),
        number=text("Number"),
        volume=text("Volume"),
        language_iso=text("LanguageISO"),
        web=text("Web"),
        manga_rtl=rtl,
    )


# ---- reading ---------------------------------------------------------------------------------------------
def _natural_key(name: str) -> list[object]:
    return [int(p) if p.isdigit() else p.casefold() for p in _DIGITS.split(name)]


def read_member(z: zipfile.ZipFile, name: str, *, max_bytes: int) -> bytes:
    try:
        info = z.getinfo(name)
    except KeyError:
        raise CbzInvalid("missing_member") from None
    if info.file_size > max_bytes:
        raise CbzInvalid("member_too_large")
    try:
        with z.open(info) as f:
            data = f.read(max_bytes + 1)
    except (zipfile.BadZipFile, zlib.error, EOFError):  # damaged bytes: bad checksum or a cut-off member
        raise CbzInvalid("damaged_member") from None
    if len(data) > max_bytes:
        raise CbzInvalid("member_too_large")
    return data


def inspect_cbz(path: Path) -> CbzInfo:
    """Validate the archive structure and list its pages in natural order. Raises ``CbzInvalid(reason)``."""
    try:
        with path.open("rb") as f:
            if f.read(4) != b"PK\x03\x04":
                raise CbzInvalid("bad_magic")
        with zipfile.ZipFile(path) as z:
            return _inspect(z)
    except zipfile.BadZipFile:
        raise CbzInvalid("bad_zip") from None
    except (zipfile.LargeZipFile, NotImplementedError, RuntimeError):
        raise CbzInvalid("bad_zip") from None  # unsupported compression, encrypted central directory, ...


def _inspect(z: zipfile.ZipFile) -> CbzInfo:
    infos = z.infolist()
    if len(infos) > defaults.CBZ_MAX_ENTRIES:
        raise CbzInvalid("too_many_entries")
    seen: set[str] = set()
    pages: list[str] = []
    total = 0
    comic_name: str | None = None
    for i in infos:
        name = i.filename
        if not safe_member(name):
            raise CbzInvalid("unsafe_name")
        if name in seen:
            raise CbzInvalid("duplicate_name")
        seen.add(name)
        if i.flag_bits & 0x1:
            raise CbzInvalid("encrypted")
        if stat.S_ISLNK(i.external_attr >> 16):
            raise CbzInvalid("symlink")
        if i.is_dir():
            continue
        low = name.lower()
        if low.endswith(_NESTED):
            raise CbzInvalid("nested_archive")
        total += i.file_size
        if total > defaults.CBZ_MAX_BYTES:
            raise CbzInvalid("too_large")
        if i.file_size > defaults.CBZ_RATIO_MIN_ENTRY_BYTES and i.file_size > defaults.CBZ_MAX_RATIO * max(
            i.compress_size, 1
        ):
            raise CbzInvalid("ratio")
        if low.endswith(_IMAGE_SUFFIXES):
            pages.append(name)
        elif low == _COMIC_INFO:
            comic_name = name
    if not pages:
        raise CbzInvalid("no_images")
    if len(pages) > defaults.CBZ_MAX_PAGES:
        raise CbzInvalid("too_many_pages")
    pages.sort(key=_natural_key)
    comic = None
    if comic_name is not None:
        try:
            comic = parse_comic_info(read_member(z, comic_name, max_bytes=defaults.CBZ_COMIC_INFO_MAX_BYTES))
        except CbzInvalid:
            comic = None  # an oversized ComicInfo is ignored, not a reason to refuse the pages
    return CbzInfo(tuple(pages), comic)


# ---- writing ---------------------------------------------------------------------------------------------
def write_cbz(dest: Path, pages: Sequence[Path], *, info: ComicInfo | None) -> StagedFile:
    """Write ``pages`` (already validated images, in reading order) as ``0001.jpg`` ... into a stored ZIP at
    ``dest`` (ComicInfo.xml first when given), fsync it and return its description. The extension of each member
    comes from the sniffed content, never from the source file's name. On any failure ``dest`` is removed."""
    if not pages:
        raise CbzInvalid("no_images")
    names: list[str] = []
    try:
        with zipfile.ZipFile(dest, "w", zipfile.ZIP_STORED, allowZip64=True) as z:
            if info is not None:
                z.writestr("ComicInfo.xml", comic_info_xml(info))
            for n, src in enumerate(pages, start=1):
                data = src.read_bytes()
                ext = _EXT_FOR.get(sniff_media_type(data[:16]))
                if ext is None:
                    raise CbzInvalid("bad_page")
                name = f"{n:04d}.{ext}"
                z.writestr(zipfile.ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0)), data)
                names.append(name)
        digest = hashlib.sha256()
        with dest.open("rb") as f:
            for block in iter(lambda: f.read(1 << 20), b""):
                digest.update(block)
            f.flush()
            os.fsync(f.fileno())
        size = dest.stat().st_size
    except BaseException:
        dest.unlink(missing_ok=True)
        raise
    return StagedFile(dest, "cbz", size, digest.hexdigest(), tuple(names), len(names))


__all__ = [
    "CbzInfo",
    "CbzInvalid",
    "ComicInfo",
    "comic_info_xml",
    "inspect_cbz",
    "parse_comic_info",
    "read_member",
    "write_cbz",
]
