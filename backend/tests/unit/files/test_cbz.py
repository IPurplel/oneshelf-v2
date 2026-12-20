from __future__ import annotations

import hashlib
import zipfile
from io import BytesIO
from pathlib import Path

import pytest
from PIL import Image

from oneshelf.files import cbz
from oneshelf.files.types import CbzInvalid
from oneshelf.settings import defaults


def jpeg(colour: int = 0, size: int = 8) -> bytes:
    buf = BytesIO()
    Image.new("RGB", (size, size), (colour, 0, 0)).save(buf, "JPEG")
    return buf.getvalue()


def png() -> bytes:
    buf = BytesIO()
    Image.new("RGB", (4, 4)).save(buf, "PNG")
    return buf.getvalue()


def make_zip(
    path: Path, entries: list[tuple[str | zipfile.ZipInfo, bytes]], *, deflate: bool = False
) -> Path:
    comp = zipfile.ZIP_DEFLATED if deflate else zipfile.ZIP_STORED
    with zipfile.ZipFile(path, "w", comp) as z:
        for name, data in entries:
            if isinstance(name, zipfile.ZipInfo):
                name.compress_type = comp
            z.writestr(name, data)
    return path


def info_with(name: str, **attrs: int) -> zipfile.ZipInfo:
    zi = zipfile.ZipInfo(name)
    for k, v in attrs.items():
        setattr(zi, k, v)
    return zi


# ---- refusals (Review Focus 3; one case per refusal in plan 4.3) ------------------------------------
def _bad_magic(p: Path) -> None:
    p.write_bytes(b"this is not a zip file at all")


def _truncated(p: Path) -> None:
    p.write_bytes((p.parent / "ok.cbz").read_bytes()[:40])


def _too_many_entries(p: Path) -> None:
    make_zip(p, [(f"{i:04d}.jpg", jpeg()) for i in range(defaults.CBZ_MAX_ENTRIES + 1)])


def _too_many_pages(p: Path) -> None:
    make_zip(p, [(f"{i:04d}.jpg", b"x") for i in range(defaults.CBZ_MAX_PAGES + 1)])


def _traversal(p: Path) -> None:
    make_zip(p, [("../evil.jpg", jpeg()), ("1.jpg", jpeg())])


def _absolute(p: Path) -> None:
    make_zip(p, [("/etc/evil.jpg", jpeg()), ("1.jpg", jpeg())])


def _backslash(p: Path) -> None:
    make_zip(p, [("a\\..\\b.jpg", jpeg()), ("1.jpg", jpeg())])


def _symlink(p: Path) -> None:
    link = info_with("2.jpg", external_attr=0o120777 << 16, create_system=3)
    make_zip(p, [("1.jpg", jpeg()), (link, b"/etc/passwd")])


def _encrypted(p: Path) -> None:
    make_zip(p, [("1.jpg", jpeg()), ("2.jpg", jpeg())])
    raw = bytearray(p.read_bytes())
    second = raw.rfind(b"PK\x01\x02")  # the central-directory header of the last entry
    raw[second + 8] |= 0x1  # general-purpose flag bit 0: encrypted
    p.write_bytes(bytes(raw))


def _nested(p: Path) -> None:
    make_zip(p, [("1.jpg", jpeg()), ("inner.zip", b"PK\x03\x04")])


def _nested_rar(p: Path) -> None:
    make_zip(p, [("1.jpg", jpeg()), ("more/inner.RAR", b"Rar!")])


def _bomb(p: Path) -> None:
    make_zip(p, [("1.jpg", jpeg()), ("2.jpg", b"\x00" * (2 * 1024 * 1024))], deflate=True)


def _no_images(p: Path) -> None:
    make_zip(p, [("readme.txt", b"hello"), ("ComicInfo.xml", b"<ComicInfo/>")])


def _html_and_svg_are_not_pages(p: Path) -> None:
    make_zip(p, [("1.html", b"<html></html>"), ("2.svg", b"<svg/>")])


def _duplicate_names(p: Path) -> None:
    with zipfile.ZipFile(p, "w", zipfile.ZIP_STORED) as z:
        z.writestr("1.jpg", jpeg(1))
        with pytest.warns(UserWarning):
            z.writestr("1.jpg", jpeg(2))


def _over_total_cap(p: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(defaults, "CBZ_MAX_BYTES", 600)
    make_zip(p, [("1.jpg", jpeg(size=64)), ("2.jpg", jpeg(size=64)), ("3.jpg", jpeg(size=64))])


REFUSALS = {
    "bad_magic": (_bad_magic, "bad_magic"),
    "truncated": (_truncated, "bad_zip"),
    "too_many_entries": (_too_many_entries, "too_many_entries"),
    "too_many_pages": (_too_many_pages, "too_many_pages"),
    "traversal": (_traversal, "unsafe_name"),
    "absolute": (_absolute, "unsafe_name"),
    "backslash": (_backslash, "unsafe_name"),
    "symlink": (_symlink, "symlink"),
    "encrypted": (_encrypted, "encrypted"),
    "nested_zip": (_nested, "nested_archive"),
    "nested_rar": (_nested_rar, "nested_archive"),
    "bomb": (_bomb, "ratio"),
    "no_images": (_no_images, "no_images"),
    "html_svg": (_html_and_svg_are_not_pages, "no_images"),
    "duplicate_names": (_duplicate_names, "duplicate_name"),
}


@pytest.mark.parametrize("case", sorted(REFUSALS))
def test_inspect_cbz_refuses(case: str, tmp_path: Path) -> None:
    make_zip(tmp_path / "ok.cbz", [("1.jpg", jpeg())])
    build, reason = REFUSALS[case]
    path = tmp_path / "hostile.cbz"
    build(path)
    with pytest.raises(CbzInvalid) as e:
        cbz.inspect_cbz(path)
    assert e.value.reason == reason


def test_inspect_cbz_refuses_too_many_images(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(defaults, "CBZ_MAX_PAGES", 3)
    path = make_zip(tmp_path / "a.cbz", [(f"{i}.jpg", jpeg()) for i in range(4)] + [("n.txt", b"x")])
    with pytest.raises(CbzInvalid) as e:
        cbz.inspect_cbz(path)
    assert e.value.reason == "too_many_pages"


def test_inspect_cbz_refuses_an_archive_over_the_byte_cap(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "big.cbz"
    _over_total_cap(path, monkeypatch)
    with pytest.raises(CbzInvalid) as e:
        cbz.inspect_cbz(path)
    assert e.value.reason == "too_large"


def test_inspect_cbz_accepts_a_poor_ratio_on_small_entries(tmp_path: Path) -> None:
    path = make_zip(
        tmp_path / "a.cbz",
        [("1.jpg", jpeg()), ("ComicInfo.xml", b"<ComicInfo>" + b" " * 8000 + b"</ComicInfo>")],
        deflate=True,
    )
    assert cbz.inspect_cbz(path).page_names == ("1.jpg",)


# ---- natural order ----------------------------------------------------------------------------------
def test_pages_are_in_natural_order_with_folders_flattened(tmp_path: Path) -> None:
    names = ["b/2.jpg", "a/10.jpg", "a/9.jpg", "page10.png", "page2.PNG", "page1.webp", "x.gif", "notes.txt"]
    path = make_zip(tmp_path / "n.cbz", [(n, jpeg()) for n in names])
    got = cbz.inspect_cbz(path).page_names
    assert got == ("a/9.jpg", "a/10.jpg", "b/2.jpg", "page1.webp", "page2.PNG", "page10.png", "x.gif")


def test_directory_entries_are_ignored(tmp_path: Path) -> None:
    path = make_zip(tmp_path / "d.cbz", [("sub/", b""), ("sub/1.jpg", jpeg())])
    assert cbz.inspect_cbz(path).page_names == ("sub/1.jpg",)


# ---- writer -----------------------------------------------------------------------------------------
def test_write_then_inspect_round_trip(tmp_path: Path) -> None:
    pages = []
    for i, data in enumerate([jpeg(10), png(), jpeg(30)]):
        p = tmp_path / f"scratch-{i}.part"  # the extension is not trusted; the type is sniffed
        p.write_bytes(data)
        pages.append(p)
    info = cbz.ComicInfo(
        title="Chapter 12",
        series="كتاب",
        number="12",
        volume="3",
        language_iso="ar",
        web="https://x.test/c",
        manga_rtl=True,
    )
    dest = tmp_path / "out.cbz"
    staged = cbz.write_cbz(dest, pages, info=info)
    assert staged.path == dest and staged.format == "cbz" and staged.page_count == 3
    assert staged.page_names == ("0001.jpg", "0002.png", "0003.jpg")
    assert staged.size_bytes == dest.stat().st_size
    assert staged.sha256 == hashlib.sha256(dest.read_bytes()).hexdigest()
    with zipfile.ZipFile(dest) as z:
        assert z.namelist()[0] == "ComicInfo.xml"
        assert all(i.compress_type == zipfile.ZIP_STORED for i in z.infolist())
        assert z.read("0002.png") == png()
    got = cbz.inspect_cbz(dest)
    assert got.page_names == staged.page_names
    assert got.comic_info == info


def test_write_without_info_has_no_comic_info(tmp_path: Path) -> None:
    p = tmp_path / "1.bin"
    p.write_bytes(jpeg())
    staged = cbz.write_cbz(tmp_path / "o.cbz", [p], info=None)
    assert cbz.inspect_cbz(staged.path).comic_info is None


def test_write_refuses_a_page_that_is_not_an_image(tmp_path: Path) -> None:
    p = tmp_path / "1.bin"
    p.write_bytes(b"<html>")
    with pytest.raises(CbzInvalid) as e:
        cbz.write_cbz(tmp_path / "o.cbz", [p], info=None)
    assert e.value.reason == "bad_page"
    assert not (tmp_path / "o.cbz").exists()


def test_write_refuses_no_pages(tmp_path: Path) -> None:
    with pytest.raises(CbzInvalid):
        cbz.write_cbz(tmp_path / "o.cbz", [], info=None)


# ---- read_member / comic info -----------------------------------------------------------------------
def test_read_member_caps_size(tmp_path: Path) -> None:
    path = make_zip(tmp_path / "m.cbz", [("1.jpg", b"a" * 100)])
    with zipfile.ZipFile(path) as z:
        assert cbz.read_member(z, "1.jpg", max_bytes=100) == b"a" * 100
        with pytest.raises(CbzInvalid) as e:
            cbz.read_member(z, "1.jpg", max_bytes=99)
        assert e.value.reason == "member_too_large"
        with pytest.raises(CbzInvalid) as e2:
            cbz.read_member(z, "2.jpg", max_bytes=100)
        assert e2.value.reason == "missing_member"


def test_comic_info_manga_values() -> None:
    def parse(manga: str) -> bool | None:
        xml = f"<ComicInfo><Manga>{manga}</Manga></ComicInfo>".encode()
        got = cbz.parse_comic_info(xml)
        return None if got is None else got.manga_rtl

    assert parse("YesAndRightToLeft") is True
    assert parse("No") is False
    assert parse("Yes") is None and parse("Unknown") is None


def test_comic_info_refuses_entity_expansion_and_garbage() -> None:
    bomb = b'<!DOCTYPE x [<!ENTITY a "aaaa"><!ENTITY b "&a;&a;&a;&a;">]><ComicInfo><Title>&b;</Title></ComicInfo>'
    assert cbz.parse_comic_info(bomb) is None
    assert cbz.parse_comic_info(b"not xml") is None


def test_a_broken_comic_info_does_not_block_inspection(tmp_path: Path) -> None:
    path = make_zip(tmp_path / "c.cbz", [("ComicInfo.xml", b"<broken"), ("1.jpg", jpeg())])
    got = cbz.inspect_cbz(path)
    assert got.comic_info is None and got.page_names == ("1.jpg",)


def test_comic_info_xml_escapes_text() -> None:
    xml = cbz.comic_info_xml(cbz.ComicInfo(title="<b>&</b>"))
    parsed = cbz.parse_comic_info(xml)
    assert parsed is not None and parsed.title == "<b>&</b>"
