"""Phase-2 opening-speed tests (plan section 5): S-2/S-6 over Tapas at access `read`, S-3 + S-8 over EPUB files
(Safahat with the book-file flag, Standard Ebooks), S-7 over an arXiv-shaped text PDF with the real worker pool, and
the repeat-from-cache half of S-9. Numbers are printed (run with -s) and asserted; same methods as
``tests/integration/reader/test_reader_speed.py``.

Everything runs through the real governed stack (egress, robots, governor, SourceHttp) on a MockTransport with a
fake clock, so "the network" costs nothing here: the numbers are OUR overhead. The live halves (S-1b, S-8 with a
real download, S-9 cold) are `scripts/bench_open.py` on the home server.

WEBTOON at `read` does not exist (owner decision O-11: the code is not written until the owner chooses `read`), so
the comic-page proofs run over Tapas, whose `read` is built; a test pins WEBTOON's `read` as "not built" so this
file notices when it lands and needs a WEBTOON copy.
"""

from __future__ import annotations

import math
import pathlib
import time
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from oneshelf.app import create_app
from oneshelf.config import Config
from oneshelf.db.connection import connect
from oneshelf.reader.pdf import PoolPdfRenderer
from oneshelf.settings import defaults
from oneshelf.sources.registry_core import SimpleRegistry
from oneshelf.sources.tapas import TapasAdapter
from tests import factories
from tests.integration import test_arxiv_api as arxiv_t
from tests.integration import test_safahat_api as safahat_t
from tests.integration import test_standardebooks_api as se_t
from tests.integration import test_tapas_api as tapas_t
from tests.integration import test_webtoon_api as webtoon_t
from tests.unit.sources._http_helpers import Rig

RUNS = 20
IMAGES = Path(__file__).parent.parent / "fixtures" / "images"
TAPAS_NOW = 1789930000.0  # before the exp of the signed URLs in the recorded episode fixture


def p95(xs: list[float]) -> float:
    return sorted(xs)[math.ceil(0.95 * len(xs)) - 1]


def median(xs: list[float]) -> float:
    return sorted(xs)[len(xs) // 2]


def no_disk_reads(monkeypatch: pytest.MonkeyPatch) -> None:
    def boom(*a: object, **k: object) -> Any:
        raise AssertionError("a disk-tier file was read")

    monkeypatch.setattr(pathlib.Path, "read_bytes", boom)
    monkeypatch.setattr(pathlib.Path, "open", boom)


def settle(c: TestClient) -> None:
    f = c.app.state.fetcher  # type: ignore[attr-defined]
    f.verifier._interval = 0.0
    assert f.wait_idle(15) and f.verifier.wait_idle(15)


def until_ok(c: TestClient, url: str, timeout: float = 10.0) -> Any:
    end = time.monotonic() + timeout
    while True:
        r = c.get(url)
        if r.status_code != 202 or time.monotonic() > end:
            assert r.status_code == 200, r.text
            return r.json()
        time.sleep(0.01)


# ---- Tapas at `read`: S-2 (RAM) and S-6 (disk), adapter offline after warming ---------------------------------
class TapasWorld:
    """Tapas `read` is built but disabled (O-12); these speed tests enable it here, in the test only."""

    def __init__(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr("oneshelf.sources.tapas._READ_BUILT", True)
        self.offline = False
        self.upstream: list[str] = []
        self.adapter = TapasAdapter()
        monkeypatch.setattr(self.adapter, "_now_epoch", lambda: TAPAS_NOW)
        self.image = (IMAGES / "valid.png").read_bytes()

        def handle(req: httpx.Request) -> httpx.Response:
            if req.url.path == "/robots.txt":
                text = (tapas_t.FX / "robots-tapas.txt").read_text()
                return httpx.Response(200, text=text, headers={"content-type": "text/plain"})
            if self.offline:
                raise AssertionError(f"upstream request while offline: {req.url}")
            self.upstream.append(str(req.url))
            if req.url.host == "us-a.tapas.io":
                return httpx.Response(200, content=self.image, headers={"content-type": "image/png"})
            hit = tapas_t.ROUTES.get(str(req.url))
            if hit is None:
                return httpx.Response(404)
            return httpx.Response(
                200, content=(tapas_t.FX / hit[0]).read_bytes(), headers={"content-type": hit[1]}
            )

        self.rig = Rig(tmp_path / "r", handle, hosts=defaults.TAPAS_HOSTS, classes=self.adapter.host_classes)
        self.adapter.bind_stack(type("S", (), {"http": self.rig.http, "close": lambda s: None})())  # type: ignore[arg-type]


def tapas_client(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, *, ram_bytes: int
) -> Iterator[tuple[TestClient, TapasWorld]]:
    world = TapasWorld(tmp_path, monkeypatch)
    config = Config(data_dir=tmp_path / "data", ram_cache_bytes=ram_bytes)
    app = create_app(config, registry=SimpleRegistry([world.adapter]))
    with TestClient(app, base_url="http://127.0.0.1", client=("127.0.0.1", 50000)) as c:
        conn = connect(config.db_path)
        app.state.registry.apply(conn, "tapas", enabled=None, settings={"access": "read"})
        p = factories.make_profile(conn)
        c.cookies.set("oneshelf_session", factories.make_session(conn, p.id))
        conn.close()
        yield c, world


def open_unit(c: TestClient, uid: str) -> tuple[float, float]:
    t0 = time.perf_counter()
    assert c.get(f"/api/reader/units/{uid}").status_code == 200
    assert c.get(f"/api/reader/units/{uid}/pages").status_code == 200
    r = c.get(f"/api/reader/units/{uid}/pages/0?hint=view")
    t1 = time.perf_counter()
    assert r.status_code == 200, r.text
    return (t1 - t0) * 1000, 0.0


def tapas_unit(c: TestClient) -> str:
    r = c.post("/api/works/resolve", json={"source_id": "tapas", "source_key": "534", "language": "en"})
    assert r.status_code == 201
    track = r.json()["track_id"]
    end = time.monotonic() + 10
    while True:
        body = c.get(f"/api/tracks/{track}/units").json()
        if not body["catalog"]["refreshing"] or time.monotonic() > end:
            break
        time.sleep(0.05)
    (uid,) = [u["id"] for u in body["units"] if u["availability"] == "available"]
    return str(uid)


def test_s2_tapas_read_ram_tier(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    for c, world in tapas_client(tmp_path, monkeypatch, ram_bytes=64 * 2**20):
        uid = tapas_unit(c)
        open_unit(c, uid)  # warm: E29 + E30 + E31(0) once
        settle(c)
        world.offline = True
        calls = len(world.upstream)
        c.app.state.fetcher.unit_memo.clear()  # type: ignore[attr-defined]
        no_disk_reads(monkeypatch)
        totals, tiers = [], set()
        for _ in range(RUNS):
            totals.append(open_unit(c, uid)[0])
            tiers.add(c.get(f"/api/reader/units/{uid}/pages/0").headers["x-oneshelf-cache"])
        print(f"\nS-2 tapas@read ram: E29+E30+E31 p95 {p95(totals):.1f} ms (median {median(totals):.1f})")
        assert tiers == {"ram"} and len(world.upstream) == calls
        assert p95(totals) <= defaults.TARGET_CACHED_OPEN_MS


def test_s6_tapas_read_disk_tier(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    for c, world in tapas_client(tmp_path, monkeypatch, ram_bytes=0):
        uid = tapas_unit(c)
        open_unit(c, uid)
        settle(c)
        world.offline = True
        calls = len(world.upstream)
        c.app.state.fetcher.unit_memo.clear()  # type: ignore[attr-defined]
        totals, tiers = [], set()
        for _ in range(RUNS):
            totals.append(open_unit(c, uid)[0])
            tiers.add(c.get(f"/api/reader/units/{uid}/pages/0").headers["x-oneshelf-cache"])
        print(
            f"\nS-6 tapas@read local disk: E29+E30+E31 p95 {p95(totals):.1f} ms (median {median(totals):.1f})"
        )
        assert tiers == {"disk"} and len(world.upstream) == calls
        assert p95(totals) <= defaults.TARGET_DISK_OPEN_MS


def test_tapas_read_cold_first_page_overhead(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Local half of S-1b: with the network free, what we add on top of the two upstream requests (episode HTML on
    `site`, first image on `images`) must be a small part of the 2.5 s budget."""
    for c, world in tapas_client(tmp_path, monkeypatch, ram_bytes=64 * 2**20):
        uid = tapas_unit(c)
        t0 = time.perf_counter()
        open_unit(c, uid)
        cold = time.perf_counter() - t0
        print(
            f"\nS-1b local: tapas@read cold first page {cold * 1000:.0f} ms of {defaults.TARGET_FIRST_PAGE_COLD_WEBCOMIC_S} s"
        )
        assert cold <= defaults.TARGET_FIRST_PAGE_COLD_WEBCOMIC_S / 5
        episode = [u for u in world.upstream if "/episode/" in u]
        assert len(episode) == 1  # the episode HTML was fetched once, not once per call


def test_webtoon_read_is_not_built_so_it_has_no_page_numbers(tmp_path: Path) -> None:
    """O-11: if this fails, `read` landed for WEBTOON: add its S-2/S-6/S-1b copies of the Tapas tests above."""
    world = webtoon_t.World(tmp_path)
    config = Config(data_dir=tmp_path / "data")
    app = create_app(config, registry=SimpleRegistry([world.adapter]))
    with TestClient(app, base_url="http://127.0.0.1", client=("127.0.0.1", 50000)) as c:
        conn = connect(config.db_path)
        app.state.registry.apply(conn, "webtoon", enabled=None, settings={"access": "read"})
        p = factories.make_profile(conn)
        c.cookies.set("oneshelf_session", factories.make_session(conn, p.id))
        r = c.post(
            "/api/works/resolve", json={"source_id": "webtoon", "source_key": "en:95", "language": "en"}
        )
        track = r.json()["track_id"]
        end = time.monotonic() + 10
        while c.get(f"/api/tracks/{track}/units").json()["catalog"]["refreshing"] and time.monotonic() < end:
            time.sleep(0.05)
        units = c.get(f"/api/tracks/{track}/units").json()["units"]
        conn.close()
    assert {u["availability"] for u in units} == {"external"}


# ---- EPUB files: S-3 (RAM) and S-8 (cold, first spine item) ---------------------------------------------------
def epub_unit_safahat(c: TestClient) -> str:
    created = safahat_t.resolve(c)
    (u,) = safahat_t.units(c, created["track_id"])["units"]
    assert u["availability"] == "available"
    return str(u["id"])


def epub_unit_se(c: TestClient) -> str:
    r = c.post(
        "/api/works/resolve", json={"source_id": "standardebooks", "source_key": se_t.KEY, "language": "en"}
    )
    assert r.status_code == 201
    body = c.get(f"/api/tracks/{r.json()['track_id']}/units").json()
    return str(body["units"][0]["id"])


def serve_safahat(tmp_path: Path) -> Iterator[tuple[TestClient, Any]]:
    yield from safahat_t.serve(tmp_path, files=True)


def serve_se(tmp_path: Path) -> Iterator[tuple[TestClient, Any]]:
    world = se_t.World(tmp_path, "User-agent: *\nDisallow: /honeypot\n")
    for c in se_t.serve(world, Config(data_dir=tmp_path / "data")):
        yield c, world


EPUB_SOURCES: dict[str, tuple[Callable[..., Any], Callable[[TestClient], str]]] = {
    "safahat": (serve_safahat, epub_unit_safahat),
    "standardebooks": (serve_se, epub_unit_se),
}


@pytest.mark.parametrize("source", sorted(EPUB_SOURCES))
def test_s8_cold_first_spine_item_overhead(source: str, tmp_path: Path) -> None:
    """S-8 local: E29 -> E32 (until ready) -> E33(0) on a source whose download is free. The whole elapsed time IS the
    overhead; the plan allows download + 1 s, so it must fit in TARGET_BOOK_FILE_OVERHEAD_S on its own."""
    serve, unit = EPUB_SOURCES[source]
    for c, world in serve(tmp_path):
        uid = unit(c)
        t0 = time.perf_counter()
        assert c.get(f"/api/reader/units/{uid}").status_code == 200
        until_ok(c, f"/api/reader/units/{uid}/book")
        assert c.get(f"/api/reader/units/{uid}/book/spine/0").status_code == 200
        took = time.perf_counter() - t0
        print(
            f"\nS-8 local {source}: cold E29+E32+E33(0) {took * 1000:.0f} ms (download free), target {defaults.TARGET_BOOK_FILE_OVERHEAD_S} s over download"
        )
        assert took <= defaults.TARGET_BOOK_FILE_OVERHEAD_S
        downloads = [
            u
            for u in (x if isinstance(x, str) else x[1] for x in world.log)
            if "/downloads/" in u or u.endswith(".epub") or "/zip/refs/" in u
        ]
        assert len(downloads) == 1


@pytest.mark.parametrize("source", sorted(EPUB_SOURCES))
def test_s3_epub_ram_tier_offline(source: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    serve, unit = EPUB_SOURCES[source]
    for c, world in serve(tmp_path):
        uid = unit(c)
        c.get(f"/api/reader/units/{uid}")
        until_ok(c, f"/api/reader/units/{uid}/book")
        assert c.get(f"/api/reader/units/{uid}/book/spine/0").status_code == 200
        settle(c)
        before = len(world.log)
        no_disk_reads(monkeypatch)
        c.get(f"/api/reader/units/{uid}/book")  # session + unit memo
        times = []
        for _ in range(RUNS):
            t0 = time.perf_counter()
            assert c.get(f"/api/reader/units/{uid}/book").status_code == 200
            s = c.get(f"/api/reader/units/{uid}/book/spine/0")
            times.append((time.perf_counter() - t0) * 1000)
            assert s.status_code == 200 and s.headers["x-oneshelf-cache"] == "ram"
        print(f"\nS-3 {source} ram: E32+E33 p95 {p95(times):.1f} ms, median {median(times):.1f} ms")
        assert p95(times) <= defaults.TARGET_CACHED_OPEN_MS and len(world.log) == before


# ---- arXiv: S-7 over a text PDF through the real worker pool --------------------------------------------------
def arxiv_client(
    tmp_path: Path, *, ram_bytes: int, renderer: PoolPdfRenderer
) -> Iterator[tuple[TestClient, Any]]:
    world = arxiv_t.World(tmp_path, reduced=False)
    config = Config(data_dir=tmp_path / "data", ram_cache_bytes=ram_bytes)
    app = create_app(config, registry=SimpleRegistry([world.adapter]), pdf_renderer=renderer)
    with TestClient(app, base_url="http://127.0.0.1", client=("127.0.0.1", 50000)) as c:
        conn = connect(config.db_path)
        p = factories.make_profile(conn)
        c.cookies.set("oneshelf_session", factories.make_session(conn, p.id))
        conn.close()
        yield c, world


def arxiv_unit(c: TestClient) -> str:
    r = c.post("/api/works/resolve", json={"source_id": "arxiv", "source_key": "1109.2262", "language": "en"})
    assert r.status_code == 201
    return str(c.get(f"/api/tracks/{r.json()['track_id']}/units").json()["units"][0]["id"])


def test_s7_arxiv_cold_then_disk_then_ram(tmp_path: Path) -> None:
    renderer = PoolPdfRenderer(workers=defaults.PDF_RENDER_WORKERS)
    try:
        for c, world in arxiv_client(tmp_path, ram_bytes=64 * 2**20, renderer=renderer):
            uid = arxiv_unit(c)
            t0 = (
                time.perf_counter()
            )  # a brand-new pool: spawn + import pypdfium2 + info + render, download free
            assert c.get(f"/api/reader/units/{uid}").status_code == 200
            until_ok(c, f"/api/reader/units/{uid}/pages")
            assert c.get(f"/api/reader/units/{uid}/pages/0?hint=view").status_code == 200
            cold = time.perf_counter() - t0
            print(
                f"\nS-7 arxiv cold (pool spawn included): {cold * 1000:.0f} ms, target {defaults.TARGET_PDF_RENDER_OVERHEAD_S} s over download"
            )
            assert cold <= defaults.TARGET_PDF_RENDER_OVERHEAD_S
            settle(c)
            pdf_requests = len([u for _, u in world.log if "/pdf/" in u])
            totals, tiers = [], set()
            for _ in range(RUNS):
                t0 = time.perf_counter()
                c.get(f"/api/reader/units/{uid}")
                c.get(f"/api/reader/units/{uid}/pages")
                r = c.get(f"/api/reader/units/{uid}/pages/0?hint=view")
                totals.append((time.perf_counter() - t0) * 1000)
                tiers.add(r.headers["x-oneshelf-cache"])
            print(f"S-7 arxiv ram: E29+E30+E31 p95 {p95(totals):.1f} ms (median {median(totals):.1f})")
            assert tiers == {"ram"} and p95(totals) <= defaults.TARGET_PDF_RAM_OPEN_MS
            assert len([u for _, u in world.log if "/pdf/" in u]) == pdf_requests  # no second download
    finally:
        renderer.close()


def test_s7_arxiv_disk_tier(tmp_path: Path) -> None:
    renderer = PoolPdfRenderer(workers=defaults.PDF_RENDER_WORKERS)
    try:
        for c, _world in arxiv_client(tmp_path, ram_bytes=0, renderer=renderer):
            uid = arxiv_unit(c)
            c.get(f"/api/reader/units/{uid}")
            until_ok(c, f"/api/reader/units/{uid}/pages")
            c.get(f"/api/reader/units/{uid}/pages/0?hint=view")
            settle(c)
            c.app.state.fetcher.unit_memo.clear()  # type: ignore[attr-defined]
            totals, tiers = [], set()
            for _ in range(RUNS):
                t0 = time.perf_counter()
                c.get(f"/api/reader/units/{uid}")
                c.get(f"/api/reader/units/{uid}/pages")
                r = c.get(f"/api/reader/units/{uid}/pages/0?hint=view")
                totals.append((time.perf_counter() - t0) * 1000)
                tiers.add(r.headers["x-oneshelf-cache"])
            print(
                f"\nS-7 arxiv local disk: E29+E30+E31 p95 {p95(totals):.1f} ms (median {median(totals):.1f})"
            )
            assert tiers == {"disk"} and p95(totals) <= defaults.TARGET_PDF_DISK_OPEN_MS
    finally:
        renderer.close()


# ---- S-9 (local half): a repeated search is served from the 10-minute cache ------------------------------------
def test_s9_arxiv_search_repeat_costs_no_upstream_request(tmp_path: Path) -> None:
    renderer = PoolPdfRenderer(workers=1)
    try:
        for c, world in arxiv_client(tmp_path, ram_bytes=64 * 2**20, renderer=renderer):
            t0 = time.perf_counter()
            first = c.get("/api/sources/arxiv/search", params={"q": "diffusion"})
            cold = (time.perf_counter() - t0) * 1000
            api_calls = len([u for _, u in world.log if "/api/query" in u])
            times = []
            for _ in range(RUNS):
                t0 = time.perf_counter()
                again = c.get("/api/sources/arxiv/search", params={"q": "diffusion"})
                times.append((time.perf_counter() - t0) * 1000)
                assert again.json() == first.json()
            print(f"\nS-9 local arxiv search: first {cold:.1f} ms, repeat p95 {p95(times):.1f} ms")
            assert len([u for _, u in world.log if "/api/query" in u]) == api_calls == 1
            assert p95(times) <= defaults.TARGET_CACHED_OPEN_MS
    finally:
        renderer.close()
