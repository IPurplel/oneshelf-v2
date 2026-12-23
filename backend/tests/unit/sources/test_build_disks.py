"""Index builds do their heavy writing on the cache disk; only the finished index reaches the data disk, where
``oneshelf.db`` lives (home server, 2026-12-23: "database is locked" while indexes were being built)."""

from __future__ import annotations

import errno
import os
import sqlite3
from pathlib import Path
from typing import Any

import pytest

from oneshelf.config import Config
from oneshelf.settings import defaults
from oneshelf.sources import build_io
from oneshelf.sources.aozora import AozoraAdapter
from oneshelf.sources.fadedpage import FadedPageAdapter
from oneshelf.sources.gutenberg import GutenbergAdapter
from oneshelf.sources.islamhouse import IslamHouseAdapter
from oneshelf.sources.openiti import OpenItiAdapter
from oneshelf.sources.registry import build_registry
from oneshelf.sources.wikisource import WikisourceAdapter
from oneshelf.sources.wikisource import catalog_index as ci
from tests.fakes.source_http import FakeResponse, FakeSourceHttp
from tests.unit.sources import test_aozora, test_fadedpage, test_gutenberg, test_islamhouse, test_openiti
from tests.unit.sources.test_wikisource_resume import _build, _dump, _index

PARTS = ["arwikisource-2026-12-01-p1p11.xml.bz2", "arwikisource-2026-12-01-p20p27.xml.bz2"]


def _files(root: Path) -> list[str]:
    return sorted(str(p.relative_to(root)) for p in root.rglob("*") if p.is_file())


def _fetched(idx: ci.CatalogIndex) -> list[str]:
    return [c.url.rsplit("/", 1)[-1] for c in idx._http.calls if c.url.endswith(".bz2")]  # type: ignore[attr-defined]


@pytest.fixture(autouse=True)
def _small_chunks(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(defaults, "WIKISOURCE_BUILD_COMMIT_PAGES", 3)


@pytest.fixture
def scratch_dbs(monkeypatch: pytest.MonkeyPatch) -> list[tuple[Path, int]]:
    """``(path, synchronous)`` of every build database that was opened."""
    seen: list[tuple[Path, int]] = []
    real = build_io.scratch_db

    def spy(path: Path) -> sqlite3.Connection:
        db = real(path)
        seen.append((path, int(db.execute("PRAGMA synchronous").fetchone()[0])))
        return db

    monkeypatch.setattr(build_io, "scratch_db", spy)
    return seen


def _stop_while_sorting(monkeypatch: pytest.MonkeyPatch, idx: ci.CatalogIndex) -> None:
    real = ci.norm
    seen: list[str] = []

    def norm(text: str) -> str:
        seen.append(text)
        if len(seen) == 8:
            idx._stop.set()
        return real(text)

    monkeypatch.setattr(ci, "norm", norm)
    assert not _build(idx)
    monkeypatch.setattr(ci, "norm", real)


def test_a_wiki_build_keeps_its_scratch_off_the_data_disk(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, scratch_dbs: list[tuple[Path, int]]
) -> None:
    data, work = tmp_path / "data", tmp_path / "cache" / "build" / "wikisource"
    first = _index(data, work_dir=work)
    _stop_while_sorting(monkeypatch, first)
    assert _files(data) == []
    assert {"staging.sqlite", "wikisource_catalog.sqlite.tmp", *PARTS} <= set(_files(work))
    second = _index(data, work_dir=work)  # the restarted server
    assert _build(second)
    assert _fetched(second) == []
    assert _files(data) == ["wikisource_catalog.sqlite"]
    assert not work.exists()
    assert {p.parent for p, _ in scratch_dbs} == {work} and {s for _, s in scratch_dbs} == {0}
    clean = _index(tmp_path / "clean")
    assert _build(clean)
    assert _dump(second) == _dump(clean)


def test_a_build_left_in_the_data_dir_is_moved_and_continued(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    data, work = tmp_path / "data", tmp_path / "work"
    _stop_while_sorting(monkeypatch, _index(data))  # the layout before this change
    assert (data / "wikisource-export" / "staging.sqlite").exists()
    second = _index(data, work_dir=work)
    assert _build(second)
    assert _fetched(second) == []
    assert _files(data) == ["wikisource_catalog.sqlite"]
    assert not (data / "wikisource-export").exists() and not work.exists()


def test_the_finished_file_is_copied_when_the_disks_differ(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    real = os.replace

    def replace(src: Any, dst: Any) -> None:
        if Path(src).parent != Path(dst).parent:
            raise OSError(errno.EXDEV, "Invalid cross-device link")
        real(src, dst)

    monkeypatch.setattr(os, "replace", replace)
    monkeypatch.setattr(defaults, "BUILD_COPY_SYNC_BYTES", 4096)
    data, work = tmp_path / "data", tmp_path / "work"
    idx = _index(data, work_dir=work)
    assert _build(idx)
    assert _files(data) == ["wikisource_catalog.sqlite"]
    assert not work.exists() and idx.count()


def test_a_failed_copy_leaves_the_old_index_alone(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    src, dest = tmp_path / "work" / "new", tmp_path / "data" / "index"
    for path, text in ((src, "new"), (dest, "old")):
        path.parent.mkdir()
        path.write_text(text)
    real = os.replace

    def replace(a: Any, b: Any) -> None:
        if Path(a).parent != Path(b).parent:
            raise OSError(errno.EXDEV, "Invalid cross-device link")
        real(a, b)

    def full(fd: int) -> None:
        raise OSError(errno.ENOSPC, "No space left on device")

    monkeypatch.setattr(os, "replace", replace)
    monkeypatch.setattr(os, "fdatasync", full)
    with pytest.raises(OSError, match="No space"):
        build_io.install(src, dest)
    assert dest.read_text() == "old" and src.read_text() == "new"
    assert _files(dest.parent) == ["index"]


def test_wiki_builds_commit_in_large_chunks() -> None:
    # the fixture above shrinks the value, so read the module's own text
    source = Path(defaults.__file__).read_text(encoding="utf-8")
    assert "WIKISOURCE_BUILD_COMMIT_PAGES = 10_000\n" in source


def _openiti(data: Path, work: Path) -> Any:
    _, http = test_openiti.make(data)
    return OpenItiAdapter(data_dir=data, work_dir=work, http=http)


def _fadedpage(data: Path, work: Path) -> Any:
    _, http = test_fadedpage.make(data)
    return FadedPageAdapter(data_dir=data, work_dir=work, http=http)


def _aozora(data: Path, work: Path) -> Any:
    _, http = test_aozora.make(data)
    return AozoraAdapter(data_dir=data, work_dir=work, http=http)


def _islamhouse(data: Path, work: Path) -> Any:
    ad = IslamHouseAdapter(data_dir=data, work_dir=work)
    ad.bind_http(FakeSourceHttp(test_islamhouse.routes(), classes=ad.host_classes))
    return ad


def _start(ad: Any) -> None:
    with pytest.raises(Exception, match="catalogue"):
        ad.search("x", 1, languages=["ar"])


def _gutenberg(data: Path, work: Path) -> Any:
    http = FakeSourceHttp(
        {
            ("GET", test_gutenberg.CSV_URL): FakeResponse(
                test_gutenberg.csv_gz(), media_type="application/gzip"
            )
        }
    )
    return GutenbergAdapter(http=http, index_dir=data, work_dir=work)


@pytest.mark.parametrize(
    ("make", "name"),
    [
        (_openiti, "openiti_catalog.sqlite"),
        (_fadedpage, "fadedpage_catalog.sqlite"),
        (_aozora, "aozora_catalog.sqlite"),
        (_gutenberg, "gutenberg_catalog.sqlite"),
    ],
)
def test_the_other_index_builds_use_the_work_dir(
    make: Any, name: str, tmp_path: Path, scratch_dbs: list[tuple[Path, int]]
) -> None:
    data, work = tmp_path / "data", tmp_path / "work"
    ad = make(data, work)
    ad.start_build()
    assert ad.wait_built(10) and ad.index_count()
    assert _files(data) == [name]
    assert _files(work) == []
    assert [(p.parent, s) for p, s in scratch_dbs] == [(work, 0)]


def test_islamhouse_downloads_its_lists_into_the_work_dir(tmp_path: Path) -> None:
    data, work = tmp_path / "data", tmp_path / "work"
    seen: list[Path] = []

    class Spy(FakeSourceHttp):
        def download(self, url: str, dest: Path, **kw: Any) -> Any:
            seen.append(Path(dest).parent)
            return super().download(url, dest, **kw)

    ad = IslamHouseAdapter(data_dir=data, work_dir=work)
    ad.bind_http(Spy(test_islamhouse.routes(), classes=ad.host_classes))
    with pytest.raises(Exception, match="catalogue"):
        ad.search("x", 1, languages=["ar"])
    assert ad.wait_for_index(5)
    assert set(seen) == {work}
    assert _files(data) == ["islamhouse_index.json"] and _files(work) == []


def test_the_registry_puts_build_scratch_under_the_cache_dir(tmp_path: Path) -> None:
    config = Config(data_dir=tmp_path / "data", cache_dir_override=tmp_path / "cache")
    reg = build_registry(config)
    build = tmp_path / "cache" / "build"
    ids = ("openiti", "fadedpage", "aozora", "gutenberg", "islamhouse", "wikisource", "enwikisource",
           "arwikibooks", "enwikibooks", "arwikiquote", "enwikiquote", "eswikisource", "dewikisource",
           "itwikisource", "fawikisource", "trwikisource", "urwikisource")  # fmt: skip
    for sid in ids:
        assert reg.get(sid)._work_dir == build / sid, sid  # type: ignore[attr-defined]  # noqa: SLF001
    for sid in ids:
        reg.get(sid).close()  # type: ignore[attr-defined]


def test_only_wikis_in_the_default_languages_offer_a_latest_list(tmp_path: Path) -> None:
    reg = build_registry(Config(data_dir=tmp_path))
    wikis = [i for i in reg.ids() if "wiki" in i]
    assert len(wikis) == 12
    for sid in wikis:
        info = reg.get(sid).info
        wanted = info.languages[0] in defaults.WIKI_LATEST_BUILD_LANGUAGES  # type: ignore[index]
        assert ("latest" in info.capabilities) is wanted, sid


def test_a_copy_that_would_fill_the_data_disk_is_not_started(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    src, dest = tmp_path / "work" / "new", tmp_path / "data" / "index"
    src.parent.mkdir()
    src.write_text("new")
    real = os.replace

    def replace(a: Any, b: Any) -> None:
        if Path(a).parent != Path(b).parent:
            raise OSError(errno.EXDEV, "Invalid cross-device link")
        real(a, b)

    monkeypatch.setattr(os, "replace", replace)
    monkeypatch.setattr(defaults, "BUILD_KEEP_FREE_BYTES", 1 << 60)
    with pytest.raises(OSError, match="free space"):
        build_io.install(src, dest)
    assert src.read_text() == "new" and _files(dest.parent) == []


def _disks(monkeypatch: pytest.MonkeyPatch, cache: Path, cache_free: int, data_free: int) -> None:
    def usage(p: Any) -> Any:
        free = cache_free if Path(p).is_relative_to(cache) else data_free
        return type("U", (), {"free": free})()

    monkeypatch.setattr(ci.shutil, "disk_usage", usage)
    cache.mkdir(parents=True, exist_ok=True)  # the cache dir exists on a running server


def test_the_cache_caps_are_kept_free_for_the_caches(tmp_path: Path) -> None:
    cache = tmp_path / "cache"
    (cache / "pages").mkdir(parents=True)
    (cache / "pages" / "a").write_bytes(b"x" * 1000)
    (cache / "build" / "wikisource").mkdir(parents=True)
    (cache / "build" / "wikisource" / "big").write_bytes(b"y" * 5000)  # a build's own files are not cache
    caps = defaults.CACHE_PAGES_MAX_BYTES + defaults.CACHE_BOOKS_MAX_BYTES + defaults.BOOK_OFFLINE_MAX_BYTES
    assert build_io.cache_reserve(cache / "build" / "wikisource") == caps - 1000
    assert build_io.cache_reserve(tmp_path / "elsewhere") == 0  # a work dir outside a cache dir


def test_a_build_falls_back_to_the_data_disk_when_the_caches_need_the_cache_disk(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, scratch_dbs: list[tuple[Path, int]]
) -> None:
    data, cache = tmp_path / "data", tmp_path / "cache"
    work = cache / "build" / "wikisource"
    monkeypatch.setattr(build_io, "cache_reserve", lambda _w: 10 * defaults.GiB)
    _disks(monkeypatch, cache, cache_free=11 * defaults.GiB, data_free=50 * defaults.GiB)
    idx = _index(data, work_dir=work)
    _stop_while_sorting(monkeypatch, idx)
    assert (data / "wikisource-export" / "staging.sqlite").exists()
    assert not work.exists() or _files(work) == []
    assert {s for _, s in scratch_dbs} == {0}
    second = _index(
        data, work_dir=work
    )  # restarted: the half-built index on the data disk is continued there
    assert _build(second)
    assert _fetched(second) == []
    assert _files(data) == ["wikisource_catalog.sqlite"]
    clean = _index(tmp_path / "clean")
    assert _build(clean)
    assert _dump(second) == _dump(clean)


def test_a_build_on_the_data_disk_moves_to_the_cache_disk_once_it_has_room(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    data, cache = tmp_path / "data", tmp_path / "cache"
    work = cache / "build" / "wikisource"
    monkeypatch.setattr(build_io, "cache_reserve", lambda _w: 0)
    _disks(monkeypatch, cache, cache_free=50 * defaults.GiB, data_free=50 * defaults.GiB)
    _stop_while_sorting(monkeypatch, _index(data))  # a build on the data disk
    second = _index(data, work_dir=work)
    assert _build(second)
    assert _fetched(second) == []
    assert _files(data) == ["wikisource_catalog.sqlite"]


def test_a_resumed_build_says_how_far_it_had_got(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    data, work = tmp_path / "data", tmp_path / "cache" / "build" / "wikisource"
    real = ci.CatalogIndex._store
    count = [0]

    def store(self: ci.CatalogIndex, src: sqlite3.Connection, page: Any) -> int:
        count[0] += 1
        if count[0] == 5:
            self._stop.set()
        return real(self, src, page)

    monkeypatch.setattr(ci.CatalogIndex, "_store", store)
    assert not _build(_index(data, work_dir=work))
    monkeypatch.setattr(ci.CatalogIndex, "_store", real)
    caplog.set_level("INFO", logger=ci.log.name)
    assert _build(_index(data, work_dir=work))
    assert any(
        "resuming" in r.getMessage() and "3 pages already saved" in r.getMessage() for r in caplog.records
    )


@pytest.mark.parametrize("looks_first", [False, True])
def test_a_cache_file_that_vanishes_while_room_is_measured_is_skipped(
    looks_first: bool, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cache = tmp_path / "cache"
    (cache / "pages").mkdir(parents=True)
    for name in ("kept", "evicted"):
        (cache / "pages" / name).write_bytes(b"x" * 1000)
    real, seen = os.stat, [0]

    def stat(path: Any, *args: Any, **kw: Any) -> Any:
        if isinstance(path, (str, Path)) and Path(path).name == "evicted":
            seen[0] += 1
            if seen[0] == 1 and looks_first:
                return real(path, *args, **kw)
            raise FileNotFoundError(errno.ENOENT, "gone", str(path))
        return real(path, *args, **kw)

    monkeypatch.setattr(os, "stat", stat)
    caps = defaults.CACHE_PAGES_MAX_BYTES + defaults.CACHE_BOOKS_MAX_BYTES + defaults.BOOK_OFFLINE_MAX_BYTES
    assert caps - build_io.cache_reserve(cache / "build" / "wikisource") in (1000, 2000)


def test_a_finished_index_cut_off_while_it_was_put_in_place_is_not_sorted_again(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    data, work = tmp_path / "data", tmp_path / "cache" / "build" / "wikisource"

    def cut(src: Path, dest: Path) -> None:
        raise OSError(errno.ENOSPC, "stopped while copying")

    real_install, real_fill = build_io.install, ci.CatalogIndex._fill
    monkeypatch.setattr(build_io, "install", cut)
    assert not _build(_index(data, work_dir=work))
    monkeypatch.setattr(build_io, "install", real_install)
    fills: list[int] = []

    def fill(self: ci.CatalogIndex, *args: Any) -> None:
        fills.append(1)
        real_fill(self, *args)

    monkeypatch.setattr(ci.CatalogIndex, "_fill", fill)
    second = _index(data, work_dir=work)
    assert _build(second)
    assert fills == [] and _files(data) == ["wikisource_catalog.sqlite"]
    clean = _index(tmp_path / "clean")
    assert _build(clean)
    assert _dump(second) == _dump(clean)


def test_a_half_done_wiki_build_continues_at_startup(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    data, work = tmp_path / "data", tmp_path / "cache" / "build" / "wikisource"
    first = _index(data, work_dir=work)
    http = first._http
    fresh = WikisourceAdapter(data_dir=data, work_dir=work, http=http)
    assert not fresh.resume_interrupted_build()  # nothing was started: no request
    assert http.calls == []  # type: ignore[attr-defined]
    _stop_while_sorting(monkeypatch, first)
    again = WikisourceAdapter(data_dir=data, work_dir=work, http=http)
    assert again.resume_interrupted_build() and again.wait_built(20)
    assert not WikisourceAdapter(data_dir=data, work_dir=work, http=http).resume_interrupted_build()


@pytest.mark.parametrize("make", [_openiti, _fadedpage, _aozora, _islamhouse])
def test_scratch_left_by_a_killed_build_is_removed_by_the_next(make: Any, tmp_path: Path) -> None:
    data, work = tmp_path / "data", tmp_path / "cache" / "build" / "x"
    ad = make(data, work)
    work.mkdir(parents=True)
    (work / "left.tmp.123.456").write_bytes(b"x")
    ad.start_build() if hasattr(ad, "start_build") else _start(ad)
    assert (ad.wait_built if hasattr(ad, "wait_built") else ad.wait_for_index)(10)
    assert _files(work) == []
