"""A build that stops (shutdown, restart, failure) continues from its checkpoints."""

from __future__ import annotations

import bz2
import hashlib
import sqlite3
from contextlib import closing
from pathlib import Path
from typing import Any
from xml.sax.saxutils import escape

import pytest

from oneshelf.settings import defaults
from oneshelf.sources.base import SourceError
from oneshelf.sources.wikisource import WikisourceAdapter, export, transclude
from oneshelf.sources.wikisource import catalog_index as ci
from oneshelf.sources.wikisource.catalog_index import CatalogIndex
from tests.fakes.source_http import FakeResponse, FakeSourceHttp

BASE = "https://dumps.wikimedia.org/other/mediawiki_content_current/arwikisource/"
TEXT = "نص طويل من كتاب مبتكر للاختبار فقط. " * 3


def _xml(pages: list[tuple[int, int, str, str]]) -> bytes:
    body = "".join(
        f"<page><title>{t}</title><ns>{ns}</ns><id>{i}</id><revision><text>{escape(x)}</text></revision></page>"
        for i, ns, t, x in pages
    )
    return bz2.compress(f"<mediawiki>{body}</mediawiki>".encode())


def _parts(run: str) -> dict[str, bytes]:
    first = [(i, 0, f"كتاب {i:02d}", TEXT + str(i)) for i in range(1, 8)]
    first += [
        (8, 0, "ديوان", "[[/أ]]\n[[/ب]]"),
        (9, 0, "ديوان/ب", TEXT),
        (10, 0, "ديوان/أ", TEXT),
        (11, 0, "ممسوح", '<pages index="x.pdf" from="1" to="2" />'),
    ]
    second = [(20, 104, "صفحة:x.pdf/1", TEXT), (21, 104, "صفحة:x.pdf/2", TEXT)]
    second += [(i, 0, f"رسالة {i}", TEXT + str(i)) for i in range(22, 28)]
    return {
        f"arwikisource-{run}-p1p11.xml.bz2": _xml(first),
        f"arwikisource-{run}-p20p27.xml.bz2": _xml(second),
    }


def _routes(run: str = "2026-12-01") -> dict[tuple[str, str], FakeResponse]:
    parts = _parts(run)
    url = f"{BASE}{run}/xml/bzip2/"
    sums = "".join(f"{hashlib.sha256(d).hexdigest()}  {n}\n" for n, d in parts.items())
    out = {
        ("GET", BASE): FakeResponse(f'<a href="{run}/">x</a>'.encode(), media_type="text/html"),
        ("GET", f"{url}SHA256SUMS"): FakeResponse(sums.encode(), media_type="text/plain"),
    }
    for n, d in parts.items():
        out[("GET", url + n)] = FakeResponse(d, media_type="application/x-bzip2")
    return out


@pytest.fixture(autouse=True)
def _small_chunks(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(defaults, "WIKISOURCE_BUILD_COMMIT_PAGES", 3)


def _index(directory: Path, run: str = "2026-12-01", **kw: Any) -> CatalogIndex:
    http = FakeSourceHttp(_routes(run), classes=WikisourceAdapter().host_classes)
    return CatalogIndex(directory, http, **kw)


def _build(idx: CatalogIndex) -> bool:
    idx.start(force=True)
    return idx.wait(20)


def _dump(idx: CatalogIndex) -> dict[str, list[tuple[Any, ...]]]:
    with closing(sqlite3.connect(idx.path)) as db:
        tables = sorted(r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'"))
        out = {t: sorted(db.execute(f"SELECT * FROM {t}").fetchall(), key=repr) for t in tables}  # noqa: S608
        out["match"] = db.execute("SELECT rowid FROM works_fts WHERE works_fts MATCH 'كتاب*'").fetchall()
    return out


class _Spy:
    """Records what a stage handles and stops the build at the ``stop_at``-th item."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self.stored: list[str] = []
        self.linked: list[str] = []
        self.works: list[str] = []
        self.parts: list[str] = []
        self.stop: tuple[list[str], int, CatalogIndex] | None = None
        real_store, real_expand, real_norm = ci.CatalogIndex._store, transclude.expand, ci.norm
        real_pages = export.pages

        def store(this: CatalogIndex, src: sqlite3.Connection, page: export.Page) -> int:
            self._hit(self.stored, page.title)
            return real_store(this, src, page)

        def expand(db: sqlite3.Connection, text: str, *names: Any) -> str:
            self._hit(self.linked, text)
            return real_expand(db, text, *names)

        def normalise(text: str) -> str:
            if text:
                self._hit(self.works, text)
            return real_norm(text)

        def pages(source: Any, **kw: Any) -> Any:
            self.parts.append(Path(source.name).name)
            return real_pages(source, **kw)

        monkeypatch.setattr(ci.CatalogIndex, "_store", store)
        monkeypatch.setattr(transclude, "expand", expand)
        monkeypatch.setattr(ci, "norm", normalise)
        monkeypatch.setattr(export, "pages", pages)

    def _hit(self, seen: list[str], item: str) -> None:
        seen.append(item)
        if self.stop is not None and self.stop[0] is seen and len(seen) == self.stop[1]:
            self.stop[2]._stop.set()

    def reset(self) -> None:
        self.stop = None
        for seen in (self.stored, self.linked, self.works, self.parts):
            seen.clear()


@pytest.fixture
def clean(tmp_path: Path) -> dict[str, list[tuple[Any, ...]]]:
    idx = _index(tmp_path / "clean")
    assert _build(idx)
    return _dump(idx)


def _interrupted(tmp_path: Path, spy: _Spy, stage: str, at: int) -> CatalogIndex:
    first = _index(tmp_path / "r")
    spy.stop = (getattr(spy, stage), at, first)
    assert not _build(first)
    assert (tmp_path / "r" / "wikisource-export" / "staging.sqlite").exists()
    spy.reset()
    return _index(tmp_path / "r")  # the restarted server


def test_interrupted_staging_resumes_after_the_last_commit(
    tmp_path: Path, clean: dict, monkeypatch: pytest.MonkeyPatch
) -> None:
    spy = _Spy(monkeypatch)
    second = _interrupted(tmp_path, spy, "stored", 8)
    assert _build(second)
    assert len(spy.stored) == 19 - 6  # 8 handled, 6 committed
    assert spy.stored[0] == "كتاب 07"
    assert _dump(second) == clean


def test_a_finished_part_is_not_read_again(
    tmp_path: Path, clean: dict, monkeypatch: pytest.MonkeyPatch
) -> None:
    spy = _Spy(monkeypatch)
    second = _interrupted(tmp_path, spy, "stored", 15)
    assert _build(second)
    assert spy.parts == ["arwikisource-2026-12-01-p20p27.xml.bz2"]
    assert _dump(second) == clean


def test_interrupted_linking_resumes_after_the_last_commit(
    tmp_path: Path, clean: dict, monkeypatch: pytest.MonkeyPatch
) -> None:
    spy = _Spy(monkeypatch)
    second = _interrupted(tmp_path, spy, "linked", 8)
    assert _build(second)
    assert spy.stored == [] and spy.parts == []
    assert len(spy.linked) == 17 - 6
    assert _dump(second) == clean


def test_interrupted_sorting_resumes_after_the_last_commit(
    tmp_path: Path, clean: dict, monkeypatch: pytest.MonkeyPatch
) -> None:
    spy = _Spy(monkeypatch)
    second = _interrupted(tmp_path, spy, "works", 8)
    assert _build(second)
    assert spy.stored == [] and spy.linked == []
    assert 0 < len(spy.works) < len(clean["works"])
    assert _dump(second) == clean
    assert not (tmp_path / "r" / "wikisource-export").exists()


def test_a_newer_export_run_starts_again(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    spy = _Spy(monkeypatch)
    _interrupted(tmp_path, spy, "linked", 8)
    newer = _index(tmp_path / "r", "2027-01-01")
    assert _build(newer)
    assert len(spy.stored) == 19
    assert _dump(newer)["meta"] == [("2027-01-01",)]


def test_a_damaged_staging_file_is_thrown_away(tmp_path: Path, clean: dict) -> None:
    work = tmp_path / "r" / "wikisource-export"
    work.mkdir(parents=True)
    (work / "staging.sqlite").write_bytes(b"not a database" * 100)
    idx = _index(tmp_path / "r")
    assert _build(idx)
    assert _dump(idx) == clean


def test_disk_already_used_by_the_build_counts_as_room(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    spy = _Spy(monkeypatch)
    second = _interrupted(tmp_path, spy, "linked", 8)
    used = sum(f.stat().st_size for f in (tmp_path / "r").rglob("*") if f.is_file())
    monkeypatch.setattr(defaults, "WIKISOURCE_MIN_FREE_BYTES", 10_000 + used)
    monkeypatch.setattr(ci.shutil, "disk_usage", lambda _p: type("U", (), {"free": 10_000})())
    assert _build(second)


def test_the_estimate_comes_from_measured_throughput(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    now = [1000.0]
    idx = _index(tmp_path, clock=lambda: now[0])
    seen: list[str] = []
    real = transclude.expand

    def slow(db: sqlite3.Connection, text: str, *names: Any) -> str:
        now[0] += 3600  # one page an hour
        with pytest.raises(SourceError) as e:
            idx.ensure()
        seen.append(e.value.detail)
        return real(db, text, *names)

    monkeypatch.setattr(transclude, "expand", slow)
    assert _build(idx)
    # 17 pages; after the first chunk of 3, 14 are left at one an hour
    assert "step 2 of 3" in seen[3] and "about 14 h left" in seen[3]


def test_a_build_skipped_for_space_keeps_its_staging_and_resumes(
    tmp_path: Path, clean: dict, monkeypatch: pytest.MonkeyPatch
) -> None:
    spy = _Spy(monkeypatch)
    second = _interrupted(tmp_path, spy, "linked", 8)
    staging = tmp_path / "r" / "wikisource-export" / "staging.sqlite"
    kept = staging.read_bytes()
    used = sum(f.stat().st_size for f in (tmp_path / "r").rglob("*") if f.is_file())
    monkeypatch.setattr(defaults, "WIKISOURCE_MIN_FREE_BYTES", 10_000 + used)
    free = [0]
    monkeypatch.setattr(ci.shutil, "disk_usage", lambda _p: type("U", (), {"free": free[0]})())
    assert not _build(second)
    assert staging.read_bytes() == kept  # not discarded while it waits for room
    free[0] = 10_000
    third = _index(tmp_path / "r")
    assert _build(third)
    assert _dump(third) == clean


def test_enwikisource_room_fits_its_measured_peak() -> None:
    # home server 2026-12-23: export 3.5 GB + staging 6.8 GB so far. What a build already holds counts
    # towards this, so it is the whole build's room (plus the new index and a margin), not free space on top
    assert 24 * defaults.GiB == defaults.ENWIKISOURCE_MIN_FREE_BYTES
