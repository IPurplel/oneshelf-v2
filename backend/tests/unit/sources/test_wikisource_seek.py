"""A half-read export part is taken up at the bz2 stream where the build stopped, not from its start."""

from __future__ import annotations

import bz2
import hashlib
import io
import sqlite3
from contextlib import closing
from pathlib import Path
from typing import Any
from xml.sax.saxutils import escape

import pytest

from oneshelf.settings import defaults
from oneshelf.sources.wikisource import WikisourceAdapter, export
from oneshelf.sources.wikisource import catalog_index as ci
from oneshelf.sources.wikisource.catalog_index import CatalogIndex
from tests.fakes.source_http import FakeResponse, FakeSourceHttp

BASE = "https://dumps.wikimedia.org/other/mediawiki_content_current/arwikisource/"
RUN = "2026-12-01"
TEXT = "نص طويل من كتاب مبتكر للاختبار فقط. " * 3
HEADER = (
    '<mediawiki xmlns="http://www.mediawiki.org/xml/export-0.11/" xml:lang="ar"><siteinfo><namespaces>'
    '<namespace key="0" /><namespace key="250">صفحة</namespace></namespaces></siteinfo>\n'
)
KW: dict[str, Any] = {"work_namespaces": ("0",), "scan_names": ("صفحة",), "default_scan_ns": "104"}


def _page(i: int, ns: int, title: str, text: str) -> str:
    return (
        f"<page><title>{title}</title><ns>{ns}</ns><id>{i}</id>"
        f"<revision><text>{escape(text)}</text></revision></page>\n"
    )


def _xml(pages: list[tuple[int, int, str, str]]) -> bytes:
    return (HEADER + "".join(_page(*p) for p in pages) + "</mediawiki>\n").encode()


def _multi(data: bytes, size: int) -> bytes:
    """Concatenated bz2 streams of ``size`` bytes of XML each, cut anywhere (also inside a tag)."""
    return b"".join(bz2.compress(data[i : i + size]) for i in range(0, len(data), size))


FIRST = [(i, 0, f"كتاب {i:02d}", TEXT + str(i)) for i in range(1, 8)]
# pages that are not yielded (another namespace, a redirect) lie between the ones that are
FIRST[3:3] = [(90, 4, "مشروع:س", TEXT), (91, 0, "تحويلة", "#تحويل [[كتاب 01]]")]
FIRST += [(i, 0, f"مقال {i}", TEXT + str(i)) for i in range(8, 12)]
SECOND = [(20, 250, "صفحة:x.pdf/1", TEXT), (21, 250, "صفحة:x.pdf/2", TEXT)]
SECOND += [(22, 0, "ممسوح", '<pages index="x.pdf" from="1" to="2" />')]
SECOND += [(i, 0, f"رسالة {i}", TEXT + str(i)) for i in range(23, 29)]


@pytest.mark.parametrize("size", [1, 3, 97, 1000, 10**9])
def test_reading_from_any_saved_position_gives_the_rest(size: int) -> None:
    data = _xml(FIRST)
    raw = _multi(data, size)
    full = list(export.pages(io.BytesIO(raw), max_bytes=10**6, **KW))
    assert [p.id for p in full] == [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11]
    for n, page in enumerate(full):
        assert page.position is not None
        rest = list(export.pages(io.BytesIO(raw), max_bytes=10**6, start=page.position, **KW))
        assert rest == full[n + 1 :]
        assert [p.position for p in rest] == [p.position for p in full[n + 1 :]]
    if size < 200:
        assert full[-1].position is not None
        assert full[-1].position.offset > 0  # it does move along the file


def test_the_namespace_list_is_read_again_after_a_seek() -> None:
    raw = _multi(_xml(SECOND), 100)
    full = list(export.pages(io.BytesIO(raw), max_bytes=10**6, **KW))
    assert full[1].scan and full[1].position is not None and full[1].position.offset > 0
    rest = list(export.pages(io.BytesIO(raw), max_bytes=10**6, start=full[0].position, **KW))
    assert rest[0].scan  # namespace 250 is from <siteinfo>, not the fallback


@pytest.mark.parametrize("size", [200, 10**9])
def test_the_size_cap_counts_what_was_read_before_the_seek(size: int) -> None:
    data = _xml(FIRST)
    raw = _multi(data, size)
    start = list(export.pages(io.BytesIO(raw), max_bytes=10**6, **KW))[6].position
    assert list(export.pages(io.BytesIO(raw), max_bytes=len(data), start=start, **KW))
    with pytest.raises(ValueError, match="cap"):
        list(export.pages(io.BytesIO(raw), max_bytes=len(data) - 1, start=start, **KW))


def test_what_follows_the_last_stream_is_ignored() -> None:
    raw = _multi(_xml(FIRST), 300) + bytes(64)
    assert len(list(export.pages(io.BytesIO(raw), max_bytes=10**6, **KW))) == 11


def test_a_cut_off_file_is_an_error() -> None:
    with pytest.raises(EOFError):
        list(export.pages(io.BytesIO(_multi(_xml(FIRST), 300)[:-20]), max_bytes=10**6, **KW))


# ---- the build ---------------------------------------------------------------------------------
def _routes(size: int) -> dict[tuple[str, str], FakeResponse]:
    parts = {
        f"arwikisource-{RUN}-p1p11.xml.bz2": _multi(_xml(FIRST), size),
        f"arwikisource-{RUN}-p20p28.xml.bz2": _multi(_xml(SECOND), size),
    }
    url = f"{BASE}{RUN}/xml/bzip2/"
    sums = "".join(f"{hashlib.sha256(d).hexdigest()}  {n}\n" for n, d in parts.items())
    out = {
        ("GET", BASE): FakeResponse(f'<a href="{RUN}/">x</a>'.encode(), media_type="text/html"),
        ("GET", f"{url}SHA256SUMS"): FakeResponse(sums.encode(), media_type="text/plain"),
    }
    for n, d in parts.items():
        out[("GET", url + n)] = FakeResponse(d, media_type="application/x-bzip2")
    return out


@pytest.fixture(autouse=True)
def _small_chunks(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(defaults, "WIKISOURCE_BUILD_COMMIT_PAGES", 3)


def _index(directory: Path, size: int) -> CatalogIndex:
    http = FakeSourceHttp(_routes(size), classes=WikisourceAdapter().host_classes)
    return CatalogIndex(directory, http)


def _build(idx: CatalogIndex) -> bool:
    idx.start(force=True)
    return idx.wait(20)


def _dump(idx: CatalogIndex) -> dict[str, list[tuple[Any, ...]]]:
    with closing(sqlite3.connect(idx.path)) as db:
        tables = sorted(r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'"))
        return {t: sorted(db.execute(f"SELECT * FROM {t}").fetchall(), key=repr) for t in tables}  # noqa: S608


def _clean(tmp_path: Path, size: int) -> dict[str, list[tuple[Any, ...]]]:
    idx = _index(tmp_path / "clean", size)
    assert _build(idx)
    return _dump(idx)


def _interrupted(tmp_path: Path, size: int, at: int, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Stops the build at the ``at``-th page stored; returns the staging file."""
    first = _index(tmp_path / "r", size)
    real = ci.CatalogIndex._store
    seen = 0

    def store(this: CatalogIndex, src: sqlite3.Connection, page: export.Page) -> int:
        nonlocal seen
        seen += 1
        if seen == at:
            first._stop.set()
        return real(this, src, page)

    with monkeypatch.context() as m:
        m.setattr(ci.CatalogIndex, "_store", store)
        assert not _build(first)
    return tmp_path / "r" / "wikisource-export" / "staging.sqlite"


def _watch(monkeypatch: pytest.MonkeyPatch) -> tuple[list[int], list[str]]:
    """Where each decompression began, and the titles read."""
    offsets: list[int] = []
    titles: list[str] = []
    real_chunks, real_pages = export._chunks, export.pages

    def chunks(raw: Any, offset: int) -> Any:
        offsets.append(offset)
        return real_chunks(raw, offset)

    def pages(source: Any, **kw: Any) -> Any:
        for page in real_pages(source, **kw):
            titles.append(page.title)
            yield page

    monkeypatch.setattr(export, "_chunks", chunks)
    monkeypatch.setattr(export, "pages", pages)
    return offsets, titles


def _position(staging: Path, run_part: str = "p1p11") -> tuple[int, int, int, int]:
    with closing(sqlite3.connect(staging)) as db:
        row = db.execute(
            "SELECT pages, offset, skip, bytes FROM positions WHERE name LIKE ?", (f"%{run_part}%",)
        ).fetchone()
    return tuple(row)


def test_a_multistream_part_is_taken_up_at_the_saved_stream(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    clean = _clean(tmp_path, 150)
    staging = _interrupted(tmp_path, 150, 8, monkeypatch)
    pages, offset, skip, before = _position(staging)
    assert pages == 6 and offset > 0 and before > 0 and skip < 3
    offsets, titles = _watch(monkeypatch)
    second = _index(tmp_path / "r", 150)
    assert _build(second)
    assert offsets[:2] == [0, offset]  # the header, then straight to the saved stream
    assert titles[0] == "كتاب 07"
    assert _dump(second) == clean


def test_a_second_interruption_also_resumes(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    clean = _clean(tmp_path, 150)
    staging = _interrupted(tmp_path, 150, 5, monkeypatch)
    first = _position(staging)
    _interrupted(tmp_path, 150, 5, monkeypatch)
    later = _position(staging)
    assert later[0] > first[0] and later[1] > first[1] and later[3] > first[3]
    last = _index(tmp_path / "r", 150)
    assert _build(last)
    assert _dump(last) == clean


def test_a_single_stream_part_passes_the_saved_pages_without_parsing_them(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    clean = _clean(tmp_path, 10**9)
    staging = _interrupted(tmp_path, 10**9, 8, monkeypatch)
    assert _position(staging) == (6, 0, 8, 0)  # 6 pages kept; 8 <page> elements, two of them not yielded
    fed: list[bytes] = []
    real = export._Source.read

    def read(this: Any, n: int = -1) -> bytes:
        data = real(this, n)
        fed.append(data)
        return data

    monkeypatch.setattr(export._Source, "read", read)
    second = _index(tmp_path / "r", 10**9)
    assert _build(second)
    assert "كتاب 01</title>".encode() not in b"".join(fed)
    assert _dump(second) == clean


@pytest.mark.parametrize("change", ["DROP TABLE positions", "UPDATE positions SET pages = 999, skip = 99"])
def test_a_checkpoint_without_a_usable_position_resumes_from_the_start(
    tmp_path: Path, change: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A staging file written before positions were recorded (or by an older version since)."""
    clean = _clean(tmp_path, 150)
    staging = _interrupted(tmp_path, 150, 8, monkeypatch)
    with closing(sqlite3.connect(staging)) as db:
        db.execute(change)
        db.commit()
    offsets, titles = _watch(monkeypatch)
    stored: list[str] = []
    real = ci.CatalogIndex._store

    def store(this: CatalogIndex, src: sqlite3.Connection, page: export.Page) -> int:
        stored.append(page.title)
        return real(this, src, page)

    monkeypatch.setattr(ci.CatalogIndex, "_store", store)
    second = _index(tmp_path / "r", 150)
    assert _build(second)
    assert offsets[0] == 0 and titles[0] == "كتاب 01" and stored[0] == "كتاب 07"
    assert _dump(second) == clean


@pytest.mark.parametrize("size", [150, 10**9])
def test_an_old_checkpoint_gains_a_position_while_it_is_still_being_passed(
    tmp_path: Path, size: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The first resume of an old staging file has to parse what it passes; a second stop keeps that."""
    clean = _clean(tmp_path, size)
    staging = _interrupted(tmp_path, size, 8, monkeypatch)  # 6 pages kept
    with closing(sqlite3.connect(staging)) as db:
        db.execute("DROP TABLE positions")
        db.commit()
    second = _index(tmp_path / "r", size)
    real = export.pages

    def stopping(source: Any, **kw: Any) -> Any:
        for n, page in enumerate(real(source, **kw), 1):
            yield page
            if n == 5:
                second._stop.set()

    with monkeypatch.context() as m:
        m.setattr(export, "pages", stopping)
        assert not _build(second)
    assert _position(staging)[0] == 3
    _, titles = _watch(monkeypatch)
    third = _index(tmp_path / "r", size)
    assert _build(third)
    assert titles[0] == "كتاب 04"
    assert _dump(third) == clean
