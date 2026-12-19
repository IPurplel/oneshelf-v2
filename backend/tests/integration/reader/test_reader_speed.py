"""Opening-speed tests S-2...S-6 (ARCHITECTURE 8.6). Numbers are printed (run with -s) and asserted.

PERF-BENCH-004/005: repeated runs, percentiles rather than a single sample.
"""

from __future__ import annotations

import math
import pathlib
import time
from collections.abc import Callable
from typing import Any

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from oneshelf.app import create_app
from oneshelf.config import Config
from oneshelf.reader import epub as epub_mod
from oneshelf.settings import defaults
from oneshelf.sources import fake as fake_mod
from oneshelf.sources.base import HostClass, Priority, SourceRegistry
from oneshelf.sources.fake import FakeAdapter
from oneshelf.sources.registry_core import SimpleRegistry
from tests.integration.reader.conftest import Seeded

RUNS = 20


def p95(xs: list[float]) -> float:
    return sorted(xs)[math.ceil(0.95 * len(xs)) - 1]


def fetcher_of(c: TestClient) -> Any:
    return c.app.state.fetcher  # type: ignore[attr-defined]


def settle(c: TestClient) -> None:
    f = fetcher_of(c)
    f.verifier._interval = 0.0  # the verifier's 4/s throttle is not under test here: let it drain
    assert f.wait_idle(15) and f.verifier.wait_idle(15)


def no_disk_reads(monkeypatch: pytest.MonkeyPatch) -> None:
    def boom(*a: object, **k: object) -> Any:
        raise AssertionError("a disk-tier file was read")

    monkeypatch.setattr(pathlib.Path, "read_bytes", boom)
    monkeypatch.setattr(pathlib.Path, "open", boom)


def open_chapter(c: TestClient, uid: str) -> tuple[float, float]:
    """E29 + E30 + E31(0) in one go; returns (total_ms, e31_ms)."""
    t0 = time.perf_counter()
    assert c.get(f"/api/reader/units/{uid}").status_code == 200
    assert c.get(f"/api/reader/units/{uid}/pages").status_code == 200
    t1 = time.perf_counter()
    r = c.get(f"/api/reader/units/{uid}/pages/0?hint=view")
    t2 = time.perf_counter()
    assert r.status_code == 200
    return (t2 - t0) * 1000, (t2 - t1) * 1000


def test_s2_ram_tier_open(
    signed_in: TestClient, seed: Callable[..., Seeded], fake: FakeAdapter, monkeypatch: pytest.MonkeyPatch
) -> None:
    uid = seed().unit("fm-1").id
    open_chapter(signed_in, uid)  # warm: E29 + E30 + E31 once
    settle(signed_in)
    fake.offline()
    calls = len(fake.calls)
    fetcher_of(signed_in).unit_memo.clear()
    no_disk_reads(monkeypatch)
    totals, singles, tiers = [], [], set()
    for _ in range(RUNS):
        total, single = open_chapter(signed_in, uid)
        totals.append(total)
        singles.append(single)
        tiers.add(signed_in.get(f"/api/reader/units/{uid}/pages/0").headers["x-oneshelf-cache"])
    print(
        f"\nS-2 ram: E29+E30+E31 p95 {p95(totals):.1f} ms (median {sorted(totals)[RUNS // 2]:.1f}); "
        f"E30+E31 p95 {p95(singles):.1f} ms"
    )
    assert tiers == {"ram"} and len(fake.calls) == calls
    assert p95(totals) <= defaults.TARGET_CACHED_OPEN_MS


def test_s2_e31_alone_p95(
    signed_in: TestClient, seed: Callable[..., Seeded], fake: FakeAdapter, monkeypatch: pytest.MonkeyPatch
) -> None:
    uid = seed().unit("fm-1").id
    open_chapter(signed_in, uid)
    settle(signed_in)
    fake.offline()
    no_disk_reads(monkeypatch)
    signed_in.get(f"/api/reader/units/{uid}/pages/0")  # warm the session and unit memos
    times = []
    for _ in range(RUNS):
        t0 = time.perf_counter()
        r = signed_in.get(f"/api/reader/units/{uid}/pages/0?hint=view")
        times.append((time.perf_counter() - t0) * 1000)
        assert r.headers["x-oneshelf-cache"] == "ram"
    print(f"\nS-2 E31 alone: p95 {p95(times):.1f} ms, median {sorted(times)[RUNS // 2]:.1f} ms")
    assert p95(times) <= 20


def test_a_cached_page_opens_no_database_connection(
    signed_in: TestClient, seed: Callable[..., Seeded], monkeypatch: pytest.MonkeyPatch
) -> None:
    from oneshelf.db import connection

    uid = seed().unit("fm-1").id
    open_chapter(signed_in, uid)
    settle(signed_in)
    signed_in.get(f"/api/reader/units/{uid}/pages/0")  # session memo + unit memo warm
    opened: list[int] = []
    real = connection.connect
    monkeypatch.setattr(connection, "connect", lambda p: opened.append(1) or real(p))
    for _ in range(5):
        assert signed_in.get(f"/api/reader/units/{uid}/pages/0").headers["x-oneshelf-cache"] == "ram"
    assert opened == []


def test_hot_path_never_decodes(
    signed_in: TestClient, seed: Callable[..., Seeded], monkeypatch: pytest.MonkeyPatch
) -> None:
    uid = seed().unit("fm-1").id
    signed_in.get(f"/api/reader/units/{uid}/pages")
    settle(signed_in)
    fetcher_of(signed_in).verifier.enqueue = lambda key: (
        None
    )  # the verifier decodes off the hot path, by design

    def boom(*a: object, **k: object) -> Any:
        raise AssertionError("decoded on the hot path")

    monkeypatch.setattr(Image.Image, "load", boom)
    monkeypatch.setattr(Image.Image, "verify", boom)
    signed_in.app.state.caches.pages.evict(f"page:{uid}:v1:orig:1")  # type: ignore[attr-defined]
    assert signed_in.get(f"/api/reader/units/{uid}/pages/0").status_code == 200  # a hit
    r = signed_in.get(f"/api/reader/units/{uid}/pages/1")  # a miss: fetched, header-checked, served
    assert r.status_code == 200 and r.headers["x-oneshelf-cache"] == "miss"


def test_s3_epub_ram_tier(
    signed_in: TestClient, seed: Callable[..., Seeded], fake: FakeAdapter, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen: list[int] = []
    real = epub_mod.sanitize_xhtml

    def spy(*a: Any, **k: Any) -> str:
        seen.append(k["index"])
        return real(*a, **k)

    monkeypatch.setattr(epub_mod, "sanitize_xhtml", spy)
    uid = seed("fake-book").units[0].id
    signed_in.get(f"/api/reader/units/{uid}")
    t_end = time.monotonic() + 10
    while (
        r := signed_in.get(f"/api/reader/units/{uid}/book")
    ).status_code == 202 and time.monotonic() < t_end:
        time.sleep(0.02)
    assert r.status_code == 200
    assert signed_in.get(f"/api/reader/units/{uid}/book/spine/0").status_code == 200
    settle(signed_in)
    fake.offline()
    calls = len(fake.calls)
    no_disk_reads(monkeypatch)
    signed_in.get(f"/api/reader/units/{uid}/book")  # session + unit memo
    times = []
    for _ in range(RUNS):
        t0 = time.perf_counter()
        assert signed_in.get(f"/api/reader/units/{uid}/book").status_code == 200
        s = signed_in.get(f"/api/reader/units/{uid}/book/spine/0")
        times.append((time.perf_counter() - t0) * 1000)
        assert s.status_code == 200 and s.headers["x-oneshelf-cache"] == "ram"
    print(f"\nS-3 epub ram: E32+E33 p95 {p95(times):.1f} ms, median {sorted(times)[RUNS // 2]:.1f} ms")
    assert p95(times) <= 150 and len(fake.calls) == calls
    assert len(seen) == len(set(seen))  # each spine item was sanitised exactly once, never again


def test_s6_local_disk_tier(tmp_path: Any, fake_registry: SourceRegistry) -> None:
    from oneshelf.api.deps import SESSION_COOKIE
    from oneshelf.db.connection import connect
    from tests import factories

    cfg = Config(data_dir=tmp_path / "d", ram_cache_bytes=0)  # RAM tier disabled
    app = create_app(cfg, registry=fake_registry)
    fake = fake_registry.get("fake")
    with TestClient(app, base_url="http://127.0.0.1", client=("127.0.0.1", 50000)) as c:
        db = connect(cfg.db_path)
        member = factories.make_profile(db, name="M")
        work, track, units = factories.seed_fake(db)
        c.cookies.set(SESSION_COOKIE, factories.make_session(db, member.id))
        uid = next(u for u in units if u.source_key == "fm-1").id
        open_chapter(c, uid)
        settle(c)
        assert isinstance(fake, FakeAdapter)
        fake.offline()
        calls = len(fake.calls)
        fetcher_of(c).unit_memo.clear()
        totals, tiers = [], set()
        for _ in range(RUNS):
            total, _single = open_chapter(c, uid)
            totals.append(total)
            tiers.add(c.get(f"/api/reader/units/{uid}/pages/0").headers["x-oneshelf-cache"])
        db.close()
    print(
        f"\nS-6 local disk tier: E29+E30+E31 p95 {p95(totals):.1f} ms (median {sorted(totals)[RUNS // 2]:.1f})"
    )
    assert tiers == {"disk"} and len(fake.calls) == calls
    assert p95(totals) <= defaults.TARGET_DISK_OPEN_MS


# ---- S-4 / S-5: priorities under load -------------------------------------------------------------
LATENCY = 0.2
# S-4 is proven by ORDER (the VIEW fetch is among the first executed after it arrives; it was not queued behind the
# ~28 AHEAD/PREFETCH fetches at concurrency 2, which would take ~2.8 s). The wall-clock bound only guards against
# gross regressions, so it carries slack for a loaded CI machine instead of a 50 ms margin.
SLACK_S = 0.5


@pytest.fixture
def fake_registry() -> SourceRegistry:  # overrides conftest: a slow source with a class concurrency of 2
    classes = (HostClass("fake", ("fake.test",), rate_per_s=1000.0, burst=1000, concurrency=2),)
    return SimpleRegistry([FakeAdapter(latency_s=LATENCY, host_classes=classes)])


@pytest.fixture
def chapter30(monkeypatch: pytest.MonkeyPatch) -> None:
    real = fake_mod._page_count
    monkeypatch.setattr(fake_mod, "_page_count", lambda key: 30 if key.startswith("fl-") else real(key))


def test_s4_view_beats_queued_ahead_and_prefetch(
    signed_in: TestClient, seed: Callable[..., Seeded], fake: FakeAdapter, chapter30: None
) -> None:
    s = seed("fake-long", "ar")
    uid = s.units[0].id
    assert (
        signed_in.get(f"/api/reader/units/{uid}/pages").json()["count"] == 30
    )  # queues AHEAD + next chapter
    time.sleep(0.05)
    n0 = len(fake.executed)
    t0 = time.perf_counter()
    r = signed_in.get(f"/api/reader/units/{uid}/pages/20?hint=view")
    took = time.perf_counter() - t0
    print(f"\nS-4 ahead queue: page 20 at VIEW took {took * 1000:.0f} ms (latency {LATENCY * 1000:.0f} ms)")
    assert r.status_code == 200 and took <= LATENCY + SLACK_S
    started_at = fake.executed.index(("fetch_page", s.units[0].source_key, 20))
    assert started_at <= n0 + 1  # it did not wait behind the AHEAD/PREFETCH work queued before it


def test_s4_view_beats_a_prefetch_only_queue(
    signed_in: TestClient, seed: Callable[..., Seeded], fake: FakeAdapter, chapter30: None
) -> None:
    from oneshelf.reader.fetcher import UnitRef
    from oneshelf.reader.prefetch import Job

    s = seed("fake-long", "ar")
    u = s.units[1]
    # FastAPI builds each route's dependency state lazily on its first request (~20-30 ms on the merged app):
    # pay that outside the timed region so the bound measures queue priority, not cold-start.
    signed_in.get("/api/reader/units/no-such-unit/pages/0?hint=view")
    ref = UnitRef(u.id, "fake", u.source_key, "orig")
    f = fetcher_of(signed_in)
    f.descriptor(ref, Priority.VIEW)
    f.schedule(ref, [Job("page", ref, Priority.PREFETCH, i, u.id) for i in range(30)])
    time.sleep(0.05)
    n0 = len(fake.executed)
    t0 = time.perf_counter()
    r = signed_in.get(f"/api/reader/units/{u.id}/pages/25?hint=view")
    took = time.perf_counter() - t0
    print(f"\nS-4 prefetch queue: page 25 at VIEW took {took * 1000:.0f} ms")
    assert r.status_code == 200 and took <= LATENCY + SLACK_S
    started_at = fake.executed.index(("fetch_page", u.source_key, 25))
    assert started_at <= n0 + 1  # ahead of the 30 queued PREFETCH fetches


def test_s5_promotion_one_upstream_call(
    signed_in: TestClient, seed: Callable[..., Seeded], fake: FakeAdapter, chapter30: None
) -> None:
    s = seed("fake-long", "ar")
    uid = s.units[0].id
    signed_in.get(f"/api/reader/units/{uid}/pages")
    r = signed_in.get(f"/api/reader/units/{uid}/pages/5?hint=view")  # page 5 is still queued at AHEAD
    assert r.status_code == 200
    fetches = [c for c in fake.calls if c[0] == "fetch_page" and c[1] == s.units[0].source_key and c[2] == 5]
    assert len(fetches) == 1 and fetches[0][3] == Priority.VIEW


def test_view_page_granted_a_slot_late_does_not_time_out_while_its_fetch_runs(
    signed_in: TestClient, seed: Callable[..., Seeded], fake: FakeAdapter, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Review S5: the request waits GOVERNOR_MAX_WAIT_S (queue) plus the HTTP time, not the queue wait alone."""
    from oneshelf.reader.fetcher import UnitRef

    u = seed("fake-manga", "ar").units[0]
    fetcher_of(signed_in).descriptor(UnitRef(u.id, "fake", u.source_key, "orig"), Priority.VIEW)
    uid = u.id
    monkeypatch.setitem(defaults.GOVERNOR_MAX_WAIT_S, Priority.VIEW, 0.05)
    fake.latency_s = 0.4
    r = signed_in.get(f"/api/reader/units/{uid}/pages/1?hint=view")
    assert r.status_code == 200


def test_view_request_stats_no_disk_before_the_index_scan_has_finished(
    signed_in: TestClient, seed: Callable[..., Seeded], fake: FakeAdapter, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Review S2: after a restart (index scan still walking the HDD) E30/E31 must not stat every page of the chapter."""
    from oneshelf.reader.fetcher import UnitRef

    u = seed("fake-long", "ar").units[0]
    f = fetcher_of(signed_in)
    f.descriptor(UnitRef(u.id, "fake", u.source_key, "orig"), Priority.VIEW)
    for c in (f.caches.pages, f.caches.descriptors):
        c._scanned = False
    stats: list[str] = []
    real = pathlib.Path.is_file

    def spy(self: pathlib.Path, *a: Any, **k: Any) -> bool:
        stats.append(str(self))
        return real(self, *a, **k)

    signed_in.get(f"/api/reader/units/{u.id}")  # warm the unit memo (E29) outside the measurement
    monkeypatch.setattr(pathlib.Path, "is_file", spy)
    stats.clear()
    assert signed_in.get(f"/api/reader/units/{u.id}/pages").status_code == 200  # E30
    assert signed_in.get(f"/api/reader/units/{u.id}/pages/3?hint=view").status_code == 200  # E31
    page_stats = [s for s in stats if str(f.caches.pages._root) in s]
    assert page_stats == []
