"""Book files (EPUB and PDF) entering the ``books`` cache: validated once, here (ARCHITECTURE 8.3, 8.3a)."""

from __future__ import annotations

import zipfile
from pathlib import Path, PurePosixPath

from oneshelf.settings import defaults


class BookInvalid(Exception):
    """The file is not a usable EPUB/PDF. The API maps it to ``BOOK_INVALID`` (502)."""

    def __init__(self, detail: str) -> None:
        super().__init__(detail)
        self.detail = detail


MEDIA_TYPES = {"epub": "application/epub+zip", "pdf": "application/pdf"}
_BIG_ENTRY = 1 << 20  # the compression-ratio guard only applies to entries bigger than this


def safe_member(name: str) -> bool:
    if not name or name.startswith(("/", "\\")) or "\\" in name or "\x00" in name:
        return False
    parts = PurePosixPath(name).parts
    return ".." not in parts and not (parts and ":" in parts[0])


def validate_epub(path: Path) -> None:
    try:
        with path.open("rb") as f:
            if f.read(4) != b"PK\x03\x04":
                raise BookInvalid("not an EPUB (bad magic)")
        with zipfile.ZipFile(path) as z:
            infos = z.infolist()
            if len(infos) > defaults.EPUB_MAX_ENTRIES:
                raise BookInvalid("too many entries")
            total = 0
            for i in infos:
                if not safe_member(i.filename):
                    raise BookInvalid("unsafe entry path")
                total += i.file_size
                if total > defaults.EPUB_MAX_UNCOMPRESSED:
                    raise BookInvalid("uncompressed size over the cap")
                if (
                    i.file_size > _BIG_ENTRY
                    and i.compress_size
                    and i.file_size / i.compress_size > defaults.EPUB_MAX_RATIO
                ):
                    raise BookInvalid("compression ratio over the cap")
            if "META-INF/container.xml" not in {i.filename for i in infos}:
                raise BookInvalid("missing META-INF/container.xml")
    except zipfile.BadZipFile as e:
        raise BookInvalid("not a valid zip") from e


def validate_pdf(path: Path) -> None:
    with path.open("rb") as f:
        if f.read(5) != b"%PDF-":
            raise BookInvalid("not a PDF (bad magic)")


def validate_book(path: Path, fmt: str) -> str:
    """Validate and return the media type to store the file under."""
    if fmt == "epub":
        validate_epub(path)
    elif fmt == "pdf":
        validate_pdf(path)
    else:
        raise BookInvalid(f"unsupported format {fmt!r}")
    return MEDIA_TYPES[fmt]
