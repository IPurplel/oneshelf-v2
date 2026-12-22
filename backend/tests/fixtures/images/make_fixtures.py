"""Regenerates the image fixtures (run: python make_fixtures.py). Outputs are committed."""

import struct
import zlib
from io import BytesIO
from pathlib import Path

from PIL import Image

HERE = Path(__file__).parent


def _chunk(kind: bytes, data: bytes) -> bytes:
    return (
        struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)
    )


def crafted_png(width: int, height: int) -> bytes:
    """A PNG whose header declares a huge size but whose body is tiny (decompression-bomb shape)."""
    ihdr = struct.pack(">IIBBBBB", width, height, 8, 0, 0, 0, 0)
    idat = zlib.compress(b"\x00")
    return b"\x89PNG\r\n\x1a\n" + _chunk(b"IHDR", ihdr) + _chunk(b"IDAT", idat) + _chunk(b"IEND", b"")


def main() -> None:
    img = Image.new("RGB", (60, 90), (30, 120, 90))
    for name, fmt in (
        ("valid.jpg", "JPEG"),
        ("valid.png", "PNG"),
        ("valid.gif", "GIF"),
        ("valid.webp", "WEBP"),
    ):
        img.save(HERE / name, fmt)
    big = Image.new("RGB", (4000, 6000), (200, 180, 120))
    big.save(HERE / "big.jpg", "JPEG", quality=60)
    jpg = (HERE / "valid.jpg").read_bytes()
    png = (HERE / "valid.png").read_bytes()
    (HERE / "truncated.jpg").write_bytes(jpg[: len(jpg) // 2])
    (HERE / "truncated.png").write_bytes(png[: len(png) // 2])
    (HERE / "bomb.png").write_bytes(crafted_png(10000, 9000))  # 90 MP > IMAGE_MAX_PIXELS
    (HERE / "wide.png").write_bytes(crafted_png(70000, 1))  # side > IMAGE_MAX_SIDE
    (HERE / "mismatch.png").write_bytes(b"\xff\xd8\xff" + png[3:])  # JPEG magic, PNG body
    (HERE / "sample.svg").write_text('<svg xmlns="http://www.w3.org/2000/svg" width="10" height="10"/>')
    (HERE / "page.html").write_text("<!doctype html><html><body>blocked</body></html>")
    (HERE / "sample.xml").write_text('<?xml version="1.0"?><a/>')
    buf = BytesIO()
    Image.new("RGB", (8, 8)).save(buf, "WEBP")
    (HERE / "tiny.webp").write_bytes(buf.getvalue())


if __name__ == "__main__":
    main()
