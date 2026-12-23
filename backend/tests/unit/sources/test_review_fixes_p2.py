"""Code-review fixes: lazy-index races, request caps, disk checks, download claims and input hardening."""

from __future__ import annotations

import json
import shutil
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from oneshelf.settings import defaults
from oneshelf.sources import ganjoor, grisebouille
from oneshelf.sources.aozora import adapter as aozora
from oneshelf.sources.aozora.text import parse_work
from oneshelf.sources.base import Priority, SourceError, Ticket
from oneshelf.sources.ebookslibres import catalog_index as el_index
from oneshelf.sources.ebookslibres.opds import BOOK_ID
from oneshelf.sources.enwikisource import EnWikisourceAdapter
from oneshelf.sources.wikisource import adapter as wikisource
from tests.fakes.source_http import FakeResponse, FakeSourceHttp
from tests.unit.sources import test_ebookslibres as el
from tests.unit.sources import test_ganjoor as gj
from tests.unit.sources import test_islamhouse as ih
from tests.unit.sources import test_wikisource_family as wf


def _race(fn: Callable[[], Any]) -> list[Any]:
    out: list[Any] = []
    threads = [threading.Thread(target=lambda: out.append(fn())) for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(10)
    return out


def _slow(made: list[int]) -> type:
    class Slow:
        def __init__(self, *a: object, **kw: object) -> None:
            made.append(1)
            time.sleep(0.05)

        def close(self) -> None:
            pass

    return Slow


def test_aozora_index_is_made_once(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    made: list[int] = []
    monkeypatch.setattr(aozora, "CatalogIndex", _slow(made))
    ad = aozora.AozoraAdapter(data_dir=tmp_path, http=FakeSourceHttp({}))
    assert len({id(x) for x in _race(ad._idx)}) == 1 and len(made) == 1


def test_wikisource_index_is_made_once(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    made: list[int] = []
    monkeypatch.setattr(wikisource, "CatalogIndex", _slow(made))
    ad = wikisource.WikisourceAdapter(data_dir=tmp_path)
    ad._http = FakeSourceHttp({})
    assert len({id(x) for x in _race(ad._idx)}) == 1 and len(made) == 1


def test_ebookslibres_temporary_index_file_is_made_once(monkeypatch: pytest.MonkeyPatch) -> None:
    real = el_index.tempfile.TemporaryDirectory
    made: list[int] = []

    def slow(*a: Any, **kw: Any) -> Any:
        # tempfile is one module for the whole process: count only this index's directories, not those of a
        # background thread left over from another test
        if str(kw.get("prefix", "")).startswith("ebookslibres-"):
            made.append(1)
        time.sleep(0.05)
        return real(*a, **kw)

    monkeypatch.setattr(el_index.tempfile, "TemporaryDirectory", slow)
    idx = el_index.CatalogIndex(None, FakeSourceHttp({}))

    def write() -> Path | None:
        with idx._writer():
            pass
        return idx.path

    assert len(set(_race(write))) == 1 and len(made) == 1
    idx.close()


def test_ganjoor_reader_open_is_capped_but_a_download_is_not(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    assert defaults.GANJOOR_OPEN_MAX_REQUESTS <= 40
    monkeypatch.setattr(defaults, "GANJOOR_OPEN_MAX_REQUESTS", 2)
    a, http = gj.make()
    with pytest.raises(SourceError) as e:
        gj.fetch(a, "c1666", tmp_path)
    assert e.value.code == "too_large" and len(http.calls) == 2
    gj.fetch(a, "c1666", tmp_path, Ticket(Priority.BACKGROUND))


def test_ganjoor_malformed_items_are_skipped(tmp_path: Path) -> None:
    a, http = gj.make()
    junk = [1, "x", None, [2]]
    http.add("GET", gj.POETS, FakeResponse.json([*junk, {"id": "1", "rootCatId": [], "nickname": {}}]))
    http.add("GET", gj.BOOKS, FakeResponse.json([*junk, {"id": 25, "name": "کتاب", "poetId": "x"}]))
    assert [r.source_key for r in a.search("کتاب", 1, languages=()).items] == ["c25"]
    cat = {
        "cat": {
            "title": "t",
            "children": junk,
            "poems": [*junk, {"id": "x", "excerpt": 3, "mainSections": junk}],
        },
        "poet": junk,
    }
    http.add("GET", gj.full_url(25), FakeResponse.json(cat))
    with pytest.raises(SourceError) as e:
        gj.fetch(a, "c25", tmp_path)
    assert e.value.code == "not_found"


@pytest.mark.parametrize(
    ("pattern", "value"),
    [
        (BOOK_ID, "123"),
        (aozora._KEY, "000123"),
        (aozora._WORK_PATH, "/cards/000001/card1.html"),
        (ganjoor._KEY, "c1"),
        (ganjoor._PATH, "/hafez"),
        (ganjoor._FILE_URL, ganjoor._full_url(1)),
        (ganjoor._COVER_PATH, "/api/ganjoor/poet/image/hafez.png"),
        (grisebouille._POST_SLUG, "slug"),
    ],
)
def test_patterns_reject_a_trailing_newline(pattern: Any, value: str) -> None:
    assert pattern.match(value) and not pattern.match(value + "\n")


def test_aozora_text_loses_control_characters() -> None:
    page = '<html><body><div class="main_text">a\x01b&#2;c<br/><h4>d\x1fe</h4></div></body></html>'
    blocks = parse_work(page)
    text = "".join(b.html + b.text for b in blocks)
    assert "abc" in text and "de" in text
    assert not any(ord(c) < 32 and c not in "\t\n\r" for c in text)


def test_islamhouse_walk_failure_does_not_mark_the_source_down() -> None:
    ad, http = ih.make()
    http.fail(_list_url("ar", 1), "connect")
    with pytest.raises(SourceError):
        ad.search("الله", 1, languages=("ar",))
    ad.wait_for_index(10)
    assert ad.status() == ("ok", None)


def _list_url(lang: str, page: int) -> str:
    from oneshelf.sources.islamhouse import _list_url as url

    return url(lang, page)


def test_wikisource_build_needs_free_disk_space(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    assert 28 * defaults.GiB == defaults.ENWIKISOURCE_MIN_FREE_BYTES
    assert 2 * defaults.GiB == defaults.WIKISOURCE_MIN_FREE_BYTES
    free = [0]
    monkeypatch.setattr(shutil, "disk_usage", lambda p: shutil._ntuple_diskusage(10**15, 0, free[0]))
    http = FakeSourceHttp(wf.routes("enwikisource", "export_enwikisource.xml"))
    ad = EnWikisourceAdapter(data_dir=tmp_path, http=http)
    ad.start_build()
    assert not ad.wait_built(10)
    assert not any("bz2" in c.url and "SHA256" not in c.url for c in http.calls)
    with pytest.raises(SourceError) as e:
        ad.search("a", 1, languages=("en",))
    assert e.value.code == "unavailable" and e.value.retry_after


def test_ebookslibres_claims_count_successful_downloads_and_survive_a_restart(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(defaults, "EBOOKSLIBRES_DOWNLOADS_PER_DAY", 1)
    other = f"{el.ORIGIN}/newsendbook.php?id=611&format=epub"
    book = FakeResponse((el.FX / "book.epub").read_bytes())
    ad, http = el.built(tmp_path, extra={("GET", other): book})
    dest = tmp_path / "b.epub"
    http.add("GET", el.EPUB, FakeResponse(b"<html>no</html>", media_type="text/html"))
    with pytest.raises(SourceError):
        ad.fetch_book(ad.book_file("23"), dest, max_bytes=10_000, ticket=el.I)
    before = (tmp_path / "ebookslibres_catalog.sqlite").stat().st_mtime_ns
    ad.fetch_book(ad.book_file("611"), dest, max_bytes=10_000, ticket=el.I)  # the failure did not count
    assert (tmp_path / "ebookslibres_catalog.sqlite").stat().st_mtime_ns == before
    ad.close()
    assert list(json.loads((tmp_path / "ebookslibres_downloads.json").read_text())) == ["611"]
    ad, _ = el.make(tmp_path)
    with pytest.raises(SourceError) as e:
        ad.fetch_book(ad.book_file("23"), dest, max_bytes=10_000, ticket=el.I)
    assert e.value.code == "rate_limited"


def test_ebookslibres_rebind_closes_the_old_index(tmp_path: Path) -> None:
    ad, http = el.make(tmp_path)
    old = ad._idx()
    ad.bind_http(http)
    assert old._stop.is_set() and ad._idx() is not old
