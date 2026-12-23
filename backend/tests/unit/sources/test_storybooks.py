from __future__ import annotations

import zipfile
from pathlib import Path

import pytest

from oneshelf.reader.epub import parse_book, sanitize_xhtml
from oneshelf.settings import defaults
from oneshelf.sources.base import FileRef, Priority, SourceError, Ticket
from oneshelf.sources.governor import check_caps
from oneshelf.sources.storybooks import StorybooksAdapter
from tests.fakes.source_http import FakeResponse, FakeSourceHttp

FIX = Path(__file__).resolve().parents[2] / "fixtures" / "sources" / "storybooks"
RAW = "https://raw.githubusercontent.com/global-asp"
INDEX = {
    lang: f"{RAW}/storybooks-{name}/master/index.html" for lang, name in (("ar", "arabic"), ("en", "english"))
}
STORY = {
    lang: f"{RAW}/storybooks-{name}/master/stories/{lang}/"
    for lang, name in (("ar", "arabic"), ("en", "english"))
}
IMAGES = f"{RAW}/gsn-imagebank/master"
AR_0087 = f"{STORY['ar']}0087/index.html"
EN_0087 = f"{STORY['en']}0087/index.html"


def title_in(name: str) -> str:
    """The title exactly as the fixture spells it: the order of the vowel marks must not be changed."""
    text = (FIX / name).read_text(encoding="utf-8")
    return text.split('<span class="def">', 1)[1].split("</span>", 1)[0]


AR_TITLE = title_in("story-ar-0087.html")
_AR = (FIX / "story-ar-0087.html").read_text(encoding="utf-8")
AR_PAGE_2 = _AR.split('level1-txt def"><h3>', 1)[1].split("</h3>", 1)[0].strip()


def page(name: str) -> FakeResponse:
    return FakeResponse.from_file(FIX / name, "text/plain")


def jpeg() -> FakeResponse:
    return FakeResponse.from_file(FIX / "page.jpg", "image/jpeg")


def routes() -> dict[tuple[str, str], FakeResponse]:
    out = {("GET", INDEX[lang]): page(f"index-{lang}.html") for lang in INDEX}
    out[("GET", AR_0087)] = page("story-ar-0087.html")
    out[("GET", EN_0087)] = page("story-en-0087.html")
    out[("GET", f"{STORY['ar']}0002/index.html")] = page("story-ar-0002.html")
    for story in ("0087", "0002"):
        for n in (1, 2, 3):
            out[("GET", f"{IMAGES}/{story}/{n:02d}.jpg")] = jpeg()
    return out


class Clock:
    now = 1000.0

    def __call__(self) -> float:
        return self.now


def make(
    extra: dict[tuple[str, str], FakeResponse] | None = None, clock: Clock | None = None
) -> tuple[StorybooksAdapter, FakeSourceHttp]:
    a = StorybooksAdapter(clock=clock or Clock())
    http = FakeSourceHttp({**routes(), **(extra or {})}, classes=a.host_classes)
    a.bind_http(http)
    return a, http


def code(fn) -> str:  # type: ignore[no-untyped-def]
    with pytest.raises(SourceError) as e:
        fn()
    return e.value.code


def html_response(name: str, old: str, new: str) -> FakeResponse:
    text = (FIX / name).read_text(encoding="utf-8")
    assert old in text
    return FakeResponse(body=text.replace(old, new).encode(), media_type="text/plain")


def ticket() -> Ticket:
    return Ticket(Priority.INTERACTIVE)


def test_info_and_budgets() -> None:
    a, http = make()
    assert a.info.capabilities == {"search", "work", "catalog", "book_file"}
    assert a.info.languages == ("ar", "en") and a.info.book_format == "epub"
    assert defaults.STORYBOOKS_HOSTS == ("raw.githubusercontent.com",)
    check_caps("storybooks", a.host_classes)
    a.search("read", 1, languages=["en"])
    assert http.calls[0].host_classes == ("site",)


def test_search_both_languages_without_harakat() -> None:
    a, http = make()
    (hit,) = a.search("احب ان اقرا", 1, languages=["ar", "en"]).items
    assert hit.source_key == "0087" and hit.title == AR_TITLE
    assert hit.alt_titles == ("I like to read!",)
    assert hit.languages == ("ar", "en") and hit.content_type == "book"
    assert hit.cover_url == f"{IMAGES}/0087/01.jpg"
    assert hit.source_url == "https://global-asp.github.io/storybooks-arabic/stories/ar/0087/"
    assert hit.description == "المستوى 1"
    assert [x.source_key for x in a.search("like to read", 1, languages=["en"]).items] == ["0087"]
    assert [c.url for c in http.calls] == [INDEX["ar"], INDEX["en"]]  # kept in memory
    assert a.search("احب", 1, languages=["fr"]).items == ()
    assert a.search("  ", 1, languages=["ar"]).items == ()


def test_search_pages(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(defaults, "STORYBOOKS_SEARCH_PAGE_SIZE", 1)
    a, _ = make()
    first = a.search("ا", 1, languages=["ar"])
    assert len(first.items) == 1 and first.next_page == 2


def test_one_index_unusable_keeps_the_other_and_retries_soon() -> None:
    clock = Clock()
    a, http = make({("GET", INDEX["en"]): FakeResponse(status=500)}, clock)
    (hit,) = a.search("احب", 1, languages=["ar"]).items
    assert hit.languages == ("ar",) and hit.alt_titles == ()
    http.add("GET", INDEX["en"], page("index-en.html"))
    clock.now += 601
    assert a.search("احب", 1, languages=["ar"]).items[0].languages == ("ar", "en")


def test_stale_catalogue_serves_when_the_refresh_fails() -> None:
    clock = Clock()
    a, http = make(clock=clock)
    a.search("احب", 1, languages=["ar"])
    for url in INDEX.values():
        http.add("GET", url, FakeResponse(body=b"<html></html>", media_type="text/plain"))
    clock.now += defaults.STORYBOOKS_CATALOG_TTL_S + 1
    assert a.search("احب", 1, languages=["ar"]).items[0].languages == ("ar", "en")


def test_no_index_at_all_is_an_error() -> None:
    a, _ = make({("GET", u): FakeResponse(status=500) for u in INDEX.values()})
    assert code(lambda: a.search("احب", 1, languages=["ar"])) == "unavailable"


def test_work_credits_and_licence_from_the_story_page() -> None:
    a, _ = make()
    w = a.get_work("0087")
    assert w.title == AR_TITLE and w.creator == "Letta Machoga"
    assert w.reading_direction == "auto"
    assert "رسمة بواسطة: Wiehan de Jager" in (w.description or "")
    assert "بترجمة: Hanadi Traifeh, Maaouia Haj Mabrouk" in (w.description or "")
    assert "CC BY 3.0" in (w.description or "") and "المستوى 1" in (w.description or "")
    assert "CC BY-NC 3.0" in (a.get_work("0002").description or "")


def test_units_per_language() -> None:
    a, _ = make()
    for lang in ("ar", "en"):
        (u,) = a.list_units("0087", lang).units
        assert u.source_key == f"0087-{lang}" and u.unit_type == "one_shot"
        assert u.availability == "available"
    assert a.list_units("0087", "fr").units == ()
    assert code(lambda: a.get_work("9999")) == "not_found"
    assert code(lambda: a.get_work("../x")) == "not_found"
    assert code(lambda: a.latest(1)) == "capability"


def test_book_file_needs_no_request() -> None:
    a, http = make()
    assert a.book_file("0087-en") == FileRef(url=EN_0087, format="epub")
    assert http.calls == []
    assert code(lambda: a.book_file("0087-fr")) == "not_found"


def build(a: StorybooksAdapter, tmp_path: Path, unit: str) -> Path:
    dest = tmp_path / f"{unit}.epub"
    size = a.fetch_book(a.book_file(unit), dest, max_bytes=10_000_000, ticket=ticket())
    assert size == dest.stat().st_size
    return dest


def test_arabic_epub_is_rtl_with_the_vowelled_text_and_credit(tmp_path: Path) -> None:
    a, http = make()
    dest = build(a, tmp_path, "0087-ar")
    with zipfile.ZipFile(dest) as z:
        man = parse_book(z)
        docs = [z.read(s["path"]).decode() for s in man["spine"]]
        shown = sanitize_xhtml(
            docs[1],
            unit_id="u",
            index=1,
            item_dir="OEBPS",
            lang=man["language"],
            direction=man["direction"],
            resources=man["resources"],
            spine_index={},
        )
    assert man["direction"] == "rtl" and man["language"] == "ar"
    assert man["title"] == AR_TITLE
    assert len(docs) == 4 and len(man["resources"]) == 3  # cover, two pages, credits
    assert f"<p>{AR_PAGE_2}</p>" in docs[1]
    assert "/book/res/OEBPS/img/02.jpg" in shown
    assert "Letta Machoga" in docs[-1] and "Catherine" not in docs[-1]
    assert "https://creativecommons.org/licenses/by/3.0/" in docs[-1]
    assert "global-asp.github.io/storybooks-arabic/stories/ar/0087/" in docs[-1]
    assert [c.url for c in http.calls] == [AR_0087] + [f"{IMAGES}/0087/{n:02d}.jpg" for n in (1, 2, 3)]


def test_english_epub_is_ltr(tmp_path: Path) -> None:
    a, _ = make()
    with zipfile.ZipFile(build(a, tmp_path, "0087-en")) as z:
        man = parse_book(z)
        text = z.read(man["spine"][1]["path"]).decode()
    assert man["direction"] == "ltr" and man["language"] == "en"
    assert "I like to read." in text and text.count("<p>") == 1  # the parallel-language copy is not doubled


def fetch(a: StorybooksAdapter, tmp_path: Path, max_bytes: int = 10_000_000, t: Ticket | None = None) -> str:
    dest = tmp_path / "b.epub"
    got = code(lambda: a.fetch_book(a.book_file("0087-ar"), dest, max_bytes=max_bytes, ticket=t or ticket()))
    assert not dest.exists()
    return got


@pytest.mark.parametrize(
    ("old", "new"),
    [
        ("creativecommons.org/licenses/by/3.0/deed.ar", "example.org/all-rights-reserved"),
        ("creativecommons.org/licenses/by/3.0/deed.ar", "creativecommons.org/licenses/by-nd/4.0/"),
        ("gsn-imagebank/master/0087/02.jpg", "gsn-imagebank/master/../../x/y.jpg"),
        (
            "https://raw.githubusercontent.com/global-asp/gsn-imagebank/master/0087/02.jpg",
            "https://evil.test/2.jpg",
        ),
        ('id="text01"', 'id="nothing"'),
    ],
)
def test_bad_story_page_is_refused(tmp_path: Path, old: str, new: str) -> None:
    a, _ = make({("GET", AR_0087): html_response("story-ar-0087.html", old, new)})
    assert fetch(a, tmp_path) == "parse_error"


def test_bad_images_and_caps(tmp_path: Path) -> None:
    a, _ = make({("GET", f"{IMAGES}/0087/02.jpg"): FakeResponse(body=b"<html>no</html>")})
    assert fetch(a, tmp_path) == "parse_error"
    a, _ = make()
    assert fetch(a, tmp_path, max_bytes=1000) == "too_large"
    stop = Ticket(Priority.BACKGROUND, should_abort=lambda: True)
    assert fetch(a, tmp_path, t=stop) == "preempted"


def test_fetch_book_and_cover_only_take_own_urls(tmp_path: Path) -> None:
    a, http = make()
    for url in (
        "https://evil.test/x",
        AR_0087 + "?x=1",
        f"{RAW}/storybooks-arabic/master/stories/en/0087/index.html",
    ):
        ref = FileRef(url=url, format="epub")
        assert code(lambda ref=ref: a.fetch_book(ref, tmp_path / "x", max_bytes=1000, ticket=ticket())) == (
            "forbidden_host"
        )
    assert code(
        lambda: a.fetch_book(FileRef(AR_0087, "pdf"), tmp_path / "x", max_bytes=1, ticket=ticket())
    ) == ("capability")
    assert code(lambda: a.fetch_cover("https://evil.test/c.jpg", ticket=ticket())) == "forbidden_host"
    assert http.calls == []
    assert a.fetch_cover(f"{IMAGES}/0087/01.jpg", ticket=ticket()).data[:2] == b"\xff\xd8"


def test_resolve_url() -> None:
    a, _ = make()
    base = "https://global-asp.github.io"
    assert a.resolve_url(f"{base}/storybooks-arabic/stories/ar/0087/") == "0087"
    assert a.resolve_url(f" {base}/storybooks-english/stories/en/0002 ") == "0002"
    assert a.resolve_url(AR_0087) == "0087"
    assert a.resolve_url("https://example.org/stories/ar/0087/") is None
    assert a.resolve_url(f"{base}/storybooks-arabic/stories/ar/level1") is None
