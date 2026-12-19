"""Generate the small PDF fixtures for the P3b tests: ``uv run python tests/fixtures/pdf/make_fixtures.py``.

PDFs are written by hand (a tiny object writer) so hostile shapes -- JavaScript actions, form fields, encryption,
truncation, huge media boxes, thousands of vector paths -- can be produced exactly.  Output is deterministic.
The Arabic page is a Pillow-rendered image of Arabic text (no PDF font embedding needed); it is the shape of a
scanned Noor Book page.
"""

from __future__ import annotations

import hashlib
import sys
from io import BytesIO
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

OUT = Path(__file__).parent
ARABIC_FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"


class Pdf:
    """Minimal PDF writer: ``add`` returns the object number; ``extra`` is extra dictionary text per page."""

    def __init__(self) -> None:
        self.objs: list[bytes] = []
        self.pages: list[int] = []
        self.catalog_extra = ""
        self.encrypt_ref = ""
        self.trailer_extra = ""

    def add(self, body: bytes | str) -> int:
        self.objs.append(body.encode() if isinstance(body, str) else body)
        return len(self.objs)  # object numbers: 1-based, catalog and pages tree are added last

    def stream(self, data: bytes, extra: str = "") -> int:
        return self.add(f"<< /Length {len(data)} {extra} >>\nstream\n".encode() + data + b"\nendstream")

    def page(self, w: float, h: float, content: bytes, resources: str = "", extra: str = "") -> int:
        c = self.stream(content)
        p = self.add(
            f"<< /Type /Page /Parent PAGES 0 R /MediaBox [0 0 {w} {h}] /Contents {c} 0 R "
            f"/Resources << /Font << /F1 << /Type /Font /Subtype /Type1 /BaseFont /Helvetica >> >> {resources} >> "
            f"{extra} >>"
        )
        self.pages.append(p)
        return p

    def build(self) -> bytes:
        pages_no = len(self.objs) + 1
        cat_no = pages_no + 1
        kids = " ".join(f"{p} 0 R" for p in self.pages)
        objs = [o.replace(b"PAGES 0 R", f"{pages_no} 0 R".encode()) for o in self.objs]
        objs.append(f"<< /Type /Pages /Kids [{kids}] /Count {len(self.pages)} >>".encode())
        objs.append(f"<< /Type /Catalog /Pages {pages_no} 0 R {self.catalog_extra} >>".encode())
        out = bytearray(b"%PDF-1.7\n%\xe2\xe3\xcf\xd3\n")
        offs = []
        for i, o in enumerate(objs, 1):
            offs.append(len(out))
            out += f"{i} 0 obj\n".encode() + o + b"\nendobj\n"
        xref = len(out)
        out += f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode()
        for off in offs:
            out += f"{off:010d} 00000 n \n".encode()
        out += (
            f"trailer\n<< /Size {len(objs) + 1} /Root {cat_no} 0 R {self.trailer_extra} >>\n"
            f"startxref\n{xref}\n%%EOF\n"
        ).encode()
        return bytes(out)


def text_content(lines: list[str], size: int = 24) -> bytes:
    body = f"BT /F1 {size} Tf 40 700 Td 30 TL\n"
    body += "".join(f"({s}) Tj T*\n" for s in lines) + "ET\n"
    return body.encode()


def jpeg_xobject(pdf: Pdf, img: Image.Image, quality: int = 70) -> int:
    buf = BytesIO()
    img.convert("RGB").save(buf, "JPEG", quality=quality)
    return pdf.stream(
        buf.getvalue(),
        f"/Type /XObject /Subtype /Image /Width {img.width} /Height {img.height} "
        "/ColorSpace /DeviceRGB /BitsPerComponent 8 /Filter /DCTDecode",
    )


def scan_page(pdf: Pdf, w: int, h: int, label: str, seed: int = 0, quality: int = 70) -> None:
    img = Image.new("RGB", (w, h), (238, 232, 215))
    d = ImageDraw.Draw(img)
    for y in range(40, h - 40, 36):
        d.rectangle((50, y, w - 50 - (y * 7 + seed * 13) % 200, y + 12), fill=(40, 36, 30))
    d.text((50, 12), label, fill=(120, 20, 20))
    x = jpeg_xobject(pdf, img, quality)
    content = f"q {w} 0 0 {h} 0 0 cm /Im0 Do Q".encode()
    pdf.page(w, h, content, resources=f"/XObject << /Im0 {x} 0 R >>")


def arabic_image(w: int = 600, h: int = 800) -> Image.Image:
    img = Image.new("RGB", (w, h), (250, 247, 238))
    d = ImageDraw.Draw(img)
    font = ImageFont.truetype(ARABIC_FONT, 34)
    for i, line in enumerate(["بسم الله الرحمن الرحيم", "الكتاب الأول", "صفحة تجريبية للقراءة"]):
        d.text((w - 40, 80 + i * 70), line, fill=(20, 20, 20), font=font, anchor="ra")
    return img


def plain(n: int = 3) -> Pdf:
    pdf = Pdf()
    for i in range(n):
        pdf.page(612, 792, text_content([f"OneShelf test page {i + 1}", "Hello world"]))
    return pdf


# --- RC4 40-bit standard security handler (R2), enough to make a file that needs a user password ---
_PAD = bytes.fromhex("28BF4E5E4E758A4164004E56FFFA01082E2E00B6D0683E802F0CA9FE6453697A")


def _md5(data: bytes) -> hashlib._Hash:
    return hashlib.md5(data, usedforsecurity=False)  # the PDF standard security handler mandates MD5


def _rc4(key: bytes, data: bytes) -> bytes:
    s = list(range(256))
    j = 0
    for i in range(256):
        j = (j + s[i] + key[i % len(key)]) % 256
        s[i], s[j] = s[j], s[i]
    out = bytearray()
    i = j = 0
    for b in data:
        i = (i + 1) % 256
        j = (j + s[i]) % 256
        s[i], s[j] = s[j], s[i]
        out.append(b ^ s[(s[i] + s[j]) % 256])
    return bytes(out)


def encrypted() -> bytes:
    docid = bytes(range(16))
    p = -4 & 0xFFFFFFFF
    upw = (b"user-password" + _PAD)[:32]
    opw = (b"owner-password" + _PAD)[:32]
    owner = _rc4(_md5(opw).digest()[:5], upw)
    key = _md5(upw + owner + p.to_bytes(4, "little") + docid).digest()[:5]
    user = _rc4(key, _PAD)
    pdf = Pdf()
    content = _rc4(_md5(key + (4).to_bytes(3, "little") + b"\0\0").digest()[:10], text_content(["secret"]))
    c = pdf.stream(content)  # object 1
    assert c == 1
    pdf.add("<< /Type /Page /Parent PAGES 0 R /MediaBox [0 0 612 792] /Contents 1 0 R /Resources << >> >>")
    pdf.pages.append(2)
    enc = pdf.add(
        f"<< /Filter /Standard /V 1 /R 2 /O <{owner.hex()}> /U <{user.hex()}> /P {p - (1 << 32)} >>"
    )
    pdf.trailer_extra = f"/Encrypt {enc} 0 R /ID [<{docid.hex()}> <{docid.hex()}>]"
    return pdf.build()


def js_and_form(with_js: bool) -> bytes:
    pdf = Pdf()
    widget = "<< /Type /Annot /Subtype /Widget /FT /Tx /T (name) /V (hello) /Rect [50 600 300 630] /F 4 >>"
    w = len(pdf.objs) + 1
    pdf.add(widget)
    js = "<< /Type /Action /S /JavaScript /JS (app.alert\\('pwned'\\); this.getURL\\('http://127.0.0.1:9/x'\\);) >>"
    pdf.page(
        612,
        792,
        text_content(["form page"]),
        extra=f"/Annots [{w} 0 R]" + (f" /AA << /O {js} >>" if with_js else ""),
    )
    pdf.catalog_extra = f"/AcroForm << /Fields [{w} 0 R] >>"
    if with_js:
        pdf.catalog_extra += f" /OpenAction {js} /Names << /JavaScript << /Names [(a) {js}] >> >>"
    return pdf.build()


def expensive() -> bytes:
    """One page of ~40k wide stroked Bezier curves with a dash pattern: slow to rasterise (timeout test)."""
    parts = ["0.3 w [1 1] 0 d 1 J"]
    for i in range(40000):
        x = (i * 37) % 600
        y = (i * 91) % 780
        parts.append(f"{x} {y} m {x + 300} {y + 400} {x - 250} {y + 500} {(x * 7) % 612} {(y * 3) % 792} c S")
    pdf = Pdf()
    pdf.page(612, 792, "\n".join(parts).encode())
    return pdf.build()


def main() -> None:
    def w(name: str, data: bytes) -> None:
        (OUT / name).write_bytes(data)
        print(f"{name}: {len(data)} bytes")

    w("text.pdf", plain(3).build())

    pdf = Pdf()
    pdf.page(612, 792, text_content(["Latin text page", "Hello"]))
    x = jpeg_xobject(pdf, arabic_image())
    pdf.page(600, 800, b"q 600 0 0 800 0 0 cm /Im0 Do Q", resources=f"/XObject << /Im0 {x} 0 R >>")
    w("arabic.pdf", pdf.build())

    pdf = Pdf()
    for i in range(3):
        scan_page(pdf, 1200, 1600, f"scan {i + 1}", i)
    w("scan.pdf", pdf.build())

    pdf = Pdf()
    pdf.page(612, 792, text_content(["portrait letter"]))
    pdf.page(792, 612, text_content(["landscape"]))
    pdf.page(100, 1000, text_content(["tall strip"], 8))  # aspect 0.1 -> height cap
    pdf.page(420, 595, text_content(["A5-ish"]))
    w("mixed.pdf", pdf.build())

    w("zero_pages.pdf", Pdf().build())

    pdf = Pdf()
    for i in range(50):
        scan_page(pdf, 600, 850, f"page {i + 1}", i, quality=40)
    w("fifty.pdf", pdf.build())

    w("encrypted.pdf", encrypted())
    w("truncated.pdf", plain(3).build()[:300])
    w("js_form.pdf", js_and_form(True))
    w("form_nojs.pdf", js_and_form(False))

    pdf = Pdf()
    pdf.page(14400, 14400, text_content(["huge media box"], 600))
    w("huge_mediabox.pdf", pdf.build())

    w("expensive.pdf", expensive())
    w("not_a_pdf.pdf", b"GIF89a this is not a pdf" * 10)


if __name__ == "__main__":
    sys.exit(main())
