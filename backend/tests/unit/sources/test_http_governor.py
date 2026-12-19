"""SourceHttp under the real Governor with the MangaDex budgets (ARCHITECTURE 7.3)."""

from __future__ import annotations

from pathlib import Path

import httpx

from oneshelf.settings import defaults
from oneshelf.sources.base import HostClass, Priority
from oneshelf.sources.governor import check_caps
from tests.unit.sources._http_helpers import Rig, robots_ok, routes


def md_classes() -> tuple[HostClass, ...]:
    c = defaults.MANGADEX_CLASSES
    return (
        HostClass("api", ("api.mangadex.org",), **c["api"]),  # type: ignore[arg-type]
        HostClass("athome", ("api.mangadex.org",), path_prefix="/at-home/server/", **c["athome"]),  # type: ignore[arg-type]
        HostClass("nodes", ("*.mangadex.network",), **c["nodes"]),  # type: ignore[arg-type]
        HostClass("uploads", ("uploads.mangadex.org",), **c["uploads"]),  # type: ignore[arg-type]
    )


def test_no_budget_exceeds_cap() -> None:
    check_caps("mangadex", md_classes())


def test_athome_charged_to_athome_and_api(tmp_path: Path) -> None:
    r = Rig(tmp_path, routes({}), classes=md_classes())
    assert r.governor.classes_for(httpx.URL("https://api.mangadex.org/at-home/server/x")) == ["api", "athome"]
    assert r.governor.classes_for(httpx.URL("https://api.mangadex.org/manga")) == ["api"]


def test_node_hosts_have_independent_buckets(tmp_path: Path) -> None:
    r = Rig(
        tmp_path,
        lambda req: robots_ok() if req.url.path == "/robots.txt" else httpx.Response(200, json={}),
        classes=md_classes(),
    )
    r.http.get_json("https://a.mangadex.network/x", priority=Priority.VIEW)
    r.http.get_json("https://b.mangadex.network/x", priority=Priority.VIEW)
    snap = r.governor.snapshot()
    assert "nodes@a.mangadex.network" in snap and "nodes@b.mangadex.network" in snap
    assert snap["nodes@a.mangadex.network"].tokens < 8


def test_two_hundred_requests_never_exceed_any_class_rate(tmp_path: Path) -> None:
    r = Rig(tmp_path, routes({"/manga": httpx.Response(200, json={})}), classes=md_classes())
    stamps: list[float] = []
    for _ in range(200):
        r.http.get_json("https://api.mangadex.org/manga", priority=Priority.INTERACTIVE)
        stamps.append(r.clock.t)
    api = defaults.MANGADEX_CLASSES["api"]
    rate, burst = float(api["rate_per_s"]), int(api["burst"])  # type: ignore[call-overload, arg-type]
    for i, t in enumerate(stamps):
        window = [s for s in stamps if t - 1.0 < s <= t]
        assert len(window) <= burst + 1 + rate, (i, len(window))
    # overall: tokens available = burst + rate * elapsed
    assert burst + rate * (stamps[-1] - 1000.0) + 1 >= 200
