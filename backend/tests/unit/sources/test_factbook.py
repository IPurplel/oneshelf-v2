"""The World Factbook (archive): index built from the pinned repository tarball, EPUB built from the JSON."""

from __future__ import annotations

import io
import json
import tarfile
import zipfile
from pathlib import Path

import pytest
from defusedxml import ElementTree as ET  # type: ignore[import-untyped]

from oneshelf.settings import defaults
from oneshelf.sources.base import Priority, SourceError, Ticket
from oneshelf.sources.factbook import FactbookAdapter
from tests.fakes.source_http import FakeResponse, FakeSourceHttp

FX = Path(__file__).resolve().parents[2] / "fixtures" / "sources" / "factbook"
REF = defaults.FACTBOOK_REF
TARBALL = f"https://codeload.github.com/factbook/factbook.json/tar.gz/{REF}"


def tarball(files: dict[str, bytes]) -> bytes:
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tar:
        for name, data in files.items():
            info = tarfile.TarInfo(f"factbook.json-{REF}/{name}")
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))
    return buf.getvalue()


def fixture_files() -> dict[str, bytes]:
    files = {p.relative_to(FX).as_posix(): p.read_bytes() for p in sorted(FX.rglob("*.json"))}
    files["meta/categories.json"] = b"{}"
    files["README.md"] = b"# readme"
    return files


def make(data_dir: Path | None, body: bytes | None = None) -> tuple[FactbookAdapter, FakeSourceHttp]:
    probe = FactbookAdapter()
    body = tarball(fixture_files()) if body is None else body
    http = FakeSourceHttp(
        {("GET", TARBALL): FakeResponse(body=body, media_type="application/x-gzip")},
        classes=probe.host_classes,
    )
    return FactbookAdapter(data_dir=data_dir, http=http), http


def built(data_dir: Path | None) -> tuple[FactbookAdapter, FakeSourceHttp]:
    ad, http = make(data_dir)
    ad.start_build()
    assert ad.wait_built(10)
    return ad, http


def keys(ad: FactbookAdapter, q: str) -> list[str]:
    return [i.source_key for i in ad.search(q, 1, languages=["en"]).items]


def read(ad: FactbookAdapter, key: str, dest: Path) -> zipfile.ZipFile:
    ad.fetch_book(ad.book_file(key), dest, max_bytes=1 << 20, ticket=Ticket(Priority.VIEW))
    return zipfile.ZipFile(dest)


def test_info() -> None:
    info = FactbookAdapter().info
    assert info.id == "factbook" and info.book_format == "epub" and info.languages == ("en",)
    assert info.capabilities == {"search", "work", "catalog", "book_file"}
    assert "The World Factbook (archive)" in info.name and "كتاب حقائق العالم (أرشيف)" in info.name


def test_search_before_build_raises_catalog_building(tmp_path: Path) -> None:
    ad, _ = make(tmp_path)
    with pytest.raises(SourceError) as e:
        ad.search("germany", 1, languages=["en"])
    assert e.value.code == "catalog_building"
    ad.wait_built(10)
    assert keys(ad, "germany") == ["gm"]


def test_build_is_one_background_download_and_idempotent_at_the_pinned_commit(tmp_path: Path) -> None:
    ad, http = built(tmp_path)
    assert [(c.url, c.priority) for c in http.calls] == [(TARBALL, Priority.BACKGROUND)]
    assert http.calls[0].host_classes == ("codeload",)
    assert ad.index_count() == 5
    assert ad.start_build() is False
    again, http2 = make(tmp_path)  # after a restart
    assert keys(again, "germany") == ["gm"]
    assert again.start_build() is False and http2.calls == []


def test_an_index_of_another_commit_answers_while_it_is_rebuilt(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    built(tmp_path)
    monkeypatch.setattr(defaults, "FACTBOOK_REF", "0" * 40)
    ad, http = make(tmp_path)
    http.add("GET", TARBALL.replace(REF, "0" * 40), FakeResponse(body=tarball(fixture_files())))
    assert keys(ad, "germany") == ["gm"]
    assert ad.wait_built(10) and len(http.calls) == 1


def test_search_names_and_gec_code(tmp_path: Path) -> None:
    ad, _ = built(tmp_path)
    assert keys(ad, "Federal Republic") == ["gm"]
    assert keys(ad, "gm") == ["gm"]
    assert keys(ad, "cote") == ["iv"]
    assert keys(ad, "central african") == ["ct"]  # short form is "none"
    assert keys(ad, "atlantic ocean") == ["zh"]  # no name in the JSON
    assert keys(ad, "european union") == ["ee"]
    assert keys(ad, "zzzz") == [] and keys(ad, "  ") == []
    assert ad.search("germany", 1, languages=["ar"]).items == ()
    assert ad.search("germany", 2, languages=["en"]).items == ()


def test_work_units_and_urls(tmp_path: Path) -> None:
    ad, http = built(tmp_path)
    work = ad.get_work("iv")
    assert work.title == "Côte d'Ivoire" and work.reading_direction == "ltr"
    assert work.content_type == "book" and work.cover_url is None and work.languages == ("en",)
    assert work.description and "February 2026" in work.description and "archive" in work.description
    assert work.source_url == f"https://github.com/factbook/factbook.json/blob/{REF}/africa/iv.json"
    (unit,) = ad.list_units("iv", "en").units
    assert (unit.source_key, unit.unit_type, unit.availability) == ("iv", "one_shot", "available")
    assert ad.list_units("iv", "ar").units == ()
    assert ad.resolve_url(work.source_url or "") == "iv"
    assert (
        ad.resolve_url("https://raw.githubusercontent.com/factbook/factbook.json/master/europe/gm.json")
        == "gm"
    )
    assert ad.resolve_url("https://evil.example/europe/gm.json") is None
    assert len(http.calls) == 1
    for bad in ("zz", "../x", ""):
        with pytest.raises(SourceError) as e:
            ad.get_work(bad)
        assert e.value.code == "not_found"


def test_epub_has_sections_as_chapters_and_no_markup_from_values(tmp_path: Path) -> None:
    ad, http = built(tmp_path)
    z = read(ad, "gm", tmp_path / "o.epub")
    assert z.infolist()[0].filename == "mimetype"
    assert z.read("mimetype") == b"application/epub+zip"
    for n in z.namelist():
        if n.endswith((".xhtml", ".opf", ".xml")):
            ET.fromstring(z.read(n))
    nav = z.read("OEBPS/nav.xhtml").decode()
    for section in ("Introduction", "Geography", "Government", "Economy"):
        assert section in nav
    body = "".join(z.read(n).decode() for n in z.namelist() if n.startswith("OEBPS/s"))
    assert "<h1>Geography</h1>" in body and "<h2>Location</h2>" in body and "<h3>total</h3>" in body
    assert "&lt;b&gt;" not in body and "&lt;strong" not in body and "&lt;p&gt;" not in body
    assert "note:" in body and "Berlin" in body
    about = z.read("OEBPS/title.xhtml").decode()
    assert "February 2026" in about and "CC0" in about
    assert len(http.calls) == 1  # the book is built from the index


def test_hostile_values_are_text_only(tmp_path: Path) -> None:
    doc = {
        "Government": {
            "Country name": {"conventional short form": {"text": "A<script>x()</script> &amp; B"}}
        },
        "Ev<il>": {"f": {"text": "one<br><br><img src=x onerror=y>two &lt;0.1% <3\u0000"}},
    }
    ad, _ = make(tmp_path, tarball({"europe/xy.json": json.dumps(doc).encode()}))
    ad.start_build()
    assert ad.wait_built(10)
    assert ad.get_work("xy").title == "A & B"
    z = read(ad, "xy", tmp_path / "o.epub")
    body = "".join(z.read(n).decode() for n in z.namelist() if n.startswith("OEBPS/s"))
    assert "<p>one</p><p>two &lt;0.1% &lt;3</p>" in body
    assert "script" not in body and "onerror" not in body and "<il>" not in body
    for n in z.namelist():
        if n.endswith(".xhtml"):
            ET.fromstring(z.read(n))


@pytest.mark.parametrize(
    "body",
    [b"not a tarball", tarball({"README.md": b"x"}), tarball({"europe/gm.json": b"{"})],
)
def test_a_bad_download_is_unavailable_and_keeps_no_index(tmp_path: Path, body: bytes) -> None:
    ad, _ = make(tmp_path, body)
    ad.start_build()
    assert not ad.wait_built(10)
    with pytest.raises(SourceError) as e:
        ad.search("germany", 1, languages=["en"])
    assert e.value.code == "unavailable"
    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize("cap", ["FACTBOOK_PROFILE_MAX_BYTES", "FACTBOOK_UNPACKED_MAX_BYTES"])
def test_oversized_content_is_refused(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, cap: str) -> None:
    monkeypatch.setattr(defaults, cap, 100)
    ad, _ = make(tmp_path)
    ad.start_build()
    assert not ad.wait_built(10)


def test_book_file_rules(tmp_path: Path) -> None:
    ad, _ = built(tmp_path)
    ref = ad.book_file("gm")
    with pytest.raises(SourceError) as e:
        ad.fetch_book(ref, tmp_path / "a.epub", max_bytes=10, ticket=Ticket(Priority.VIEW))
    assert e.value.code == "too_large" and not (tmp_path / "a.epub").exists()
    bad = type(ref)(url="https://evil.example/europe/gm.json", format="epub")
    with pytest.raises(SourceError) as e:
        ad.fetch_book(bad, tmp_path / "a.epub", max_bytes=1 << 20, ticket=Ticket(Priority.VIEW))
    assert e.value.code == "forbidden_host"
    for call in (lambda: ad.latest(1), lambda: ad.fetch_cover("x", ticket=Ticket(Priority.VIEW))):
        with pytest.raises(SourceError) as e:
            call()
        assert e.value.code == "capability"


def test_a_search_in_another_language_downloads_nothing(tmp_path: Path) -> None:
    ad, http = make(tmp_path)
    assert ad.search("Estonia", 1, languages=["ar"]).items == ()
    assert http.calls == [] and not ad.catalog_building


def test_scratch_left_by_a_killed_build_is_removed_by_the_next(tmp_path: Path) -> None:
    _, http = make(tmp_path / "data")
    work = tmp_path / "cache" / "build" / "factbook"
    work.mkdir(parents=True)
    (work / "factbook_catalog.sqlite.tar.tmp.99").write_bytes(b"x")
    ad = FactbookAdapter(data_dir=tmp_path / "data", work_dir=work, http=http)
    assert ad.start_build() and ad.wait_built(10)
    assert list(work.iterdir()) == []


def test_a_damaged_index_is_built_again(tmp_path: Path) -> None:
    built(tmp_path)
    (index,) = tmp_path.glob("*.sqlite")
    index.write_bytes(b"not a database" * 100)
    ad, _ = make(tmp_path)
    with pytest.raises(SourceError) as e:
        ad.search("Estonia", 1, languages=["en"])
    assert e.value.code == "catalog_building"
    assert ad.wait_built(10) and keys(ad, "Germany") == ["gm"]
