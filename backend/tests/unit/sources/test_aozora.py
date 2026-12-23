from __future__ import annotations

import io
import sqlite3
import zipfile
from contextlib import closing
from pathlib import Path

import pytest

from oneshelf.reader.epub import parse_book, sanitize_xhtml
from oneshelf.settings import defaults
from oneshelf.sources.aozora import AozoraAdapter
from oneshelf.sources.aozora.text import parse_work
from oneshelf.sources.base import FileRef, Priority, SourceError, Ticket
from oneshelf.sources.governor import check_caps
from tests.fakes.source_http import FakeResponse, FakeSourceHttp

FX = Path(__file__).resolve().parents[2] / "fixtures" / "sources" / "aozora"
ORIGIN = "https://www.aozora.gr.jp"
LIST = f"{ORIGIN}/index_pages/list_person_all_extended_utf8.zip"
MIKAN = f"{ORIGIN}/cards/000879/files/43017_17431.html"
NEKO = f"{ORIGIN}/cards/000148/files/789_14547.html"
I = Ticket(Priority.INTERACTIVE)  # noqa: E741


def routes() -> dict[tuple[str, str], FakeResponse]:
    return {
        ("GET", LIST): FakeResponse.from_file(
            FX / "list_person_all_extended_utf8.zip", media_type="application/zip"
        ),
        ("GET", MIKAN): FakeResponse.from_file(FX / "43017_17431.html", media_type="text/html"),
        ("GET", NEKO): FakeResponse.from_file(FX / "789_14547.html", media_type="text/html"),
    }


def make(
    data_dir: Path | None, extra: dict[tuple[str, str], FakeResponse] | None = None, **kw: object
) -> tuple[AozoraAdapter, FakeSourceHttp]:
    probe = AozoraAdapter()
    http = FakeSourceHttp({**routes(), **(extra or {})}, classes=probe.host_classes)
    return AozoraAdapter(data_dir=data_dir, http=http, **kw), http  # type: ignore[arg-type]


def built(data_dir: Path | None) -> tuple[AozoraAdapter, FakeSourceHttp]:
    ad, http = make(data_dir)
    ad.start_build()
    assert ad.wait_built(10)
    return ad, http


def keys(ad: AozoraAdapter, query: str) -> list[str]:
    return [i.source_key for i in ad.search(query, 1, languages=["ja"]).items]


def test_info_and_host_classes() -> None:
    a = AozoraAdapter()
    assert a.info.id == "aozora" and a.info.book_format == "epub" and a.info.languages == ("ja",)
    assert a.info.capabilities == {"search", "work", "catalog", "book_file", "latest"}
    check_caps("aozora", a.host_classes)


def test_search_before_build_raises_catalog_building_and_builds(tmp_path: Path) -> None:
    ad, http = make(tmp_path)
    with pytest.raises(SourceError) as e:
        ad.search("蜜柑", 1, languages=["ja"])
    assert e.value.code == "catalog_building"
    assert ad.wait_built(10) and not ad.catalog_building
    assert [(c.url, c.priority) for c in http.calls] == [(LIST, Priority.BACKGROUND)]


def test_only_copyright_free_works_with_their_text_on_the_site_are_indexed(tmp_path: Path) -> None:
    ad, _ = built(tmp_path)
    assert ad.index_count() == 5  # 054333 is in copyright
    assert keys(ad, "食品の混ぜ物") == []


def test_a_translator_in_copyright_excludes_the_work(tmp_path: Path) -> None:
    src = zipfile.ZipFile(FX / "list_person_all_extended_utf8.zip")
    name = src.namelist()[0]
    lines = src.read(name).decode("utf-8-sig").splitlines(keepends=True)
    cols = lines[0].rstrip("\r\n").split(",")
    flag = cols.index('"人物著作権フラグ"')
    out = [lines[0]]
    for line in lines[1:]:
        if "甲子太郎" in line:
            cells = line.split(",")
            cells[flag] = '"あり"'
            line = ",".join(cells)
        out.append(line)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr(name, "".join(out))
    ad, _ = make(tmp_path, {("GET", LIST): FakeResponse(buf.getvalue(), media_type="application/zip")})
    ad.start_build()
    assert ad.wait_built(10)
    assert ad.index_count() == 4


def test_search_by_title_reading_author_and_romaji(tmp_path: Path) -> None:
    ad, http = built(tmp_path)
    n = len(http.calls)
    assert keys(ad, "蜜柑") == ["043017"]
    assert keys(ad, "みかん") == ["043017"]
    assert keys(ad, "ミカン") == ["043017"]  # katakana and hiragana are one
    assert set(keys(ad, "夏目漱石")) == {"000752", "000789"}
    assert set(keys(ad, "なつめ そうせき")) == {"000752", "000789"}
    assert set(keys(ad, "Akutagawa")) == {"000092", "043017"}
    assert set(keys(ad, "芥川龍之介")) == {"000092", "043017"}  # the catalogue writes 竜
    assert keys(ad, "漱石 猫") == ["000789"]
    assert keys(ad, "zzz") == [] and keys(ad, "  ") == [] and keys(ad, "100% _") == []
    assert ad.search("蜜柑", 1, languages=["ar"]).items == ()
    assert len(http.calls) == n
    item = ad.search("蜜柑", 1, languages=["ja"]).items[0]
    assert (item.title, item.creator, item.languages) == ("蜜柑", "芥川 竜之介", ("ja",))
    assert item.source_url == f"{ORIGIN}/cards/000879/card43017.html"


def test_search_pages(tmp_path: Path) -> None:
    ad, _ = built(tmp_path)
    ad.page_size = 1
    first = ad.search("漱石", 1, languages=[])
    assert len(first.items) == 1 and first.next_page == 2
    assert ad.search("漱石", 2, languages=[]).next_page is None


def test_resolve_url() -> None:
    a = AozoraAdapter()
    assert a.resolve_url(f"{ORIGIN}/cards/000879/card43017.html") == "043017"
    assert a.resolve_url(MIKAN) == "043017"
    for bad in (
        "http://www.aozora.gr.jp/cards/000879/card43017.html",
        "https://evil.example/cards/000879/card43017.html",
        f"{ORIGIN}:8443/cards/000879/card43017.html",
        f"{ORIGIN}/index_pages/person879.html",
    ):
        assert a.resolve_url(bad) is None


def test_get_work_units_and_book_file_come_from_the_index(tmp_path: Path) -> None:
    ad, http = built(tmp_path)
    n = len(http.calls)
    w = ad.get_work("059898")
    assert w.title == "ウェストミンスター寺院" and w.creator == "アーヴィング ワシントン"
    assert w.languages == ("ja",) and w.original_language is None  # a translation
    assert w.description and "吉田 甲子太郎" in w.description
    mikan = ad.get_work("043017")
    assert mikan.original_language == "ja" and mikan.description and "新字新仮名" in mikan.description
    (unit,) = ad.list_units("043017", "ja").units
    assert unit.availability == "available" and unit.unit_type == "one_shot"
    assert ad.book_file(unit.source_key) == FileRef(url=MIKAN, format="epub")
    assert len(http.calls) == n
    for key in ("999999", "../x", "054333"):
        with pytest.raises(SourceError) as e:
            ad.get_work(key)
        assert e.value.code == "not_found"


def _epub_texts(path: Path) -> dict[str, str]:
    with zipfile.ZipFile(path) as z:
        return {n: z.read(n).decode() for n in z.namelist()}


def test_fetch_book_builds_a_japanese_epub_with_ruby(tmp_path: Path) -> None:
    ad, http = built(tmp_path / "data")
    dest = tmp_path / "b.epub"
    size = ad.fetch_book(FileRef(MIKAN, "epub"), dest, max_bytes=defaults.BOOK_MAX_BYTES, ticket=I)
    assert size == dest.stat().st_size and http.calls[-1].url == MIKAN
    files = _epub_texts(dest)
    body = files["OEBPS/s0001.xhtml"]
    assert 'lang="ja"' in body and 'dir="ltr"' in body
    assert "<ruby>或<rp>（</rp><rt>ある</rt><rp>）</rp></ruby>曇った冬の日暮である。" in body
    assert "底本：「蜘蛛の糸・杜子春」新潮文庫、新潮社" in body and "青空文庫" in body and MIKAN in body
    assert "図書カード" not in body and "XHTML1.1" not in body
    with zipfile.ZipFile(dest) as z:
        assert z.namelist()[0] == "mimetype"
        book = parse_book(z)
    assert book["direction"] == "ltr"
    served = sanitize_xhtml(
        body,
        unit_id="u",
        index=0,
        item_dir="OEBPS",
        lang="ja",
        direction="ltr",
        resources={},
        spine_index={},
    )
    assert "<ruby>" in served and "<rt>ある</rt>" in served


def test_gaiji_headings_notes_and_emphasis(tmp_path: Path) -> None:
    ad, _ = built(tmp_path / "data")
    dest = tmp_path / "b.epub"
    ad.fetch_book(FileRef(NEKO, "epub"), dest, max_bytes=defaults.BOOK_MAX_BYTES, ticket=I)
    files = _epub_texts(dest)
    body = "".join(v for k, v in files.items() if k.startswith("OEBPS/s"))
    gaiji = bytes([0x8F, 0xA0 + 88, 0xA0 + 74]).decode("euc_jis_2004")  # plane 2, row 88, cell 74
    assert f"<ruby>{gaiji}<rp>（</rp><rt>いつ</rt>" in body
    assert "<img" not in body and "gaiji" not in body
    assert "<em>おくび</em>" in body
    assert "<small>［＃「曾呂崎」は底本では「曾兄崎」］</small>" in body
    assert ">一</h4>" in body
    assert "s0001.xhtml#h1" in files["OEBPS/nav.xhtml"]


def test_parse_work_escapes_source_text_and_drops_scripts() -> None:
    blocks = parse_work(
        '<div class="main_text">a &lt;b&gt; &amp;<script>alert(1)</script><br />'
        '<img src="fig1.png" alt="図&quot;" class="illustration" /><br />'
        "<ruby><rb>x</rb><rp>(</rp><rt><i onclick='y'>z</i></rt><rp>)</rp></ruby></div>"
    )
    html = "".join(b.html for b in blocks)
    assert "a &lt;b&gt; &amp;" in html and "alert" not in html and "onclick" not in html
    assert "［図&quot;］" in html and "<ruby>x<rp>（</rp><rt><i>z</i></rt><rp>）</rp></ruby>" in html


def test_a_page_without_the_main_text_is_a_parse_error() -> None:
    with pytest.raises(SourceError) as e:
        parse_work("<html><body>blocked</body></html>")
    assert e.value.code == "parse_error"


def test_utf8_pages_are_decoded_by_their_declaration(tmp_path: Path) -> None:
    page = '<?xml version="1.0" encoding="UTF-8"?><div class="main_text">蜜柑𠮷</div>'.encode()
    ad, _ = make(tmp_path / "data", {("GET", MIKAN): FakeResponse(page, media_type="text/html")})
    ad.start_build()
    assert ad.wait_built(10)
    dest = tmp_path / "b.epub"
    ad.fetch_book(FileRef(MIKAN, "epub"), dest, max_bytes=10**6, ticket=I)
    assert "蜜柑𠮷" in _epub_texts(dest)["OEBPS/s0001.xhtml"]


def test_long_books_split_into_files(tmp_path: Path) -> None:
    line = "あ" * 10_000 + "<br />"
    page = f'<div class="main_text">{line * 20}</div>'.encode("cp932")
    ad, _ = make(tmp_path / "data", {("GET", MIKAN): FakeResponse(page, media_type="text/html")})
    ad.start_build()
    assert ad.wait_built(10)
    dest = tmp_path / "b.epub"
    ad.fetch_book(FileRef(MIKAN, "epub"), dest, max_bytes=10**7, ticket=I)
    assert "OEBPS/s0002.xhtml" in _epub_texts(dest)


def test_fetch_book_refuses_other_urls_and_unlisted_pages(tmp_path: Path) -> None:
    ad, http = built(tmp_path / "data")
    n = len(http.calls)
    dest = tmp_path / "b.epub"
    for url, code in (
        ("https://evil.example/cards/000879/files/43017_17431.html", "forbidden_host"),
        (f"{MIKAN}?x=1", "forbidden_host"),
        (f"{ORIGIN}/cards/001657/files/54333_67472.html", "not_found"),  # in copyright
    ):
        with pytest.raises(SourceError) as e:
            ad.fetch_book(FileRef(url, "epub"), dest, max_bytes=10**6, ticket=I)
        assert e.value.code == code
    assert len(http.calls) == n and not dest.exists()


def test_fetch_book_respects_the_size_cap(tmp_path: Path) -> None:
    ad, _ = built(tmp_path / "data")
    dest = tmp_path / "b.epub"
    with pytest.raises(SourceError) as e:
        ad.fetch_book(FileRef(MIKAN, "epub"), dest, max_bytes=3000, ticket=I)
    assert e.value.code == "too_large" and not dest.exists()


@pytest.mark.parametrize(
    "body", [b"<html>blocked</html>", b"PK\x05\x06" + b"\0" * 18], ids=["html", "empty-zip"]
)
def test_a_bad_list_fails_the_build(tmp_path: Path, body: bytes) -> None:
    ad, _ = make(tmp_path, {("GET", LIST): FakeResponse(body, media_type="application/zip")})
    ad.start_build()
    assert not ad.wait_built(10)
    with pytest.raises(SourceError) as e:
        ad.search("蜜柑", 1, languages=["ja"])
    assert e.value.code == "unavailable" and e.value.retry_after


def test_a_list_that_unpacks_too_large_is_refused(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(defaults, "AOZORA_CSV_MAX_BYTES", 100)
    ad, _ = make(tmp_path)
    ad.start_build()
    assert not ad.wait_built(10)


def test_unsupported_methods(tmp_path: Path) -> None:
    ad, _ = make(tmp_path)
    for call in (
        lambda: ad.page_descriptor("043017", ticket=I),
        lambda: ad.fetch_cover(f"{ORIGIN}/x.png", ticket=I),
    ):
        with pytest.raises(SourceError) as e:
            call()
        assert e.value.code == "capability"
    with pytest.raises(ValueError):
        ad.configure({"x": 1})


def test_latest_is_newest_release_first_from_the_index(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ad, http = built(tmp_path)
    n = len(http.calls)
    res = ad.latest(1)
    assert [i.source_key for i in res.items] == ["059898", "043017", "000789", "000752", "000092"]
    assert res.next_page is None and res.items[0].languages == ("ja",)
    monkeypatch.setattr(defaults, "LATEST_ROW_LIMIT", 2)
    assert ad.latest(1).next_page == 2
    assert [i.source_key for i in ad.latest(3).items] == ["000092"] and ad.latest(3).next_page is None
    monkeypatch.setattr(defaults, "LATEST_MAX_PAGE", 1)
    assert ad.latest(1).next_page is None and ad.latest(2).items == () and ad.latest(0).items == ()
    assert len(http.calls) == n


def test_latest_on_an_index_without_release_dates_rebuilds_it(tmp_path: Path) -> None:
    built(tmp_path)
    with closing(sqlite3.connect(tmp_path / "aozora_catalog.sqlite")) as db:
        db.execute("DROP INDEX works_released")
        db.execute("ALTER TABLE works DROP COLUMN released")
        db.commit()
    ad, _ = make(tmp_path)
    assert keys(ad, "蜜柑") == ["043017"]  # the old copy still answers search
    with pytest.raises(SourceError) as e:
        ad.latest(1)
    assert e.value.code == "catalog_building"
    assert ad.wait_built(10)
    assert ad.latest(1).items[0].source_key == "059898"


def test_close_removes_the_temporary_directory() -> None:
    ad, _ = built(None)
    directory = ad._idx().path.parent
    ad.close()
    assert not directory.exists()


def test_without_a_data_dir_no_temporary_directory_is_made_before_use(tmp_path: Path) -> None:
    ad, _ = make(None)
    assert (
        ad._index is None and not ad.catalog_building
    )  # an adapter that is never used leaves nothing behind
    ad.start_build()
    assert ad.wait_built(10)
    ad.close()
