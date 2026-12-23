from __future__ import annotations

import random
import zipfile
import zlib
from pathlib import Path

import pytest

from oneshelf.core.svg_raster import SvgError
from oneshelf.reader import epub as epub_mod
from oneshelf.reader.books import BookInvalid, validate_book
from oneshelf.reader.epub import EpubStore, ResourceNotFound
from oneshelf.settings import defaults
from tests.fixtures.epub import build
from tests.unit.reader.conftest import Rig


def store_book(rig: Rig, data: bytes, uid: str = "u1") -> EpubStore:
    src = rig.tmp / f"{uid}.epub"
    src.write_bytes(data)
    validate_book(src, "epub")
    rig.caches.books.put_file(f"book:{uid}", src, "application/epub+zip")
    return EpubStore(rig.caches)


def test_manifest_toc_direction(rig: Rig) -> None:
    store = store_book(rig, build.valid())
    man = store.manifest("u1")
    assert man["title"] == "Fixture Book" and man["language"] == "en" and man["direction"] == "ltr"
    assert [s["path"] for s in man["spine"]] == ["OEBPS/ch1.xhtml", "OEBPS/ch2.xhtml", "OEBPS/ch3.xhtml"]
    labels = [(t["label"], t["spine_index"], t["depth"], t["fragment"]) for t in man["toc"]]
    assert ("Part 1", 0, 0, None) in labels and ("Part 3", 2, 0, None) in labels
    assert ("Section", 0, 1, "sec") in labels
    assert "OEBPS/images/pic.png" in man["resources"]


def test_ncx_toc_and_rtl(rig: Rig) -> None:
    data = build.epub({"a.xhtml": "<p>a</p>", "b.xhtml": "<p>b</p>"}, rtl=True, language="ar", ncx=True)
    man = store_book(rig, data).manifest("u1")
    assert man["direction"] == "rtl" and man["language"] == "ar"
    assert [(t["label"], t["spine_index"], t["fragment"]) for t in man["toc"]] == [
        ("Part 1", 0, "top"),
        ("Part 2", 1, "top"),
    ]
    html, _ = EpubStore(rig.caches).spine("u1", 0)
    assert html.data is not None and b'dir="rtl"' in html.data and b'lang="ar"' in html.data


def test_spine_rewrites_links_and_images(rig: Rig) -> None:
    store = store_book(rig, build.valid())
    cf, src = store.spine("u1", 0)
    text = (cf.data or b"").decode()
    assert src == "miss" and text.startswith("<!doctype html><html lang=")
    assert 'href="#os:1:x"' in text and 'href="#os:0:sec"' in text
    assert 'src="/api/reader/units/u1/book/res/OEBPS/images/pic.png"' in text
    assert "<style" not in text and "<title" not in text
    assert cf.media_type == "text/html; charset=utf-8"
    assert store.spine("u1", 0)[1] == "ram"


def test_hostile_book_leaves_nothing_executable(rig: Rig) -> None:
    store = store_book(rig, build.hostile())
    text = (store.spine("u1", 0)[0].data or b"").decode().lower()
    for bad in (
        "<script",
        "onclick",
        "onerror",
        "javascript:",
        "<form",
        "<input",
        "<iframe",
        "style=",
        "<svg",
        "<object",
        "<embed",
        "evil.test",
    ):
        assert bad not in text, bad
    assert "hidden-not-in-manifest" not in text
    assert (
        'data-href="https://example.org/x?y=1"' in text
        and "href=" not in text.split("data-href")[1].split(">")[0]
    )
    assert text.count("<img") == 1  # only the manifest image survives


def test_sanitizer_runs_once_per_spine_item(rig: Rig, monkeypatch: pytest.MonkeyPatch) -> None:
    store = store_book(rig, build.valid())
    calls: list[int] = []
    real = epub_mod.sanitize_xhtml

    def spy(*a: object, **k: object) -> str:
        calls.append(1)
        return real(*a, **k)  # type: ignore[arg-type]

    monkeypatch.setattr(epub_mod, "sanitize_xhtml", spy)
    for _ in range(5):
        store.spine("u1", 0)
        store.spine("u1", 1)
    assert len(calls) == 2


def test_resource_only_if_in_manifest(rig: Rig) -> None:
    store = store_book(rig, build.valid())
    cf, src = store.resource("u1", "OEBPS/images/pic.png")
    assert cf.media_type == "image/png" and src == "miss"
    assert store.resource("u1", "OEBPS/images/pic.png")[1] == "ram"
    for bad in ("OEBPS/ch1.xhtml", "../x", "META-INF/container.xml", "OEBPS/images/nope.png"):
        with pytest.raises(ResourceNotFound):
            store.resource("u1", bad)


def test_spine_index_out_of_range(rig: Rig) -> None:
    store = store_book(rig, build.valid())
    with pytest.raises(ResourceNotFound):
        store.spine("u1", 9)


@pytest.mark.parametrize(
    "data",
    [
        build.bomb(),
        build.too_many_entries(defaults.EPUB_MAX_ENTRIES + 5),
        build.traversal(),
        build.no_container(),
        b"PK\x03\x04junk",
        b"not a zip",
    ],
    ids=["bomb", "too-many-entries", "dotdot", "no-container", "bad-zip", "bad-magic"],
)
def test_invalid_books_rejected(tmp_path: Path, data: bytes) -> None:
    p = tmp_path / "b.epub"
    p.write_bytes(data)
    with pytest.raises(BookInvalid):
        validate_book(p, "epub")


def test_pdf_magic(tmp_path: Path) -> None:
    p = tmp_path / "b.pdf"
    p.write_bytes(b"%PDF-1.4 x")
    assert validate_book(p, "pdf") == "application/pdf"
    p.write_bytes(b"<html>")
    with pytest.raises(BookInvalid):
        validate_book(p, "pdf")


def test_open_zip_handles_are_bounded(rig: Rig) -> None:
    store = EpubStore(rig.caches)
    for i in range(defaults.EPUB_OPEN_HANDLES + 3):
        store_book(rig, build.epub({"a.xhtml": f"<p>{i}</p>"}), uid=f"b{i}")
        store.manifest(f"b{i}")
    assert len(store._zips) <= defaults.EPUB_OPEN_HANDLES  # type: ignore[attr-defined]
    store.close()


@pytest.mark.parametrize(
    ("head", "body"),
    [
        ("<title/>", "<p>TEXT</p>"),
        ('<script type="text/javascript" src="a.js"/>', "<p>TEXT</p>"),
        ("<style/>", "<p>TEXT</p>"),
        ("", '<div><svg xmlns="http://www.w3.org/2000/svg"><path d="M0"/></svg></div><p>TEXT</p>'),
        ("", '<p><iframe src="x"/></p><p>TEXT</p>'),
        ("", '<p><a id="a>b/"/><textarea />TEXT</p>'),
    ],
)
def test_self_closed_xhtml_tags_do_not_swallow_the_chapter(head: str, body: str) -> None:
    out = _sanitize(
        f'<?xml version="1.0"?><html xmlns="http://www.w3.org/1999/xhtml"><head>{head}</head>'
        f"<body>{body}</body></html>"
    )
    assert "TEXT" in out


@pytest.mark.parametrize(
    "raw",
    [
        '<p>a</p><script>var s = "<script/>";alert(1)</script><p>b</p>',
        '<p>a</p><!-- <script/> --><p>b</p><style>x{content:"<style/>"}</style>',
        "<p>a</p><script/><script>alert(1)</script><p onclick='x()'>b</p>",
        '<p title="<iframe/>">a</p><iframe src="javascript:alert(1)">alert(1)</iframe><p>b</p>',
    ],
)
def test_expanding_self_closed_tags_does_not_weaken_the_sanitiser(raw: str) -> None:
    out = _sanitize(raw)
    body = out.split("<body>", 1)[1]
    assert "<script" not in body and "onclick" not in body
    assert "alert" not in body and "javascript:" not in body
    assert ">a</p>" in body and ">b</p>" in body


def _sanitize(raw: str) -> str:
    return epub_mod.sanitize_xhtml(
        raw,
        unit_id="u",
        index=0,
        item_dir="",
        lang="ar",
        direction="rtl",
        resources={},
        spine_index={},
    )


@pytest.mark.parametrize("error", [zlib.error("bad"), zipfile.BadZipFile("crc"), RuntimeError("encrypted")])
def test_a_corrupt_member_is_book_invalid(error: Exception) -> None:
    class Broken:
        def getinfo(self, name: str) -> zipfile.ZipInfo:
            return zipfile.ZipInfo(name)

        def read(self, info: zipfile.ZipInfo) -> bytes:
            raise error

    with pytest.raises(BookInvalid):
        epub_mod._read(Broken(), "chapter.xhtml")  # type: ignore[arg-type]


SVG = b'<?xml version="1.0"?><svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 20 30"><path d="M0 0h20v30z"/></svg>'
EVIL_SVG = b'<svg xmlns="http://www.w3.org/2000/svg"><image href="/etc/passwd"/></svg>'


def _svg_book(body: str, **files: bytes) -> bytes:
    items = "".join(f'<item id="{n}" href="images/{n}.svg" media-type="image/svg+xml"/>' for n in files)
    extra = {f"OEBPS/images/{n}.svg": data for n, data in files.items()}
    return build.epub({"a.xhtml": body}, items=items, extra=extra)


def test_an_svg_image_is_served_as_png(rig: Rig) -> None:
    store = store_book(rig, _svg_book('<img src="images/title.svg" alt="t"/>', title=SVG))
    text = (store.spine("u1", 0)[0].data or b"").decode()
    assert 'src="/api/reader/units/u1/book/res/OEBPS/images/title.svg"' in text
    cf, src = store.resource("u1", "OEBPS/images/title.svg")
    assert cf.media_type == "image/png" and src == "miss" and (cf.data or b"").startswith(b"\x89PNG")
    assert store.resource("u1", "OEBPS/images/title.svg")[1] == "ram"


@pytest.mark.parametrize("attr", ["xlink:href", "href"])
def test_an_svg_wrapper_around_one_image_shows_the_image(rig: Rig, attr: str) -> None:
    body = (
        '<div><svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" '
        f'viewBox="0 0 30 30"><image width="30" height="30" {attr}="images/pic.png"/></svg></div>'
    )
    text = (store_book(rig, build.epub({"a.xhtml": body})).spine("u1", 0)[0].data or b"").decode()
    assert 'src="/api/reader/units/u1/book/res/OEBPS/images/pic.png"' in text and "<svg" not in text


def test_an_svg_wrapper_cannot_point_outside_the_book(rig: Rig) -> None:
    body = '<svg><image href="https://evil.test/p.png"/></svg><p>TEXT</p>'
    text = (store_book(rig, build.epub({"a.xhtml": body})).spine("u1", 0)[0].data or b"").decode()
    assert "evil.test" not in text and "<img" not in text and "TEXT" in text


@pytest.mark.parametrize(
    "data",
    [EVIL_SVG, SVG + b"<!--" + random.Random(1).randbytes(defaults.SVG_MAX_BYTES).hex().encode() + b"-->"],
    ids=["external-href", "too-large"],
)
def test_an_unsafe_svg_stays_stripped(rig: Rig, data: bytes) -> None:
    store = store_book(rig, _svg_book('<img src="images/bad.svg"/><p>TEXT</p>', bad=data))
    text = (store.spine("u1", 0)[0].data or b"").decode()
    assert "<img" not in text and "TEXT" in text
    with pytest.raises(ResourceNotFound):
        store.resource("u1", "OEBPS/images/bad.svg")


def test_an_svg_that_fails_to_render_is_not_served(rig: Rig, monkeypatch: pytest.MonkeyPatch) -> None:
    def fail(data: bytes, *, width: int) -> bytes:
        raise SvgError("boom")

    monkeypatch.setattr(epub_mod, "rasterize_svg", fail)
    store = store_book(rig, _svg_book('<img src="images/title.svg"/>', title=SVG))
    with pytest.raises(ResourceNotFound):
        store.resource("u1", "OEBPS/images/title.svg")


@pytest.mark.parametrize("use", ["manifest", "spine", "resource"])
def test_a_zip_closed_by_another_thread_is_opened_again(
    rig: Rig, monkeypatch: pytest.MonkeyPatch, use: str
) -> None:
    store = store_book(rig, build.valid())
    if use != "manifest":
        store.manifest("u1")
    real, first = store._zip, [True]  # noqa: SLF001

    def racing(unit_id: str, local: object = None) -> zipfile.ZipFile:
        z = real(unit_id)
        if first[0]:  # four other books were opened right after our lookup
            first[0] = False
            store.close()
        return z

    monkeypatch.setattr(store, "_zip", racing)
    if use == "manifest":
        assert store.manifest("u1")["spine"]
    elif use == "spine":
        assert store.spine("u1", 0)[0].data
    else:
        assert store.resource("u1", "OEBPS/images/pic.png")[0].data


def test_forget_drops_everything_made_from_the_old_file(rig: Rig) -> None:
    store = store_book(rig, build.valid())
    store.spine("u1", 0)
    store.resource("u1", "OEBPS/images/pic.png")
    store_book(rig, build.epub({"new.xhtml": "<p>second edition</p>"}))
    store.forget("u1")
    assert [s["path"] for s in store.manifest("u1")["spine"]] == ["OEBPS/new.xhtml"]
    assert b"second edition" in (store.spine("u1", 0)[0].data or b"")
    assert store.resource("u1", "OEBPS/images/pic.png")[1] == "miss"  # not the old edition's picture
