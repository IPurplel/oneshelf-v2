"""Builders for EPUB test fixtures (generated, so no binary blobs are committed)."""

from __future__ import annotations

import zipfile
from io import BytesIO

from PIL import Image

CONTAINER = (
    '<?xml version="1.0"?><container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">'
    '<rootfiles><rootfile full-path="OEBPS/content.opf" media-type="application/oebps-package+xml"/>'
    "</rootfiles></container>"
)


def png() -> bytes:
    buf = BytesIO()
    Image.new("RGB", (30, 30), (80, 110, 100)).save(buf, "PNG")
    return buf.getvalue()


def epub(
    chapters: dict[str, str],
    *,
    rtl: bool = False,
    language: str = "en",
    ncx: bool = False,
    extra: dict[str, bytes] | None = None,
    container: str | None = CONTAINER,
    title: str = "Fixture Book",
    items: str = "",
) -> bytes:
    """``chapters``: file name -> body HTML. Chapter files get the XHTML wrapper; nav/NCX list them all."""
    names = list(chapters)
    manifest = "".join(
        f'<item id="c{i}" href="{n}" media-type="application/xhtml+xml"/>' for i, n in enumerate(names)
    )
    spine = "".join(f'<itemref idref="c{i}"/>' for i in range(len(names)))
    ppd = ' page-progression-direction="rtl"' if rtl else ""
    nav_item = (
        '<item id="ncx" href="toc.ncx" media-type="application/x-dtbncx+xml"/>'
        if ncx
        else '<item id="nav" href="nav.xhtml" media-type="application/xhtml+xml" properties="nav"/>'
    )
    opf = (
        '<?xml version="1.0" encoding="utf-8"?><package xmlns="http://www.idpf.org/2007/opf" version="3.0" '
        'unique-identifier="uid"><metadata xmlns:dc="http://purl.org/dc/elements/1.1/">'
        f'<dc:identifier id="uid">urn:x</dc:identifier><dc:title>{title}</dc:title>'
        f"<dc:language>{language}</dc:language></metadata><manifest>{nav_item}{manifest}"
        '<item id="pic" href="images/pic.png" media-type="image/png"/>'
        f'<item id="secret" href="images/hidden.png" media-type="image/png"/>{items}</manifest>'
        f"<spine{ppd}{' toc="ncx"' if ncx else ''}>{spine}</spine></package>"
    )
    if ncx:
        points = "".join(
            f'<navPoint id="n{i}"><navLabel><text>Part {i + 1}</text></navLabel><content src="{n}#top"/></navPoint>'
            for i, n in enumerate(names)
        )
        nav_doc = (
            '<?xml version="1.0"?><ncx xmlns="http://www.daisy.org/z3986/2005/ncx/" version="2005-1">'
            f"<navMap>{points}</navMap></ncx>"
        )
        nav_name = "OEBPS/toc.ncx"
    else:
        lis = "".join(f'<li><a href="{n}">Part {i + 1}</a></li>' for i, n in enumerate(names))
        nested = f'<li><a href="{names[0]}#sec">Section</a></li>'
        nav_doc = (
            '<?xml version="1.0"?><html xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops">'
            f'<head><title>Contents</title></head><body><nav epub:type="toc"><ol>{lis[:-5]}<ol>{nested}</ol></li></ol></nav>'
            "</body></html>"
        )
        nav_name = "OEBPS/nav.xhtml"
    buf = BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as z:
        z.writestr(zipfile.ZipInfo("mimetype"), "application/epub+zip", compress_type=zipfile.ZIP_STORED)
        if container is not None:
            z.writestr("META-INF/container.xml", container)
        z.writestr("OEBPS/content.opf", opf)
        z.writestr(nav_name, nav_doc)
        for n, body in chapters.items():
            z.writestr(
                f"OEBPS/{n}",
                '<?xml version="1.0" encoding="utf-8"?><html xmlns="http://www.w3.org/1999/xhtml">'
                f"<head><title>t</title><style>p{{color:red}}</style></head><body>{body}</body></html>",
            )
        z.writestr("OEBPS/images/pic.png", png())
        for name, data in (extra or {}).items():
            z.writestr(name, data)
    return buf.getvalue()


def valid() -> bytes:
    return epub(
        {
            "ch1.xhtml": '<h1 id="top">One</h1><p>Hello <a href="ch2.xhtml#x">next</a> and '
            '<a href="#sec">here</a> <img src="images/pic.png" alt="pic"/></p><h2 id="sec">Sec</h2>',
            "ch2.xhtml": '<h1 id="x">Two</h1><p>World</p>',
            "ch3.xhtml": "<p>Three</p>",
        }
    )


HOSTILE_BODY = (
    '<p onclick="alert(1)">hi</p><script>alert(2)</script>'
    '<a href="javascript:alert(3)">js</a><a href="https://example.org/x?y=1">ext</a>'
    '<form action="/x"><input name="a"/></form><iframe src="https://evil.test/"></iframe>'
    '<p style="background:url(//evil.test/p.png)">styled</p>'
    '<img src="https://evil.test/p.png" onerror="alert(4)"/><img src="images/hidden-not-in-manifest.png"/>'
    '<svg><script>alert(5)</script></svg><object data="x"></object><embed src="x"/>'
    '<img src="images/pic.png" alt="ok"/>'
)


def hostile() -> bytes:
    return epub({"ch1.xhtml": HOSTILE_BODY})


def bomb() -> bytes:
    """One 40 MB entry of zeros (ratio far above 100)."""
    return epub({"ch1.xhtml": "<p>x</p>"}, extra={"OEBPS/big.bin": b"\0" * (40 * 2**20)})


def too_many_entries(n: int) -> bytes:
    return epub({"ch1.xhtml": "<p>x</p>"}, extra={f"OEBPS/f{i}.txt": b"x" for i in range(n)})


def traversal() -> bytes:
    return epub({"ch1.xhtml": "<p>x</p>"}, extra={"../evil.txt": b"x"})


def no_container() -> bytes:
    return epub({"ch1.xhtml": "<p>x</p>"}, container=None)
