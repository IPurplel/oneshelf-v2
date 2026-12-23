from __future__ import annotations

import threading
from pathlib import Path

import pytest

from oneshelf.settings import defaults
from oneshelf.sources.base import FileRef, Priority, SourceError, Ticket
from oneshelf.sources.governor import check_caps
from oneshelf.sources.openiti import OpenItiAdapter
from oneshelf.sources.openiti.normalize import norm
from tests.fakes.source_http import FakeResponse, FakeSourceHttp

FX = Path(__file__).resolve().parents[2] / "fixtures" / "sources" / "openiti"
RAW = "https://raw.githubusercontent.com/OpenITI/RELEASE/v2025.1.9"
META_URL = f"{RAW}/metadata/OpenITI_metadata_2025-1-9.tsv"
MAJLIS = "0378IbnIsmacilWarraq.MajlisFiFadlYawmCarafa.Shamela0027097-ara1"
MAJLIS_URL = f"{RAW}/data/0378IbnIsmacilWarraq/0378IbnIsmacilWarraq.MajlisFiFadlYawmCarafa/{MAJLIS}"
TABARI_MD = "0310Tabari.Tarikh.Shamela0009783BK1-ara1"
I = Ticket(Priority.INTERACTIVE)  # noqa: E741


def meta_route() -> dict[tuple[str, str], FakeResponse]:
    return {
        ("GET", META_URL): FakeResponse((FX / "metadata_sample.tsv").read_bytes(), media_type="text/plain")
    }


def make(
    data_dir: Path | None, routes: dict[tuple[str, str], FakeResponse] | None = None
) -> tuple[OpenItiAdapter, FakeSourceHttp]:
    probe = OpenItiAdapter()
    http = FakeSourceHttp(routes if routes is not None else meta_route(), classes=probe.host_classes)
    return OpenItiAdapter(data_dir=data_dir, http=http), http


def built(data_dir: Path | None) -> tuple[OpenItiAdapter, FakeSourceHttp]:
    ad, http = make(data_dir)
    ad.start_build()
    assert ad.wait_built(10)
    return ad, http


def test_info_and_host_classes() -> None:
    a = OpenItiAdapter()
    assert a.info.id == "openiti" and a.info.book_format == "epub" and a.info.languages == ("ar",)
    assert a.info.capabilities == {"search", "work", "catalog", "book_file", "latest"}
    assert {c.name for c in a.host_classes} == {"raw"}
    check_caps("openiti", a.host_classes)


def test_norm_folds_arabic_forms() -> None:
    assert norm("أحمد") == norm("إحمد") == norm("آحمد") == norm("احمد")
    assert norm("مدرسة") == norm("مدرسه")
    assert norm("على") == norm("علي")
    assert norm("كـــتاب") == norm("كتاب")
    assert norm("الْكِتَابُ") == norm("الكتاب")
    assert norm("Ibn Cabd al-Wahhāb") == "ibn cabd al wahhab"


def test_search_before_build_raises_catalog_building_and_builds(tmp_path: Path) -> None:
    ad, _ = make(tmp_path)
    with pytest.raises(SourceError) as e:
        ad.search("طبري", 1, languages=["ar"])
    assert e.value.code == "catalog_building"
    assert ad.wait_built(10)
    assert not ad.catalog_building


def test_index_build_uses_background_priority_and_only_the_metadata_url(tmp_path: Path) -> None:
    ad, http = built(tmp_path)
    assert [(c.url, c.priority) for c in http.calls] == [(META_URL, Priority.BACKGROUND)]
    assert http.calls[0].host_classes == ("raw",)
    # arabic, non-OCR rows only; one representative per book
    assert ad.index_count() == 4


def test_search_arabic_normalised_on_title_and_author(tmp_path: Path) -> None:
    ad, _ = built(tmp_path)
    keys = lambda q: [i.source_key for i in ad.search(q, 1, languages=["ar"]).items]  # noqa: E731
    assert keys("مجلس في فضل يوم عرفه") == [MAJLIS]  # ta marbuta/ha, heard as typed
    assert keys("ابو طالب") and keys("أبو طالب") == keys("ابو طالب")  # alef forms
    assert keys("الطبري") or keys("طبري")  # author
    assert keys("Tabari")  # transliterated author
    assert keys("majlis fadl") == [MAJLIS]  # transliterated title
    assert keys("zzzz") == []
    assert keys("   ") == []


def test_search_one_row_per_book_prefers_primary_version(tmp_path: Path) -> None:
    ad, _ = built(tmp_path)
    res = ad.search("diwan", 1, languages=["ar"])
    assert [i.source_key for i in res.items] == ["0001AbuTalibCabdManaf.Diwan.JK007501-ara1"]
    # the secondary version is still a valid key for the work
    assert ad.get_work("0001AbuTalibCabdManaf.Diwan.ShamAY0037822-ara1").title


def test_search_excludes_persian_and_ocr(tmp_path: Path) -> None:
    ad, _ = built(tmp_path)
    for q in ("khawass", "mudawwana"):
        assert ad.search(q, 1, languages=["ar"]).items == ()


def test_search_language_filter(tmp_path: Path) -> None:
    ad, _ = built(tmp_path)
    assert ad.search("tabari", 1, languages=["en"]).items == ()
    assert ad.search("tabari", 1, languages=[]).items


def test_listing_fields(tmp_path: Path) -> None:
    ad, _ = built(tmp_path)
    (item,) = ad.search("majlis", 1, languages=["ar"]).items
    assert item.title == "مجلس في فضل يوم عرفة"
    assert item.creator and "الوراق" in item.creator
    assert item.content_type == "book" and item.languages == ("ar",) and item.original_language == "ar"
    assert (
        item.source_url
        == f"https://github.com/OpenITI/RELEASE/blob/v2025.1.9/data/0378IbnIsmacilWarraq/0378IbnIsmacilWarraq.MajlisFiFadlYawmCarafa/{MAJLIS}"
    )
    assert item.content_rating is None and item.cover_url is None


def test_get_work_and_units_from_the_index_without_network(tmp_path: Path) -> None:
    ad, http = built(tmp_path)
    n = len(http.calls)
    w = ad.get_work(MAJLIS)
    assert w.reading_direction == "rtl" and w.title == "مجلس في فضل يوم عرفة"
    res = ad.list_units(MAJLIS, "ar")
    (u,) = res.units
    assert res.complete and u.source_key == MAJLIS and u.unit_type == "one_shot"
    assert u.availability == "available"
    assert len(http.calls) == n


@pytest.mark.parametrize(
    "key",
    ["", "../etc/passwd", "a/b", "0378x y", "x" * 400, "0378Foo.Bar.Baz-ara1\n", "nonexistent.Work.X1-ara1"],
)
def test_bad_or_unknown_keys_are_not_found(tmp_path: Path, key: str) -> None:
    ad, _ = built(tmp_path)
    for fn in (ad.get_work, lambda k: ad.list_units(k, "ar"), ad.book_file):
        with pytest.raises(SourceError) as e:
            fn(key)
        assert e.value.code == "not_found"


def test_book_file_is_the_raw_githubusercontent_url_from_local_path(tmp_path: Path) -> None:
    ad, _ = built(tmp_path)
    ref = ad.book_file(MAJLIS)
    assert ref == FileRef(MAJLIS_URL, "epub", None) or (ref.url == MAJLIS_URL and ref.format == "epub")
    # a local_path with an extension keeps it
    assert ad.book_file(TABARI_MD).url == (f"{RAW}/data/0310Tabari/0310Tabari.Tarikh/{TABARI_MD}.mARkdown")


def test_resolve_url(tmp_path: Path) -> None:
    ad, _ = make(tmp_path)
    assert ad.resolve_url(MAJLIS_URL) == MAJLIS
    assert ad.resolve_url(f"https://github.com/OpenITI/RELEASE/blob/v2025.1.9/data/x/y/{MAJLIS}") == MAJLIS
    assert ad.resolve_url("https://example.com/" + MAJLIS) is None
    assert ad.resolve_url("not a url") is None


def test_in_memory_index_without_data_dir() -> None:
    ad, _ = built(None)
    assert ad.search("majlis", 1, languages=["ar"]).items


def test_index_rebuilds_when_stale_and_old_index_keeps_answering(tmp_path: Path) -> None:
    now = [1000.0]
    probe = OpenItiAdapter()
    http = FakeSourceHttp(meta_route(), classes=probe.host_classes)
    ad = OpenItiAdapter(data_dir=tmp_path, http=http, clock=lambda: now[0])
    ad.start_build()
    assert ad.wait_built(10)
    ad.search("majlis", 1, languages=["ar"])
    assert len(http.calls) == 1
    now[0] += defaults.OPENITI_CATALOG_MAX_AGE_S + 1
    assert ad.search("majlis", 1, languages=["ar"]).items  # stale index still answers
    assert ad.wait_built(10)
    assert len(http.calls) == 2


def test_failed_build_reports_unavailable(tmp_path: Path) -> None:
    ad, http = make(tmp_path)
    http.fail(META_URL, "connect")
    ad.start_build()
    ad.wait_built(10)
    with pytest.raises(SourceError) as e:
        ad.search("x", 1, languages=["ar"])
    assert e.value.code == "unavailable"


def test_search_during_slow_build_is_catalog_building(tmp_path: Path) -> None:
    gate = threading.Event()
    probe = OpenItiAdapter()

    class Slow(FakeSourceHttp):
        def download(self, url, dest, **kw):  # type: ignore[no-untyped-def]
            gate.wait(5)
            return super().download(url, dest, **kw)

    http = Slow(meta_route(), classes=probe.host_classes)
    ad = OpenItiAdapter(data_dir=tmp_path, http=http)
    ad.start_build()
    assert ad.catalog_building
    with pytest.raises(SourceError) as e:
        ad.get_work(MAJLIS)
    assert e.value.code == "catalog_building"
    gate.set()
    assert ad.wait_built(10)


def test_fetch_book_writes_epub_and_refuses_foreign_hosts(tmp_path: Path) -> None:
    ad, http = built(tmp_path)
    http.add("GET", MAJLIS_URL, FakeResponse.from_file(FX / "MajlisFiFadlYawmCarafa.mARkdown", "text/plain"))
    dest = tmp_path / "b.epub"
    ref = ad.book_file(MAJLIS)
    n = ad.fetch_book(ref, dest, max_bytes=defaults.BOOK_MAX_BYTES, ticket=I)
    assert n == dest.stat().st_size and dest.read_bytes()[:4] == b"PK\x03\x04"
    assert http.calls[-1].host_classes == ("raw",)
    for bad in (
        "https://example.com/x",
        "https://raw.githubusercontent.com/evil/RELEASE/v2025.1.9/data/a/b/c",
        "http://raw.githubusercontent.com/OpenITI/RELEASE/v2025.1.9/data/a/b/c",
    ):
        with pytest.raises(SourceError) as e:
            ad.fetch_book(FileRef(bad, "epub"), dest, max_bytes=10**6, ticket=I)
        assert e.value.code == "forbidden_host"
    with pytest.raises(SourceError) as e:
        ad.fetch_book(FileRef(MAJLIS_URL, "pdf"), dest, max_bytes=10**6, ticket=I)
    assert e.value.code == "capability"


def test_fetch_book_text_size_cap(tmp_path: Path) -> None:
    ad, http = built(tmp_path)
    http.add("GET", MAJLIS_URL, FakeResponse.from_file(FX / "MajlisFiFadlYawmCarafa.mARkdown", "text/plain"))
    dest = tmp_path / "b.epub"
    with pytest.raises(SourceError) as e:
        ad.fetch_book(ad.book_file(MAJLIS), dest, max_bytes=1000, ticket=I)
    assert e.value.code == "too_large" and not dest.exists()


@pytest.mark.parametrize("body", [b"<html><body>Not found</body></html>", b"PK\x03\x04binary\x00\x00", b""])
def test_fetch_book_refuses_non_text_body(tmp_path: Path, body: bytes) -> None:
    ad, http = built(tmp_path)
    http.add("GET", MAJLIS_URL, FakeResponse(body, media_type="text/html"))
    dest = tmp_path / "b.epub"
    with pytest.raises(SourceError) as e:
        ad.fetch_book(ad.book_file(MAJLIS), dest, max_bytes=10**6, ticket=I)
    assert e.value.code == "unavailable"
    assert not dest.exists() and not list(tmp_path.glob("*.part"))


# ---- latest: the index's books, the latest authors first ---------------------------------------------------
LATEST_ORDER = [
    "0450IshaqTabari.TarikhSanca.Masaha004117-ara1",
    MAJLIS,
    TABARI_MD,
    "0001AbuTalibCabdManaf.Diwan.JK007501-ara1",
]


@pytest.mark.parametrize("in_memory", [False, True])
def test_latest_lists_one_version_per_book_latest_death_year_first(tmp_path: Path, in_memory: bool) -> None:
    ad, http = built(None if in_memory else tmp_path)
    n = len(http.calls)
    res = ad.latest(1)
    assert [i.source_key for i in res.items] == LATEST_ORDER  # Arabic, not OCR, the version search shows
    assert res.next_page is None and len(http.calls) == n  # from the index: no request


def test_latest_items_carry_the_fields_search_gives(tmp_path: Path) -> None:
    ad, _ = built(tmp_path)
    item = next(i for i in ad.latest(1).items if i.source_key == MAJLIS)
    assert ad.search("majlis", 1, languages=["ar"]).items == (item,)


def test_latest_pages_with_the_latest_defaults(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(defaults, "LATEST_ROW_LIMIT", 3)
    ad, _ = built(tmp_path)
    first, second = ad.latest(1), ad.latest(2)
    assert [i.source_key for i in (*first.items, *second.items)] == LATEST_ORDER
    assert first.next_page == 2 and second.next_page is None
    monkeypatch.setattr(defaults, "LATEST_ROW_LIMIT", 1)
    monkeypatch.setattr(defaults, "LATEST_MAX_PAGE", 2)
    assert ad.latest(1).next_page == 2 and ad.latest(2).next_page is None
    for page in (0, 3):
        res = ad.latest(page)
        assert res.items == () and res.next_page is None


def test_latest_before_build_raises_catalog_building(tmp_path: Path) -> None:
    ad, _ = make(tmp_path)
    with pytest.raises(SourceError) as e:
        ad.latest(1)
    assert e.value.code == "catalog_building"
    assert ad.wait_built(10)
