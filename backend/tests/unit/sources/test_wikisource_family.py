"""The wiki family: one adapter for Wikisource, Wikibooks, Wikiquote and Wikiversity in several
languages (Arabic
Wikisource's own tests are in test_wikisource*.py). Fixtures are hand-made, except Wikiversity's (trimmed from the real exports)."""

from __future__ import annotations

import bz2
import hashlib
import sqlite3
import threading
import time
import zipfile
import zlib
from collections.abc import Iterator
from contextlib import closing, contextmanager
from pathlib import Path

import pytest

from oneshelf.reader.books import validate_epub
from oneshelf.settings import defaults
from oneshelf.sources.arwikibooks import ArWikibooksAdapter
from oneshelf.sources.arwikiquote import ArWikiquoteAdapter
from oneshelf.sources.arwikiversity import ArWikiversityAdapter
from oneshelf.sources.base import Priority, SourceError, Ticket
from oneshelf.sources.dewikisource import DeWikisourceAdapter
from oneshelf.sources.enwikibooks import EnWikibooksAdapter
from oneshelf.sources.enwikiquote import EnWikiquoteAdapter
from oneshelf.sources.enwikisource import EnWikisourceAdapter
from oneshelf.sources.enwikiversity import EnWikiversityAdapter
from oneshelf.sources.eswikisource import EsWikisourceAdapter
from oneshelf.sources.fawikisource import FaWikisourceAdapter
from oneshelf.sources.governor import check_caps
from oneshelf.sources.itwikisource import ItWikisourceAdapter
from oneshelf.sources.registry_core import StubAdapter
from oneshelf.sources.trwikisource import TrWikisourceAdapter
from oneshelf.sources.urwikisource import UrWikisourceAdapter
from oneshelf.sources.wikisource import WikisourceAdapter, transclude
from tests.fakes.source_http import FakeResponse, FakeSourceHttp

FX = Path(__file__).resolve().parents[2] / "fixtures" / "sources" / "wikisource"
RUN = "2026-12-01"
I = Ticket(Priority.INTERACTIVE)  # noqa: E741
CASES = [
    (EnWikisourceAdapter, "enwikisource", "export_enwikisource.xml", "en", "ltr"),
    (EnWikibooksAdapter, "enwikibooks", "export_enwikibooks.xml", "en", "ltr"),
    (ArWikibooksAdapter, "arwikibooks", "export_arwikibooks.xml", "ar", "rtl"),
    (ArWikiversityAdapter, "arwikiversity", "export_arwikiversity.xml", "ar", "rtl"),
    (EnWikiversityAdapter, "enwikiversity", "export_enwikiversity.xml", "en", "ltr"),
]
# the Wikisources of the other languages: (class, id, language, direction, search word, scanned text)
SOURCES = [
    (EsWikisourceAdapter, "eswikisource", "es", "ltr", "faro", "La noche cae despacio"),
    (DeWikisourceAdapter, "dewikisource", "de", "ltr", "leuchtturm", "Der Abend sinkt langsam"),
    (ItWikisourceAdapter, "itwikisource", "it", "ltr", "citta", "La sera scende piano"),
    (FaWikisourceAdapter, "fawikisource", "fa", "rtl", "چراغ", "شب آرام"),
    (TrWikisourceAdapter, "trwikisource", "tr", "ltr", "kulesi", "Akşam kulenin"),
    (UrWikisourceAdapter, "urwikisource", "ur", "rtl", "مینار", "شام آہستہ"),
]
QUOTES = [
    (ArWikiquoteAdapter, "arwikiquote", "ar", "rtl", "الصبر", "الصبر مفتاح", "من انتظر الفجر"),
    (EnWikiquoteAdapter, "enwikiquote", "en", "ltr", "patience", "Patience opens", "Who waits for dawn"),
]
CASES += [(c, sid, f"export_{sid}.xml", lang, d) for c, sid, lang, d, *_ in [*SOURCES, *QUOTES]]
QUERIES = {
    "enwikisource": "lantern road",
    "enwikibooks": "garden",
    "arwikibooks": "الفلك",
    "arwikiversity": "هندسة",
    "enwikiversity": "korea",
    **{case[1]: case[4] for case in [*SOURCES, *QUOTES]},
}


# read before the fixture below sets them to 0
_MIN_FREE = {
    k.removesuffix("_MIN_FREE_BYTES"): v for k, v in vars(defaults).items() if k.endswith("_MIN_FREE_BYTES")
}


@pytest.fixture(autouse=True)
def _tiny_texts(monkeypatch: pytest.MonkeyPatch) -> None:
    for _, sid, *_rest in CASES:
        monkeypatch.setattr(defaults, f"{sid.upper()}_MIN_FREE_BYTES", 0)
    monkeypatch.setattr(defaults, "WIKISOURCE_MIN_TEXT_CHARS", 10)


def routes(db: str, fixture: str) -> dict[tuple[str, str], FakeResponse]:
    base = f"https://dumps.wikimedia.org/other/mediawiki_content_current/{db}/"
    name = f"{db}-{RUN}-p1p200.xml.bz2"
    data = bz2.compress((FX / fixture).read_bytes())
    sums = f"{hashlib.sha256(data).hexdigest()}  {name}\n"
    return {
        ("GET", base): FakeResponse(f'<a href="{RUN}/">x</a>'.encode(), media_type="text/html"),
        ("GET", f"{base}{RUN}/xml/bzip2/SHA256SUMS"): FakeResponse(sums.encode(), media_type="text/plain"),
        ("GET", f"{base}{RUN}/xml/bzip2/{name}"): FakeResponse(data, media_type="application/x-bzip2"),
    }


def built(cls: type[WikisourceAdapter], db: str, fixture: str, data_dir: Path) -> WikisourceAdapter:
    http = FakeSourceHttp(routes(db, fixture), classes=cls().host_classes)
    ad = cls(data_dir=data_dir, http=http)
    ad.start_build()
    assert ad.wait_built(10)
    return ad


def keys(ad: WikisourceAdapter, q: str, lang: str) -> list[str]:
    return [i.source_key for i in ad.search(q, 1, languages=[lang]).items]


def book(ad: WikisourceAdapter, query: str, lang: str, dest: Path) -> dict[str, str]:
    [key] = keys(ad, query, lang)
    unit = ad.list_units(key, lang).units[0]
    ad.fetch_book(ad.book_file(unit.source_key), dest, max_bytes=defaults.BOOK_MAX_BYTES, ticket=I)
    validate_epub(dest)
    with zipfile.ZipFile(dest) as z:
        return {n: z.read(n).decode() for n in z.namelist() if n.startswith("OEBPS/")}


def text_of(files: dict[str, str]) -> str:
    return "".join(v for n, v in sorted(files.items()) if n.startswith("OEBPS/s"))


@pytest.mark.parametrize(("cls", "sid", "fixture", "lang", "direction"), CASES)
def test_info_index_and_epub_language(
    cls: type[WikisourceAdapter], sid: str, fixture: str, lang: str, direction: str, tmp_path: Path
) -> None:
    a = cls()
    assert not isinstance(a, StubAdapter)
    assert a.info.id == sid and a.info.languages == (lang,) and a.info.book_format == "epub"
    latest = {"latest"} if lang in defaults.WIKI_LATEST_BUILD_LANGUAGES else set()
    assert a.info.capabilities == {"search", "work", "catalog", "book_file"} | latest
    check_caps(sid, a.host_classes)
    ad = built(cls, sid, fixture, tmp_path)
    assert (tmp_path / f"{sid}_catalog.sqlite").exists()
    assert not list(tmp_path.rglob("*.bz2*"))
    assert ad.search("x", 1, languages=["fa"]).items == ()
    query = QUERIES[sid]
    [item] = ad.search(query, 1, languages=[lang]).items
    assert item.original_language == lang and item.source_url is not None
    host = f"{lang}.{sid[2:]}.org"
    assert item.source_url.startswith(f"https://{host}/wiki/")
    assert ad.resolve_url(item.source_url) == item.source_key
    assert ad.get_work(item.source_key).reading_direction == direction
    files = book(ad, query, lang, tmp_path / "b.epub")
    opf = files["OEBPS/content.opf"]
    assert f"<dc:language>{lang}</dc:language>" in opf and f'dir="{direction}"' in opf
    assert f'page-progression-direction="{direction}"' in opf and f"urn:{sid}:" in opf
    assert f'lang="{lang}" xml:lang="{lang}" dir="{direction}"' in files["OEBPS/s0001.xhtml"]


def test_english_wikisource_scans_order_templates_and_namespaces(tmp_path: Path) -> None:
    ad = built(EnWikisourceAdapter, "enwikisource", "export_enwikisource.xml", tmp_path)
    assert ad.index_count() == 2  # no versions list, portal, author or index page
    [item] = ad.search("lantern road", 1, languages=["en"]).items
    assert item.creator == "Ada Quill"
    text = text_of(book(ad, "lantern road", "en", tmp_path / "l.epub"))
    assert "The first chapter opens at dusk near the lighthouse" in text
    assert "where Mara waited. teh end." in text
    assert "RUNNING HEAD" not in text
    assert text.index("Chapter I<") < text.index("Chapter II<")
    assert "Source: Wikisource, CC BY-SA 4.0." in text
    poem = text_of(book(ad, "harbour song", "en", tmp_path / "p.epub"))
    assert "<p>The tide comes in at seven</p><p>and leaves again by nine</p>" in poem


@pytest.mark.parametrize(("cls", "sid", "lang", "direction", "query", "scanned"), SOURCES)
def test_localized_page_namespace_is_read_from_siteinfo(
    cls: type[WikisourceAdapter],
    sid: str,
    lang: str,
    direction: str,
    query: str,
    scanned: str,
    tmp_path: Path,
) -> None:
    ad = built(cls, sid, f"export_{sid}.xml", tmp_path)
    assert ad.index_count() == 1  # the leaf is not a work
    text = text_of(book(ad, query, lang, tmp_path / "b.epub"))
    assert scanned in text and "CABECERA" not in text
    assert "Oculta" not in text  # the localized category link is not text
    assert ("،" if direction == "rtl" else ",") + " CC BY-SA 4.0." in text


@pytest.mark.parametrize(("cls", "sid", "lang", "direction", "query", "first", "templated"), QUOTES)
def test_wikiquote_page_of_quotes_is_one_work(
    cls: type[WikisourceAdapter],
    sid: str,
    lang: str,
    direction: str,
    query: str,
    first: str,
    templated: str,
    tmp_path: Path,
) -> None:
    ad = built(cls, sid, f"export_{sid}.xml", tmp_path)
    assert ad.index_count() == 1
    text = text_of(book(ad, query, lang, tmp_path / "q.epub"))
    assert first in text and templated in text
    assert "تصنيف" not in text and "Virtues" not in text


def test_roman_numbered_parts_sort_by_value_without_links(tmp_path: Path) -> None:
    from oneshelf.sources.wikisource import catalog_index

    titles = ["Book/Chapter IX", "Book/Chapter V", "Book/Chapter II", "Book/Chapter XI"]
    assert sorted(titles, key=lambda t: catalog_index.natural_key(t, roman=True)) == [
        "Book/Chapter II",
        "Book/Chapter V",
        "Book/Chapter IX",
        "Book/Chapter XI",
    ]


def test_wikibooks_group_subpages_and_choose_namespaces(tmp_path: Path) -> None:
    ad = built(EnWikibooksAdapter, "enwikibooks", "export_enwikibooks.xml", tmp_path)
    assert ad.index_count() == 2  # no recipe, nothing from namespace 104
    assert keys(ad, "planets", "en") and not keys(ad, "bread", "en") and not keys(ad, "stray", "en")
    text = text_of(book(ad, "garden", "en", tmp_path / "g.epub"))
    assert text.index("Good soil holds") < text.index("Water early")
    assert "Printable copy" not in text
    assert "Source: Wikibooks, CC BY-SA 4.0." in text


def test_arabic_wikibooks_book_is_rtl_and_ordered_by_the_top_page(tmp_path: Path) -> None:
    ad = built(ArWikibooksAdapter, "arwikibooks", "export_arwikibooks.xml", tmp_path)
    text = text_of(book(ad, "الفلك", "ar", tmp_path / "a.epub"))
    assert text.index("الشمس نجم") < text.index("القمر تابع")
    assert "المصدر: ويكي الكتب، CC BY-SA 4.0." in text


def test_arabic_wikiversity_course_is_one_book_in_the_course_pages_order(tmp_path: Path) -> None:
    ad = built(ArWikiversityAdapter, "arwikiversity", "export_arwikiversity.xml", tmp_path)
    assert ad.index_count() == 1
    text = text_of(book(ad, "هندسة", "ar", tmp_path / "a.epub"))
    assert text.index("فرع من فروع الهندسة المدنية") < text.index("أحجام المرور")
    assert "المصدر: ويكي الجامعة، CC BY-SA 4.0." in text


def test_english_wikiversity_course_is_one_book_and_is_credited(tmp_path: Path) -> None:
    ad = built(EnWikiversityAdapter, "enwikiversity", "export_enwikiversity.xml", tmp_path)
    assert ad.index_count() == 1
    text = text_of(book(ad, "korea", "en", tmp_path / "k.epub"))
    assert text.index("Prehistoric Era") < text.index("ancient Korean kingdom")
    assert "Source: Wikiversity, CC BY-SA 4.0." in text


def test_index_size_limit_stops_adding_works(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(defaults, "ENWIKISOURCE_INDEX_MAX_BYTES", 1)
    ad = built(EnWikisourceAdapter, "enwikisource", "export_enwikisource.xml", tmp_path)
    assert ad.index_count() == 1


def test_each_project_has_its_own_limits() -> None:
    assert defaults.ENWIKISOURCE_EXPORT_MAX_BYTES > 3_339_225_450  # the larger part seen 2026-12
    assert defaults.ENWIKISOURCE_XML_MAX_BYTES > defaults.WIKISOURCE_XML_MAX_BYTES
    assert defaults.ENWIKISOURCE_EXPANDED_TOTAL_MAX_BYTES > defaults.WIKISOURCE_EXPANDED_TOTAL_MAX_BYTES
    assert defaults.GiB == defaults.WIKISOURCE_EXPORT_MAX_BYTES
    # above the compressed size of the whole export (research 2026-12), so above any one part
    sizes_mb = {"es": 262, "de": 615, "it": 464, "fa": 49, "tr": 27, "ur": 11}
    for lang, mb in sizes_mb.items():
        prefix = f"{lang.upper()}WIKISOURCE"
        assert getattr(defaults, f"{prefix}_EXPORT_MAX_BYTES") > mb * 1_000_000
        assert getattr(defaults, f"{prefix}_XML_MAX_BYTES") >= 10 * mb * 1_000_000
    free = [_MIN_FREE[f"{lang.upper()}WIKISOURCE"] for lang in ("de", "it", "es", "ur")]
    assert free == sorted(free, reverse=True) and len(set(free)) == 4


def test_the_wiki_ids_download_one_file_at_a_time(tmp_path: Path) -> None:
    active, peak = [0], [0]
    guard = threading.Lock()

    def slow(ad: WikisourceAdapter, http: FakeSourceHttp) -> None:
        real = http.download

        def download(url: str, dest: Path, **kw: object) -> int:
            with guard:
                active[0] += 1
                peak[0] = max(peak[0], active[0])
            time.sleep(0.1)
            try:
                return real(url, dest, **kw)  # type: ignore[arg-type]
            finally:
                with guard:
                    active[0] -= 1

        http.download = download  # type: ignore[method-assign]

    adapters = []
    for cls, sid, fixture, _, _ in CASES:
        http = FakeSourceHttp(routes(sid, fixture), classes=cls().host_classes)
        ad = cls(data_dir=tmp_path, http=http)
        slow(ad, http)
        adapters.append(ad)
    for ad in adapters:
        ad.start_build()
    assert all(ad.wait_built(10) for ad in adapters)
    assert peak == [1]


def test_closing_while_waiting_for_the_download_lock_stops(tmp_path: Path) -> None:
    from oneshelf.sources.wikisource import catalog_index

    http = FakeSourceHttp(
        routes("arwikibooks", "export_arwikibooks.xml"), classes=ArWikibooksAdapter().host_classes
    )
    ad = ArWikibooksAdapter(data_dir=tmp_path, http=http)
    with catalog_index.DOWNLOAD_LOCK:
        ad.start_build()
        time.sleep(0.05)
        ad.close()
        assert not ad._idx().building  # noqa: SLF001
    assert http.calls == []


def test_foreign_pages_are_refused(tmp_path: Path) -> None:
    from oneshelf.sources.base import FileRef

    ad = built(EnWikibooksAdapter, "enwikibooks", "export_enwikibooks.xml", tmp_path)
    ref = FileRef(url="https://ar.wikibooks.org/wiki/x", format="epub")
    with pytest.raises(SourceError) as e:
        ad.fetch_book(ref, tmp_path / "x.epub", max_bytes=1000, ticket=I)
    assert e.value.code == "forbidden_host"


def test_words_that_only_start_like_a_roman_number_are_left_alone() -> None:
    from oneshelf.sources.wikisource import catalog_index

    for title in ("Lantern", "Xylophone", "Vale of Ink", "Iron"):
        assert catalog_index.natural_key(title, roman=True) == [title]
    assert catalog_index.natural_key("Part XL", roman=True) == ["Part ", 40, ""]


def test_latest_does_not_start_a_download_for_other_languages(tmp_path: Path) -> None:
    from oneshelf.sources.eswikisource import EsWikisourceAdapter
    from tests.fakes.source_http import FakeSourceHttp

    a = EsWikisourceAdapter(data_dir=tmp_path)
    http = FakeSourceHttp({}, classes=a.host_classes)
    a.bind_http(http)
    assert a.latest(1).items == ()
    assert http.calls == []
    a.close()


@pytest.mark.parametrize(
    ("names", "text"),
    [
        (("Seite", "Page"), "{{Seite:x.djvu/1}}"),
        (("Página", "Page"), "{{ :página:x.djvu/1}}"),
        (("برگه", "Page"), "{{برگه:X.djvu/1}}"),
        (("Seite", "Page"), "{{Page:X.djvu/1}}"),
    ],
)
def test_a_page_named_in_the_wikis_own_language_is_put_in_place(names: tuple[str, ...], text: str) -> None:
    with _leaves({"X.djvu/1": "the leaf"}) as db:
        assert transclude.expand(db, f"before {text} after", names) == "before \nthe leaf\n after"
        assert transclude.expand(db, "{{Other:X.djvu/1}}", names) == "{{Other:X.djvu/1}}"
        assert transclude.expand(db, text, ()) == text  # a wiki without scans


def test_leaves_numbered_in_local_digits_are_found_in_order() -> None:
    # ProofreadPage writes page numbers in the digits of the wiki's language (fa: X.djvu/۱۰)
    with _leaves({"X.djvu/۲": "two", "X.djvu/۱۰": "ten", "X.djvu/9": "nine"}) as db:
        tag = '<pages index="X.djvu" from="۲" to="10" />'
        assert transclude.expand(db, tag, ("برگه",)).split() == ["two", "nine", "ten"]


def test_the_build_reads_plain_page_transclusions_of_its_own_wiki(tmp_path: Path) -> None:
    source = (FX / "export_dewikisource.xml").read_text(encoding="utf-8")
    tag = '&lt;pages index="Libro.djvu" from="1" to="1" /&gt;'
    assert tag in source
    (tmp_path / "plain.xml").write_text(source.replace(tag, "{{Seite:Libro.djvu/1}}"), encoding="utf-8")
    ad = built(DeWikisourceAdapter, "dewikisource", str(tmp_path / "plain.xml"), tmp_path / "data")
    text = text_of(book(ad, "leuchtturm", "de", tmp_path / "b.epub"))
    assert "Der Abend sinkt langsam" in text


@contextmanager
def _leaves(bodies: dict[str, str]) -> Iterator[sqlite3.Connection]:
    with closing(sqlite3.connect(":memory:")) as db:
        db.execute("CREATE TABLE scans (title TEXT PRIMARY KEY, body BLOB NOT NULL) WITHOUT ROWID")
        db.executemany(
            "INSERT INTO scans VALUES (?,?)", [(k, zlib.compress(v.encode())) for k, v in bodies.items()]
        )
        yield db
