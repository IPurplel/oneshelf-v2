import sqlite3
import threading
import time
import zipfile
from pathlib import Path

import pypdfium2 as pdfium
import pytest

from oneshelf.core.imagecheck import check_image
from oneshelf.db.connection import connect
from oneshelf.db.migrate import migrate
from oneshelf.sources.base import HostClass, PageDescriptor, Priority, SourceError, Ticket
from oneshelf.sources.fake import FakeAdapter
from oneshelf.sources.registry_core import SimpleRegistry

MAX = 25 * 1024 * 1024


@pytest.fixture
def fake() -> FakeAdapter:
    return FakeAdapter()


def keys(res: object) -> list[str]:
    return [i.source_key for i in res.items]  # type: ignore[attr-defined]


def test_info_and_rating_scheme(fake: FakeAdapter) -> None:
    assert fake.info.id == "fake" and fake.info.rating_scheme == "mangadex"
    assert fake.info.capabilities == {"search", "work", "catalog", "pages", "book_file", "latest"}
    assert fake.status() == ("ok", None)


def test_fake_manga_chapters(fake: FakeAdapter) -> None:
    work = fake.get_work("fake-manga")
    assert work.content_type == "manga" and work.content_rating == "safe"
    assert set(work.languages) == {"ar", "en"}
    cat = fake.list_units("fake-manga", "en")
    assert cat.complete and not cat.stopped_early
    assert [u.number for u in cat.units] == ["1", "2", "2", "3", "4"]
    assert [u.groups for u in cat.units] == [("Group A",), ("Group A",), ("Group B",), (), ("Group A",)]
    assert cat.units[3].availability == "external" and cat.units[3].external_url
    assert [u.availability for u in cat.units if u.number != "3"] == ["available"] * 4
    assert len({u.source_key for u in cat.units}) == 5


def test_pages_are_valid_600x900_png_and_memoised(fake: FakeAdapter) -> None:
    unit = fake.list_units("fake-manga", "en").units[0].source_key
    desc = fake.page_descriptor(unit, ticket=Ticket(Priority.VIEW))
    assert desc.count == 6 and desc.version == "v1" and desc.quality == "orig"
    img = fake.fetch_page(unit, desc, 0, ticket=Ticket(Priority.VIEW))
    info = check_image(img.data, max_bytes=MAX)
    assert (info.media_type, info.width, info.height) == ("image/png", 600, 900)
    again = fake.fetch_page(unit, desc, 0, ticket=Ticket(Priority.VIEW))
    assert again.data is img.data  # memoised: generation cost never shows in speed tests
    other = fake.fetch_page(unit, desc, 1, ticket=Ticket(Priority.VIEW))
    assert other.data != img.data


def test_descriptor_json_roundtrip(fake: FakeAdapter) -> None:
    unit = fake.list_units("fake-manga", "en").units[0].source_key
    desc = fake.page_descriptor(unit, ticket=Ticket(Priority.VIEW))
    assert PageDescriptor.from_json(desc.to_json()) == desc


def test_external_unit_has_no_pages(fake: FakeAdapter) -> None:
    ext = fake.list_units("fake-manga", "en").units[3].source_key
    with pytest.raises(SourceError) as e:
        fake.page_descriptor(ext, ticket=Ticket(Priority.VIEW))
    assert e.value.code == "not_found"


def test_search_substring_case_insensitive_two_per_page(fake: FakeAdapter) -> None:
    r1 = fake.search("fake", 1, languages=["en"])
    assert len(r1.items) == 2 and r1.next_page == 2
    seen = keys(r1)
    page = 2
    while (r := fake.search("FAKE", page, languages=["en"])).items:
        seen += keys(r)
        if r.next_page is None:
            break
        page = r.next_page
    assert set(seen) == {"fake-manga", "fake-ecchi", "fake-book", "fake-long"}
    assert keys(fake.search("مانغا", 1, languages=["ar"])) == ["fake-manga"]
    assert keys(fake.search("كتاب", 1, languages=["ar"])) == ["fake-kitab", "fake-pdf"]
    assert fake.search("zzz-nothing", 1, languages=[]).items == ()


def test_search_content_ratings_filter_and_records_them(fake: FakeAdapter) -> None:
    safe = keys(fake.search("fake", 1, languages=[], content_ratings=["safe", "suggestive"]))
    everything = []
    page: int | None = 1
    while page:
        res = fake.search("fake", page, languages=[], content_ratings=["safe", "suggestive"])
        everything += keys(res)
        page = res.next_page
    assert "fake-ecchi" not in everything and "fake-manga" in everything and safe
    erotica = []
    page = 1
    while page:
        res = fake.search("ecchi", page, languages=[], content_ratings=["erotica"])
        erotica += keys(res)
        page = res.next_page
    assert erotica == ["fake-ecchi"]
    assert fake.search_calls[-1]["content_ratings"] == ["erotica"]
    unrated = fake.search("book", 1, languages=[], content_ratings=["pornographic"])
    assert keys(unrated) == ["fake-book"]  # unrated books pass any filter


def test_ecchi_is_erotica_with_one_three_page_chapter(fake: FakeAdapter) -> None:
    w = fake.get_work("fake-ecchi")
    assert w.content_rating == "erotica" and w.title == "Fake Ecchi"
    units = fake.list_units("fake-ecchi", "en").units
    assert len(units) == 1
    assert fake.page_descriptor(units[0].source_key, ticket=Ticket(Priority.VIEW)).count == 3


def test_fake_book_epub(fake: FakeAdapter, tmp_path: Path) -> None:
    unit = fake.list_units("fake-book", "en").units[0]
    assert unit.unit_type == "one_shot"
    ref = fake.book_file(unit.source_key)
    assert ref.format == "epub"
    dest = tmp_path / "b.epub"
    size = fake.fetch_book(ref, dest, max_bytes=MAX, ticket=Ticket(Priority.VIEW))
    assert size == dest.stat().st_size
    with zipfile.ZipFile(dest) as z:
        names = z.namelist()
        assert names[0] == "mimetype" and "META-INF/container.xml" in names
        assert sum(n.endswith(".xhtml") and "chapter" in n for n in names) == 3
        assert "OEBPS/nav.xhtml" in names and any(n.endswith(".png") for n in names)
        assert b"rendition" not in z.read("OEBPS/content.opf")
        assert z.read("mimetype") == b"application/epub+zip"


def test_fake_kitab_is_rtl_with_two_spine_items(fake: FakeAdapter, tmp_path: Path) -> None:
    assert fake.get_work("fake-kitab").title == "كتاب تجريبي"
    unit = fake.list_units("fake-kitab", "ar").units[0]
    dest = tmp_path / "k.epub"
    fake.fetch_book(fake.book_file(unit.source_key), dest, max_bytes=MAX, ticket=Ticket(Priority.VIEW))
    with zipfile.ZipFile(dest) as z:
        opf = z.read("OEBPS/content.opf").decode()
        assert 'page-progression-direction="rtl"' in opf
        assert opf.count("<itemref") == 2


def test_fake_pdf_has_12_pages_and_pdf_magic(fake: FakeAdapter, tmp_path: Path) -> None:
    unit = fake.list_units("fake-pdf", "ar").units[0]
    ref = fake.book_file(unit.source_key)
    assert ref.format == "pdf"
    dest = tmp_path / "x.pdf"
    fake.fetch_book(ref, dest, max_bytes=MAX, ticket=Ticket(Priority.VIEW))
    assert dest.read_bytes().startswith(b"%PDF-")
    doc = pdfium.PdfDocument(str(dest))
    try:
        assert len(doc) == 12
        sizes = {round(doc[i].get_width() / doc[i].get_height(), 2) for i in range(12)}
        assert len(sizes) == 2
    finally:
        doc.close()


def test_pdf_download_can_be_held_and_reports_progress(fake: FakeAdapter, tmp_path: Path) -> None:
    unit = fake.list_units("fake-pdf", "ar").units[0]
    ref = fake.book_file(unit.source_key)
    progress: list[tuple[int, int | None]] = []
    fake.book_progress = lambda got, total: progress.append((got, total))
    fake.hold_download()
    t = threading.Thread(
        target=lambda: fake.fetch_book(ref, tmp_path / "h.pdf", max_bytes=MAX, ticket=Ticket(Priority.VIEW))
    )
    t.start()
    assert fake.download_held.wait(2)
    assert progress and progress[-1][0] < (progress[-1][1] or 0)  # paused part-way
    fake.release_download()
    t.join(5)
    assert not t.is_alive() and progress[-1][0] == progress[-1][1]


def test_fake_long_progressive_batches_newest_first(fake: FakeAdapter) -> None:
    assert fake.info.progressive_catalog
    batches: list[list[str]] = []
    cat = fake.list_units(
        "fake-long", "ar", progress=lambda b: batches.append([u.source_key for u in b]) or True
    )
    assert [len(b) for b in batches] == [50, 50, 20]
    assert batches[0][0] == "fl-120" and batches[0][-1] == "fl-71" and batches[2][-1] == "fl-1"
    assert cat.complete and len(cat.units) == 120
    assert cat.units[0].source_key == "fl-1" and cat.units[-1].source_key == "fl-120"  # reading order


def test_fake_long_stop_and_fail_catalog_after(fake: FakeAdapter) -> None:
    stopped = fake.list_units("fake-long", "ar", progress=lambda b: False)
    assert stopped.stopped_early and not stopped.complete
    fake.fail_catalog_after(1)
    cat = fake.list_units("fake-long", "ar", progress=lambda b: True)
    assert not cat.complete and len(cat.units) == 50


def test_fail_next_raises_once(fake: FakeAdapter) -> None:
    fake.fail_next("get_work", SourceError("rate_limited", retry_after=3))
    with pytest.raises(SourceError) as e:
        fake.get_work("fake-manga")
    assert e.value.code == "rate_limited" and e.value.retry_after == 3
    assert fake.get_work("fake-manga").source_key == "fake-manga"


def test_offline_makes_every_method_raise(fake: FakeAdapter, tmp_path: Path) -> None:
    unit = fake.list_units("fake-manga", "en").units[0].source_key
    desc = fake.page_descriptor(unit, ticket=Ticket(Priority.VIEW))
    book_ref = fake.book_file("fb-1")
    fake.offline()
    calls = [
        lambda: fake.search("x", 1, languages=[]),
        lambda: fake.get_work("fake-manga"),
        lambda: fake.list_units("fake-manga", "en"),
        lambda: fake.page_descriptor(unit, ticket=Ticket(Priority.VIEW)),
        lambda: fake.fetch_page(unit, desc, 0, ticket=Ticket(Priority.VIEW)),
        lambda: fake.book_file("fb-1"),
        lambda: fake.fetch_book(book_ref, tmp_path / "x", max_bytes=1, ticket=Ticket(Priority.VIEW)),
        lambda: fake.fetch_cover("https://fake.test/c.png", ticket=Ticket(Priority.VIEW)),
    ]
    for call in calls:
        with pytest.raises(SourceError) as e:
            call()
        assert e.value.code == "unavailable"
    fake.online()
    assert fake.get_work("fake-manga")


def test_set_status_unavailable(fake: FakeAdapter) -> None:
    fake.set_status("unavailable", "tls")
    assert fake.status() == ("unavailable", "tls")
    with pytest.raises(SourceError) as e:
        fake.get_work("fake-manga")
    assert e.value.code == "unavailable"
    fake.set_status("ok", None)
    assert fake.status() == ("ok", None) and fake.get_work("fake-manga")


def test_resolve_url(fake: FakeAdapter) -> None:
    assert fake.resolve_url("https://fake.test/works/fake-manga") == "fake-manga"
    assert fake.resolve_url("https://other.test/works/fake-manga") is None
    assert fake.resolve_url("https://fake.test/other/fake-manga") is None
    assert fake.resolve_url("not a url") is None


def test_cover_is_a_valid_image(fake: FakeAdapter) -> None:
    img = fake.fetch_cover("https://fake.test/covers/fake-manga.png", ticket=Ticket(Priority.INTERACTIVE))
    assert check_image(img.data, max_bytes=MAX).media_type == "image/png"
    assert fake.get_work("fake-manga").cover_url


def test_calls_record_priority_at_start_and_started_events(fake: FakeAdapter) -> None:
    unit = fake.list_units("fake-manga", "en").units[0].source_key
    desc = fake.page_descriptor(unit, ticket=Ticket(Priority.PREFETCH))
    fake.fetch_page(unit, desc, 2, ticket=Ticket(Priority.NEAR))
    assert ("page_descriptor", unit, None, Priority.PREFETCH) in fake.calls
    assert ("fetch_page", unit, 2, Priority.NEAR) in fake.calls
    assert fake.started[("fetch_page", unit, 2)].is_set()


def test_latency_is_spent_while_holding_a_governor_slot() -> None:
    one = HostClass("fake", ("fake.test",), rate_per_s=1000.0, burst=1000, concurrency=1)
    fake = FakeAdapter(latency_s=0.05, host_classes=(one,))
    unit = fake.list_units("fake-manga", "en").units[0].source_key
    desc = fake.page_descriptor(unit, ticket=Ticket(Priority.VIEW))
    t0 = time.perf_counter()
    threads = [
        threading.Thread(target=lambda i=i: fake.fetch_page(unit, desc, i, ticket=Ticket(Priority.VIEW)))  # type: ignore[misc]
        for i in range(3)
    ]
    for t in threads:
        t.start()
    for t in threads:
        t.join(5)
    assert time.perf_counter() - t0 >= 0.14  # concurrency 1: the three sleeps serialise


def test_configure_rejects_unknown_settings(fake: FakeAdapter) -> None:
    fake.configure({})
    with pytest.raises(ValueError):
        fake.configure({"nope": 1})


def test_registry_enable_disable_and_settings_roundtrip(tmp_path: Path) -> None:
    db = tmp_path / "r.db"
    migrate(db, tmp_path / "snap")
    conn = connect(db)
    reg = SimpleRegistry([FakeAdapter()])
    reg.sync_from_db(conn)
    assert reg.ids() == ["fake"] and reg.is_enabled("fake") and reg.info("fake").id == "fake"
    assert reg.get("fake").info.id == "fake"
    reg.apply(conn, "fake", enabled=False, settings=None)
    assert not reg.is_enabled("fake")
    with pytest.raises(SourceError) as e:
        reg.get("fake")
    assert e.value.code == "disabled"
    with pytest.raises(KeyError):
        reg.get("nope")
    with pytest.raises(ValueError):
        reg.apply(conn, "fake", enabled=None, settings={"bad": 1})
    assert reg.settings("fake") == {}
    # a new process sees the persisted state
    reg2 = SimpleRegistry([FakeAdapter()])
    reg2.sync_from_db(conn)
    assert not reg2.is_enabled("fake")
    row = conn.execute("SELECT enabled FROM sources WHERE id='fake'").fetchone()
    assert row["enabled"] == 0
    reg.close()
    reg2.close()
    conn.close()
    assert isinstance(sqlite3.sqlite_version, str)
