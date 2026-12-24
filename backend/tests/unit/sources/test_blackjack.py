from __future__ import annotations

import io
import zipfile
from pathlib import Path

import pytest

from oneshelf.settings import defaults
from oneshelf.sources.base import FileRef, PageDescriptor, Priority, SourceError, Ticket
from oneshelf.sources.blackjack import BlackJackAdapter
from tests.fakes.source_http import FakeResponse, FakeSourceHttp

FIX = Path(__file__).resolve().parents[2] / "fixtures" / "sources" / "blackjack"
BASE = "https://densho810.com"
LIST = ("GET", BASE + "/free/"), FakeResponse.from_file(FIX / "free.html", media_type="text/html")
PDF = b"%PDF-1.6\n" + b"x" * 5000


def zip_of(*members: tuple[str, bytes]) -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for name, data in members:
            z.writestr(name, data)
    return out.getvalue()


def make(*routes) -> tuple[BlackJackAdapter, FakeSourceHttp]:
    a = BlackJackAdapter()
    http = FakeSourceHttp(dict(routes), classes=a.host_classes)
    a.bind_http(http)
    return a, http


def volume(path: str, body: bytes) -> tuple[tuple[str, str], FakeResponse]:
    return ("GET", BASE + path), FakeResponse(body=body, media_type="application/zip")


def view() -> Ticket:
    return Ticket(Priority.VIEW)


def test_info_and_host_classes():
    a = BlackJackAdapter()
    assert a.info.id == "blackjack" and a.info.kinds == ("manga",)
    assert a.info.languages == ("ja", "en")
    assert a.info.capabilities == {"search", "work", "catalog", "book_file"}
    assert a.info.book_format == "pdf"
    assert a.info.rating_scheme == "mangadex"
    assert "佐藤秀峰" in a.info.attribution and "SHUHO SATO" in a.info.attribution
    assert [c.name for c in a.host_classes] == ["site", "files"]
    assert all(c.hosts == ("densho810.com",) for c in a.host_classes)


def test_unbound_is_unavailable_and_configure_rejects_settings():
    a = BlackJackAdapter()
    with pytest.raises(SourceError) as e:
        a.list_units("ja", "ja")
    assert e.value.code == "unavailable"
    with pytest.raises(ValueError):
        a.configure({"x": 1})


def test_search_is_offline_and_keeps_the_licensed_title_and_author():
    a, http = make()
    r = a.search("", 1, languages=["ja", "en"])
    assert [(i.source_key, i.title, i.creator) for i in r.items] == [
        ("ja", "ブラックジャックによろしく", "佐藤秀峰"),
        ("en", "Give My Regards to Black Jack", "SHUHO SATO"),
    ]
    assert all(i.content_type == "manga" and i.content_rating == "suggestive" for i in r.items)
    assert [i.source_key for i in a.search("black jack", 1, languages=["ja"]).items] == ["ja"]
    assert [i.source_key for i in a.search("よろしく", 1, languages=["en"]).items] == ["en"]
    assert a.search("naruto", 1, languages=["ja", "en"]).items == ()
    assert a.search("", 1, languages=["ar"]).items == ()
    assert a.search("", 2, languages=["ja"]).items == ()
    assert http.calls == []


def test_work_reads_right_to_left_in_both_languages():
    a, _ = make()
    for key in ("ja", "en"):
        w = a.get_work(key)
        assert w.reading_direction == "rtl" and w.content_rating == "suggestive"
        assert w.cover_url == f"{BASE}/free/img/img-free-0.png"
        assert w.original_language == "ja" and w.languages == (key,)
    with pytest.raises(SourceError) as e:
        a.get_work("fr")
    assert e.value.code == "not_found"


def test_units_are_the_volumes_the_free_page_links():
    a, _ = make(LIST)
    r = a.list_units("en", "en")
    assert r.complete
    assert [(u.source_key, u.title, u.number, u.volume) for u in r.units] == [
        ("en/1", "Volume 1", "1", "1"),
        ("en/2", "Volume 2", "2", "2"),
        ("en/13", "Volume 13", "13", "13"),
    ]
    assert all(u.availability == "available" for u in r.units)
    assert [u.title for u in a.list_units("ja", "ja").units] == ["第1巻", "第2巻", "第13巻"]


def test_a_free_page_without_volumes_is_a_parse_error():
    a, _ = make((("GET", BASE + "/free/"), FakeResponse(body=b"<html></html>", media_type="text/html")))
    with pytest.raises(SourceError) as e:
        a.list_units("ja", "ja")
    assert e.value.code == "parse_error"


def test_book_file_needs_no_request():
    a, http = make()
    ref = a.book_file("ja/5")
    assert ref == FileRef(f"{BASE}/free/dl/005bj.zip", "pdf", defaults.BLACKJACK_PDF_BYTES["ja"][4])
    assert a.book_file("en/13").url == f"{BASE}/free/dl/enbj013.zip"
    assert http.calls == []
    for bad in ("ja/0", "ja/14", "ja/01", "fr/1", "ja", "ja/1/2"):
        with pytest.raises(SourceError) as e:
            a.book_file(bad)
        assert e.value.code == "not_found"


def test_fetch_book_unpacks_the_volume_pdf_and_passes_the_ticket(tmp_path: Path):
    body = zip_of(("005bj.pdf", PDF), ("__MACOSX/._005bj.pdf", b"junk"))
    a, http = make(volume("/free/dl/005bj.zip", body))
    dest, ticket = tmp_path / "book", view()
    n = a.fetch_book(a.book_file("ja/5"), dest, max_bytes=10_000, ticket=ticket)
    assert dest.read_bytes() == PDF and n == len(PDF)
    assert http.calls[0].ticket is ticket and http.calls[0].host_classes == ("files",)
    assert list(tmp_path.iterdir()) == [dest]


@pytest.mark.parametrize(
    ("body", "cap", "code"),
    [
        (b"not a zip at all", 10_000, "unavailable"),
        (zip_of(("other.pdf", PDF)), 10_000, "unavailable"),
        (zip_of(("005bj.pdf", b"<html>")), 10_000, "unavailable"),
        (zip_of(("005bj.pdf", b"%PDF-" + b"0" * 100_000)), 10_000, "too_large"),  # unpacks past the cap
    ],
)
def test_fetch_book_refuses_a_bad_archive_and_leaves_nothing(
    tmp_path: Path, body: bytes, cap: int, code: str
):
    a, _ = make(volume("/free/dl/005bj.zip", body))
    with pytest.raises(SourceError) as e:
        a.fetch_book(a.book_file("ja/5"), tmp_path / "book", max_bytes=cap, ticket=view())
    assert e.value.code == code
    assert list(tmp_path.iterdir()) == []


def test_fetch_book_keeps_a_partial_download(tmp_path: Path):
    """http.download keeps a resumable partial; the adapter must not remove it."""
    a, http = make()
    dest = tmp_path / "book"
    dest.write_bytes(b"PK\x03\x04 half")
    http.fail(f"{BASE}/free/dl/005bj.zip", SourceError("preempted"))
    with pytest.raises(SourceError) as e:
        a.fetch_book(a.book_file("ja/5"), dest, max_bytes=10_000, ticket=view())
    assert e.value.code == "preempted" and dest.read_bytes() == b"PK\x03\x04 half"


def test_fetch_book_refuses_other_links(tmp_path: Path):
    a, http = make()
    for url in (f"{BASE}/free/dl/cover.zip", "https://example.com/free/dl/005bj.zip", f"{BASE}/x/005bj.zip"):
        with pytest.raises(SourceError) as e:
            a.fetch_book(FileRef(url, "pdf"), tmp_path / "b", max_bytes=10_000, ticket=view())
        assert e.value.code == "forbidden_host"
    assert http.calls == []


def test_cover_and_ticket(tmp_path: Path):
    a, http = make(
        (("GET", f"{BASE}/free/img/img-free-0.png"), FakeResponse(body=b"png", media_type="image/png"))
    )
    ticket = view()
    assert a.fetch_cover(f"{BASE}/free/img/img-free-0.png", ticket=ticket).data == b"png"
    assert http.calls[0].ticket is ticket and http.calls[0].host_classes == ("site",)
    with pytest.raises(SourceError) as e:
        a.fetch_cover(f"{BASE}/img/favicon.ico", ticket=ticket)
    assert e.value.code == "forbidden_host"


def test_resolve_url():
    a = BlackJackAdapter()
    assert a.resolve_url(f"{BASE}/free/") == "ja"
    assert a.resolve_url(f"{BASE}/free/dl/enbj003.zip") == "en"
    assert a.resolve_url(f"{BASE}/free/dl/003bj.zip") == "ja"
    assert a.resolve_url(f"{BASE}/contact/") is None
    assert a.resolve_url("http://densho810.com/free/") is None
    assert a.resolve_url("https://example.com/free/") is None


def test_it_has_no_page_images_of_its_own():
    a, _ = make()
    with pytest.raises(SourceError) as e:
        a.page_descriptor("ja/1", ticket=view())
    assert e.value.code == "capability"
    with pytest.raises(SourceError):
        a.fetch_page("ja/1", PageDescriptor("ja/1", "v", "orig", ("0",), ""), 0, ticket=view())
    with pytest.raises(SourceError):
        a.latest(1)


def test_every_volume_fits_the_pdf_cap():
    """The reader, the downloads and the PDF worker all refuse a PDF over PDF_MAX_BYTES."""
    assert max(max(sizes) for sizes in defaults.BLACKJACK_PDF_BYTES.values()) <= defaults.PDF_MAX_BYTES
