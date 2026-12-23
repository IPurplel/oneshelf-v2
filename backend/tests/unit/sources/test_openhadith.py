from __future__ import annotations

import csv
import io
import tarfile
import zipfile
from pathlib import Path

import pytest

from oneshelf.settings import defaults
from oneshelf.sources.base import FileRef, Priority, SourceError, Ticket
from oneshelf.sources.governor import check_caps
from oneshelf.sources.openhadith import OpenHadithAdapter
from tests.fakes.source_http import FakeResponse, FakeSourceHttp

FX = Path(__file__).resolve().parents[2] / "fixtures" / "sources" / "openhadith"
SHA = defaults.OPENHADITH_REF
URL = f"https://codeload.github.com/mhashim6/Open-Hadith-Data/tar.gz/{SHA}"
I = Ticket(Priority.INTERACTIVE)  # noqa: E741
KEYS = [
    "bukhari",
    "muslim",
    "abudawud",
    "tirmidhi",
    "nasai",
    "ibnmajah",
    "malik",
    "ahmad",
    "darimi",
]


def tarball(folders: list[str] | None = None) -> bytes:
    """The fixture CSVs packed like GitHub's archive of the pinned commit."""
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tf:
        for path in sorted(FX.rglob("*.csv")):
            if folders is None or path.parent.name in folders:
                tf.add(path, arcname=f"Open-Hadith-Data-{SHA}/{path.relative_to(FX).as_posix()}")
    return buf.getvalue()


def make(
    tmp_path: Path, body: bytes | None = None, *, chapter: int | None = None
) -> tuple[OpenHadithAdapter, FakeSourceHttp]:
    probe = OpenHadithAdapter()
    routes = {("GET", URL): FakeResponse(body if body is not None else tarball())}
    http = FakeSourceHttp(routes, classes=probe.host_classes)
    return OpenHadithAdapter(data_dir=tmp_path / "data", work_dir=tmp_path / "work", http=http), http


def built(tmp_path: Path) -> tuple[OpenHadithAdapter, FakeSourceHttp]:
    ad, http = make(tmp_path)
    assert ad.start_build()
    assert ad.wait_built(10)
    return ad, http


def first_word(folder: str) -> str:
    """The first word of a fixture's first hadith, diacritics in the file's own order."""
    (path,) = (FX / folder).glob("*.csv")
    with path.open(encoding="utf-8", newline="") as fh:
        return next(csv.reader(fh))[1].replace("\u200f", " ").split()[0]


def keys(ad: OpenHadithAdapter, q: str) -> list[str]:
    return [i.source_key for i in ad.search(q, 1, languages=["ar"]).items]


def test_info_and_host_classes() -> None:
    a = OpenHadithAdapter()
    assert a.info.id == "openhadith" and a.info.book_format == "epub" and a.info.languages == ("ar",)
    assert a.info.capabilities == {"search", "work", "catalog", "book_file"}
    assert a.info.attribution == "Open-Hadith-Data (ODbL 1.0)"
    assert {c.name for c in a.host_classes} == {"source"}
    check_caps("openhadith", a.host_classes)


def test_title_search_and_work_need_no_index(tmp_path: Path) -> None:
    ad, http = make(tmp_path)
    assert keys(ad, "صحيح البخاري")[0] == "bukhari"
    assert keys(ad, "sahih muslim")[0] == "muslim"
    work = ad.get_work("malik")
    assert work.title == "موطأ مالك" and work.reading_direction == "rtl" and work.cover_url is None
    (unit,) = ad.list_units("malik", "ar").units
    assert unit.source_key == "malik" and unit.unit_type == "one_shot" and unit.availability == "available"
    assert ad.search("البخاري", 1, languages=["en"]).items == ()
    assert ad.wait_built(10)


def test_one_background_request_builds_all_nine_books(tmp_path: Path) -> None:
    ad, http = built(tmp_path)
    assert [(c.url, c.priority) for c in http.calls] == [(URL, Priority.BACKGROUND)]
    assert ad.index_count() == 9 * 5
    assert not list((tmp_path / "work").glob("*"))  # archive and scratch database removed
    assert not ad.start_build()  # already built at the pinned commit
    assert len(http.calls) == 1


def test_a_downloaded_archive_is_reused_after_a_restart(tmp_path: Path) -> None:
    (tmp_path / "work").mkdir(parents=True)
    (tmp_path / "work" / f"openhadith-{SHA}.tar.gz").write_bytes(tarball())
    ad, http = make(tmp_path)
    assert ad.resume_interrupted_build()
    assert ad.wait_built(10)
    assert http.calls == [] and ad.index_count() == 45


def test_an_archive_left_behind_a_finished_index_is_removed(tmp_path: Path) -> None:
    ad, _ = built(tmp_path)
    left = tmp_path / "work" / f"openhadith-{SHA}.tar.gz"
    left.write_bytes(b"left over")
    assert not ad.resume_interrupted_build() and not left.exists()


def test_nothing_to_resume(tmp_path: Path) -> None:
    ad, http = make(tmp_path)
    assert not ad.resume_interrupted_build() and http.calls == []


def test_archive_without_every_book_is_refused(tmp_path: Path) -> None:
    ad, _ = make(tmp_path, tarball(["Sahih_Muslim"]))
    ad.start_build()
    ad.wait_built(10)
    with pytest.raises(SourceError) as e:
        ad.book_file("muslim")
    assert e.value.code == "unavailable"
    assert not list((tmp_path / "work").glob("*.tar.gz"))  # a bad archive is not reused


def test_hadith_search_finds_the_book_and_chapter(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(defaults, "OPENHADITH_CHAPTER_HADITHS", 2)
    ad, http = built(tmp_path)
    # typed without diacritics; the words are in Bukhari's first hadith
    items = ad.search("الاعمال بالنيات", 1, languages=["ar"]).items
    assert "bukhari" in [i.source_key for i in items]
    [b] = [i for i in items if i.source_key == "bukhari"]
    assert b.description is not None and "الأحاديث 1–2" in b.description
    assert keys(ad, "zzzz") == [] and keys(ad, "  ") == []


def test_a_search_result_names_chapters_as_the_book_does(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(defaults, "OPENHADITH_CHAPTER_HADITHS", 3)
    ad, _ = built(tmp_path)
    # the fifth (last) hadith of Muwatta: its chapter ends at 5, not 6
    (path,) = (FX / "Maliks_Muwataa").glob("*.csv")
    with path.open(encoding="utf-8", newline="") as fh:
        last = list(csv.reader(fh))[-1][1].replace("\u200f", " ")
    [m] = [i for i in ad.search(last, 1, languages=["ar"]).items if i.source_key == "malik"]
    assert m.description is not None and m.description.endswith("الأحاديث 4–5")


def test_hadith_search_before_the_index_is_catalog_building(tmp_path: Path) -> None:
    ad, _ = make(tmp_path)
    with pytest.raises(SourceError) as e:
        ad.search("النيات", 1, languages=["ar"])
    assert e.value.code == "catalog_building"
    assert ad.wait_built(10)


def test_book_is_an_epub_in_chapters_with_tashkeel(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(defaults, "OPENHADITH_CHAPTER_HADITHS", 2)
    ad, http = built(tmp_path)
    ref = ad.book_file("bukhari")
    assert ref.format == "epub"
    dest = tmp_path / "b.epub"
    size = ad.fetch_book(ref, dest, max_bytes=defaults.BOOK_MAX_BYTES, ticket=I)
    assert size == dest.stat().st_size and len(http.calls) == 1
    with zipfile.ZipFile(dest) as z:
        assert z.namelist()[0] == "mimetype"
        names = sorted(n for n in z.namelist() if n.startswith("OEBPS/c") and n.endswith(".xhtml"))
        assert len(names) == 3  # 5 hadiths, 2 per chapter
        first = z.read(names[0]).decode()
        last = z.read(names[-1]).decode()
        nav = z.read("OEBPS/nav.xhtml").decode()
        opf = z.read("OEBPS/content.opf").decode()
    word = first_word("Sahih_Al-Bukhari")
    assert len(word) > 5 and word in first and "\u200f" not in first and "  " not in first
    assert 'dir="rtl"' in first and "قَوْله" not in first  # the commentary column is not included
    assert "الأحاديث 1–2" in nav and "الأحاديث 5–5" in nav
    assert "Open-Hadith-Data (ODbL 1.0)" in last and "opendatacommons.org/licenses/odbl/1.0/" in last
    assert 'page-progression-direction="rtl"' in opf


def test_source_text_is_escaped_and_control_characters_removed(tmp_path: Path) -> None:
    buf = io.BytesIO()
    with (
        tarfile.open(fileobj=io.BytesIO(tarball()), mode="r:gz") as src,
        tarfile.open(fileobj=buf, mode="w:gz") as out,
    ):
        for m in src:
            data = src.extractfile(m).read()  # type: ignore[union-attr]
            if "Sahih_Muslim/" in m.name:
                data = '"1","\u200f<script>x</script>\x11 & \u200fنص"\n'.encode()
                m.size = len(data)
            out.addfile(m, io.BytesIO(data))
    ad, _ = make(tmp_path, buf.getvalue())
    ad.start_build()
    assert ad.wait_built(10)
    dest = tmp_path / "m.epub"
    ad.fetch_book(ad.book_file("muslim"), dest, max_bytes=defaults.BOOK_MAX_BYTES, ticket=I)
    with zipfile.ZipFile(dest) as z:
        text = z.read("OEBPS/c0001.xhtml").decode()
    assert "<script>" not in text and "&lt;script&gt;" in text
    assert "\x11" not in text and "\u200f" not in text


def test_bad_keys_refs_and_size_cap(tmp_path: Path) -> None:
    ad, _ = built(tmp_path)
    for fn in (ad.get_work, lambda k: ad.list_units(k, "ar"), ad.book_file):
        with pytest.raises(SourceError) as e:
            fn("../bukhari")
        assert e.value.code == "not_found"
    dest = tmp_path / "x.epub"
    with pytest.raises(SourceError) as e:
        ad.fetch_book(FileRef("https://example.com/x", "epub"), dest, max_bytes=10_000, ticket=I)
    assert e.value.code == "forbidden_host"
    with pytest.raises(SourceError) as e:
        ad.fetch_book(ad.book_file("malik"), dest, max_bytes=100, ticket=I)
    assert e.value.code == "too_large" and not dest.exists()


def test_resolve_url() -> None:
    ad = OpenHadithAdapter()
    base = "https://github.com/mhashim6/Open-Hadith-Data"
    assert ad.resolve_url(f"{base}/tree/master/Sahih_Al-Bukhari") == "bukhari"
    assert ad.resolve_url(ad.get_work("darimi").source_url or "") == "darimi"
    assert ad.resolve_url(f"{base}/tree/master/Other") is None
    assert ad.resolve_url("https://example.com/Sahih_Muslim") is None


def test_every_book_has_a_listing() -> None:
    ad = OpenHadithAdapter()
    assert [ad.get_work(k).source_key for k in KEYS] == KEYS


def test_a_download_cut_off_part_way_is_kept_and_resumed(tmp_path: Path) -> None:
    """``http.download`` leaves a part it can resume; the next build and the next startup go on from it."""
    ad, http = make(tmp_path)
    part = tmp_path / "work" / f"openhadith-{SHA}.tar.gz.part"
    whole = http.download

    def cut(url: str, dest: Path, **_: object) -> int:
        dest.write_bytes(b"half")
        raise SourceError("unavailable", "connection lost")

    http.download = cut  # type: ignore[method-assign,assignment]
    assert ad.start_build()
    ad.wait_built(10)
    assert part.read_bytes() == b"half"

    http.download = whole  # type: ignore[method-assign]
    again = OpenHadithAdapter(data_dir=tmp_path / "data", work_dir=tmp_path / "work", http=http)
    assert again.resume_interrupted_build() and again.wait_built(10)
    assert not list((tmp_path / "work").glob("*"))
