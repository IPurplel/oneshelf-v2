"""Readers prefer local files (INV-11, plan P3-3): offline open, fallback, key separation, no DB on the hot path."""

from __future__ import annotations

import hashlib
import sqlite3
import time
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from oneshelf.files import cbz
from oneshelf.files.local_index import LocalIndex
from oneshelf.files.types import LocalFile, StagedFile
from oneshelf.sources.base import SourceRegistry
from oneshelf.sources.fake import FakeAdapter
from oneshelf.sources.registry_core import SimpleRegistry
from tests.fakes.content_store import FakeContentStore
from tests.fixtures.epub import build as epub_build
from tests.integration.reader.conftest import IMAGES, Seeded


class TripwireRegistry(SimpleRegistry):
    """``info`` keeps working (names, rating scheme); ``get`` (any adapter call) raises once armed."""

    armed = False

    def get(self, source_id: str):  # type: ignore[no-untyped-def]
        if self.armed:
            raise AssertionError(f"adapter {source_id} was used while armed")
        return super().get(source_id)


@pytest.fixture
def fake_registry() -> SourceRegistry:
    return TripwireRegistry([FakeAdapter()])


def until_ready(client: TestClient, url: str) -> dict[str, Any]:
    end = time.monotonic() + 10
    while True:
        r = client.get(url)
        if r.status_code != 202 or time.monotonic() > end:
            assert r.status_code == 200
            return r.json()  # type: ignore[no-any-return]
        time.sleep(0.02)


@dataclass
class Rig:
    client: TestClient
    index: LocalIndex
    store: FakeContentStore
    root: Path
    n: int = 0

    def _commit(self, data: bytes | Path, unit_id: str, fmt: str, names: tuple[str, ...] = ()) -> LocalFile:
        self.n += 1
        staged_path = self.root / f"stage{self.n}.{fmt}"
        if isinstance(data, bytes):
            staged_path.write_bytes(data)
        else:
            staged_path = data
        raw = staged_path.read_bytes()
        staged = StagedFile(
            staged_path, fmt, len(raw), hashlib.sha256(raw).hexdigest(), names, len(names) or None
        )  # type: ignore[arg-type]
        return self.store.commit(
            None, staged, unit_id=unit_id, target_rel=f"library/{unit_id}.{fmt}", origin="download"
        )

    def add_cbz(self, unit_id: str, n: int = 4) -> LocalFile:
        self.n += 1
        staged = cbz.write_cbz(self.root / f"s{self.n}.cbz", [IMAGES / "valid.png"] * n, info=None)
        return self.store.commit(
            None, staged, unit_id=unit_id, target_rel=f"library/{unit_id}.cbz", origin="download"
        )

    def add_epub(self, unit_id: str, title: str = "Local Book") -> LocalFile:
        return self._commit(
            epub_build.epub({"ch1.xhtml": "<h1>Local</h1><p>x <img src='images/pic.png'/></p>", "ch2.xhtml": "<p>2</p>"}, title=title),
            unit_id, "epub",
        )  # fmt: skip

    def add_pdf(self, unit_id: str) -> LocalFile:
        return self._commit(b"%PDF-1.4\n" + b"0" * 64, unit_id, "pdf")

    def arm(self, on: bool = True) -> None:
        self.client.app.state.registry.armed = on  # type: ignore[attr-defined]


@pytest.fixture
def rig(signed_in: TestClient, tmp_path: Path) -> Iterator[Rig]:
    index: LocalIndex = signed_in.app.state.local_index  # type: ignore[attr-defined]
    store = FakeContentStore(tmp_path / "content", index)
    signed_in.app.state.fetcher.attach_local(index, store)  # type: ignore[attr-defined]
    yield Rig(signed_in, index, store, tmp_path / "content")


def test_downloaded_units_open_with_every_adapter_raising(rig: Rig, seed: Callable[..., Seeded]) -> None:
    c = rig.client
    manga = seed("fake-manga").unit("fm-3")  # an external chapter: only its file makes it readable
    book = seed("fake-book").unit("fb-1")
    pdf = seed("fake-pdf").unit("fp-1")
    rig.add_cbz(manga.id, 4)
    rig.add_epub(book.id)
    rig.add_pdf(pdf.id)
    rig.arm()
    # CBZ
    ctx = c.get(f"/api/reader/units/{manga.id}").json()
    assert ctx["kind"] == "pages" and ctx["page_source"] == "images" and ctx["local"] is True
    assert ctx["unit"]["local"] == "ready" and ctx["track"]["local_units"] == 1
    pages = c.get(f"/api/reader/units/{manga.id}/pages").json()
    assert pages["count"] == 4 and pages["pages"][1]["url"].endswith(".local")
    r = c.get(pages["pages"][1]["url"])
    assert (
        r.status_code == 200
        and r.headers["x-oneshelf-cache"] in ("local", "ram")
        and r.content[:4] == b"\x89PNG"
    )
    r2 = c.get(pages["pages"][1]["url"])
    assert r2.headers["x-oneshelf-cache"] == "ram" and r2.content == r.content
    assert c.get(f"/api/reader/units/{manga.id}/pages/9").status_code == 404
    # EPUB
    assert c.get(f"/api/reader/units/{book.id}").json()["kind"] == "epub"
    man = c.get(f"/api/reader/units/{book.id}/book")
    assert man.status_code == 200 and man.json()["title"] == "Local Book"
    sp = c.get(f"/api/reader/units/{book.id}/book/spine/0")
    assert sp.status_code == 200 and b"Local" in sp.content
    assert c.get(f"/api/reader/units/{book.id}/book/res/OEBPS/images/pic.png").status_code == 200
    # PDF
    assert c.get(f"/api/reader/units/{pdf.id}").json()["page_source"] == "pdf"
    pl = c.get(f"/api/reader/units/{pdf.id}/pages")
    assert pl.status_code == 200 and pl.json()["count"] > 0
    assert c.get(f"/api/reader/units/{pdf.id}/pages/0").status_code == 200
    rig.client.app.state.fetcher.wait_idle(10)  # type: ignore[attr-defined]


def test_local_unit_falls_back_when_root_unavailable(rig: Rig, seed: Callable[..., Seeded]) -> None:
    c = rig.client
    unit = seed("fake-manga").unit("fm-1")
    rig.add_cbz(unit.id, 2)  # the file has 2 pages, the source says 6
    assert c.get(f"/api/reader/units/{unit.id}/pages").json()["count"] == 2
    rig.store.set_state("unavailable")
    ctx = c.get(f"/api/reader/units/{unit.id}").json()
    assert ctx["local"] is False and ctx["unit"]["local"] == "unavailable"
    pages = c.get(f"/api/reader/units/{unit.id}/pages").json()
    assert pages["count"] == 6 and pages["version"] == "v1.orig"  # the source path
    assert c.get(f"/api/reader/units/{unit.id}/pages/0").status_code == 200
    assert rig.index.get(unit.id) is not None  # INV-18: never forgotten
    rig.store.set_state("ok")
    assert c.get(f"/api/reader/units/{unit.id}/pages").json()["count"] == 2  # and back, within the memo TTL
    c.app.state.fetcher.wait_idle(10)  # type: ignore[attr-defined]


def test_local_epub_keys_do_not_mix_with_cached_edition(rig: Rig, seed: Callable[..., Seeded]) -> None:
    c = rig.client
    book = seed("fake-book").unit("fb-1")
    cached = until_ready(c, f"/api/reader/units/{book.id}/book")
    assert cached["title"] == "A Fake Book"  # downloaded through the source into the books cache
    assert c.get(f"/api/reader/units/{book.id}/book/spine/0").status_code == 200
    rig.add_epub(book.id, title="Downloaded Edition")
    c.app.state.fetcher.unit_memo.clear()  # type: ignore[attr-defined]
    assert c.get(f"/api/reader/units/{book.id}/book").json()["title"] == "Downloaded Edition"
    local_sp = c.get(f"/api/reader/units/{book.id}/book/spine/0").content
    rig.store.set_state("unavailable")
    c.app.state.fetcher.unit_memo.clear()  # type: ignore[attr-defined]
    assert c.get(f"/api/reader/units/{book.id}/book").json()["title"] == "A Fake Book"
    assert c.get(f"/api/reader/units/{book.id}/book/spine/0").content != local_sp


def test_filtered_unit_is_404_even_with_a_file(rig: Rig, seed: Callable[..., Seeded]) -> None:
    unit = seed("fake-ecchi").unit("fe-1")  # erotica: hidden by the default filter
    rig.add_cbz(unit.id, 2)
    for suffix in ("", "/pages", "/pages/0"):
        assert rig.client.get(f"/api/reader/units/{unit.id}{suffix}").status_code == 404


def test_local_reads_write_nothing_and_a_hit_opens_no_connection(
    rig: Rig, seed: Callable[..., Seeded], monkeypatch: pytest.MonkeyPatch
) -> None:
    c = rig.client
    unit = seed("fake-manga").unit("fm-1")
    rig.add_cbz(unit.id, 3)
    statements: list[str] = []
    opened: list[int] = []
    import oneshelf.db.connection as dbc

    real = dbc.connect

    def traced(path: Path) -> sqlite3.Connection:
        conn = real(path)
        conn.set_trace_callback(statements.append)
        opened.append(1)
        return conn

    monkeypatch.setattr(dbc, "connect", traced)
    rig.arm()
    url = c.get(f"/api/reader/units/{unit.id}/pages").json()["pages"][0]["url"]
    assert c.get(url).status_code == 200
    c.app.state.fetcher.wait_idle(10)  # type: ignore[attr-defined]
    writes = [
        s
        for s in statements
        if s.lstrip().split(" ", 1)[0].upper() in ("INSERT", "UPDATE", "DELETE", "REPLACE")
    ]
    assert writes == []
    opened.clear()
    r = c.get(url)  # RAM-tier hit with the unit memo and the session memo warm
    assert r.headers["x-oneshelf-cache"] == "ram"
    assert opened == []


def test_unit_list_and_work_detail_report_local_state(rig: Rig, seed: Callable[..., Seeded]) -> None:
    c = rig.client
    s = seed("fake-manga")
    u = s.unit("fm-1")
    rig.add_cbz(u.id, 2)
    units = c.get(f"/api/tracks/{s.track.id}/units").json()["units"]
    by = {x["id"]: x["local"] for x in units}
    assert by[u.id] == "ready" and sum(v == "ready" for v in by.values()) == 1
    detail = c.get(f"/api/works/{s.work.id}").json()
    assert detail["tracks"][0]["local_units"] == 1
    rig.store.set_state("unavailable")
    units = c.get(f"/api/tracks/{s.track.id}/units").json()["units"]
    assert {x["id"]: x["local"] for x in units}[u.id] == "unavailable"
    assert c.get(f"/api/works/{s.work.id}").json()["tracks"][0]["local_units"] == 0
