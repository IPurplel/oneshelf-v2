from __future__ import annotations

import zipfile
from pathlib import Path

import pytest
from defusedxml import ElementTree as ET  # type: ignore[import-untyped]

from oneshelf.sources.base import SourceError
from oneshelf.sources.openiti.epub import markdown_to_epub

FX = Path(__file__).resolve().parents[2] / "fixtures" / "sources" / "openiti"
HEADER = "######OpenITI#\n\n#META# 020.BookTITLE :: x\n\n#META#Header#End#\n\n"


def build(tmp_path: Path, text: str) -> zipfile.ZipFile:
    src = tmp_path / "t.md"
    src.write_text(text, encoding="utf-8")
    dest = tmp_path / "o.epub"
    markdown_to_epub(src, dest, title="عنوان", author="مؤلف", identifier="x.y-ara1")
    return zipfile.ZipFile(dest)


def test_epub_structure(tmp_path: Path) -> None:
    src = FX / "MajlisFiFadlYawmCarafa.mARkdown"
    dest = tmp_path / "o.epub"
    markdown_to_epub(src, dest, title="مجلس في فضل يوم عرفة", author="الوراق", identifier="m-ara1")
    z = zipfile.ZipFile(dest)
    first = z.infolist()[0]
    assert first.filename == "mimetype" and first.compress_type == zipfile.ZIP_STORED
    assert z.read("mimetype") == b"application/epub+zip"
    assert z.testzip() is None
    cont = ET.fromstring(z.read("META-INF/container.xml"))
    rf = next(e for e in cont.iter() if e.tag.endswith("rootfile"))
    opf_path = rf.get("full-path")
    assert opf_path is not None
    opf = z.read(opf_path).decode()
    root = ET.fromstring(opf)  # well formed
    assert 'page-progression-direction="rtl"' in opf
    assert "<dc:language>ar</dc:language>" in opf
    assert "مجلس في فضل يوم عرفة" in opf
    names = z.namelist()
    nav = z.read("OEBPS/nav.xhtml").decode()
    ET.fromstring(nav)
    assert 'epub:type="toc"' in nav and 'properties="nav"' in opf
    spine = [n for n in names if n.startswith("OEBPS/s") and n.endswith(".xhtml")]
    assert len(spine) >= 1
    for n in names:
        if n.endswith(".xhtml"):
            doc = z.read(n).decode()
            ET.fromstring(doc)
            assert 'dir="rtl"' in doc and 'lang="ar"' in doc
    assert root is not None


def test_markup_stripped_and_header_dropped(tmp_path: Path) -> None:
    z = build(tmp_path, (FX / "MajlisFiFadlYawmCarafa.mARkdown").read_text(encoding="utf-8"))
    body = "".join(z.read(n).decode() for n in z.namelist() if n.startswith("OEBPS/s"))
    for junk in ("#META#", "PageV", "~~", "######OpenITI#", " ms1 ", "### |"):
        assert junk not in body
    assert "صوم يوم عرفة يعدل سنة" in body  # a '# ' paragraph with its '~~' continuation lines joined
    assert "<p>" in body and "<h2" in body


def test_script_in_text_is_escaped(tmp_path: Path) -> None:
    z = build(
        tmp_path, HEADER + "### | <script>alert(1)</script> & co\n# a <script>alert(2)</script> b & c\n"
    )
    body = "".join(z.read(n).decode() for n in z.namelist() if n.endswith(".xhtml"))
    assert "<script" not in body
    assert "&lt;script&gt;alert(2)&lt;/script&gt;" in body and "&amp; c" in body
    ET.fromstring(z.read("OEBPS/nav.xhtml"))


def test_text_without_section_headings_is_one_section(tmp_path: Path) -> None:
    z = build(tmp_path, HEADER + "# % بيت أول % شطر ثان % PageV01P001\n# سطر آخر ms01 تابع\n")
    spine = [n for n in z.namelist() if n.startswith("OEBPS/s")]
    assert len(spine) == 1
    body = z.read(spine[0]).decode()
    assert "بيت أول" in body and "شطر ثان" in body and "%" not in body and "ms01" not in body


def test_many_sections_become_bounded_spine(tmp_path: Path) -> None:
    text = HEADER + "".join(f"### | {i}\n# {'نص ' * 30}\n" for i in range(500))
    z = build(tmp_path, text)
    spine = [n for n in z.namelist() if n.startswith("OEBPS/s") and n.endswith(".xhtml")]
    assert 1 <= len(spine) < 500  # small sections are coalesced
    nav = z.read("OEBPS/nav.xhtml").decode()
    assert nav.count("<a ") == 500  # every heading stays in the contents


@pytest.mark.parametrize("text", ["", "<html>x</html>", "plain text\n", "\x00\x01binary"])
def test_not_markdown_is_refused(tmp_path: Path, text: str) -> None:
    src = tmp_path / "t.md"
    src.write_bytes(text.encode())
    with pytest.raises(SourceError) as e:
        markdown_to_epub(src, tmp_path / "o.epub", title="t", author=None, identifier="i")
    assert e.value.code == "unavailable"
    assert not (tmp_path / "o.epub").exists()
