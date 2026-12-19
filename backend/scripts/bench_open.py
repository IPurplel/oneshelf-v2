#!/usr/bin/env python3
"""Live open-time bench (home server only; never in CI). ARCHITECTURE 8.6, S-1 / S-1a / S-2 / S-6 / S-7.

Cold run (default): for N chapters of the source that are most likely not cached, times E29 -> E30 -> E31(0, hint=view)
to the last byte. Exits non-zero if the median or any run misses the target. The chapters are saved to a state file.
`--cached` re-opens the saved chapters (RAM tier, S-2); `--cached --cold-ram` after a server restart or with
ONESHELF_RAM_CACHE_MIB=0 (HDD tier, S-6). Budgets are never raised to pass: a miss is reported with Server-Timing.

The owner PIN is never an argument: a profile with a PIN asks on the terminal (or ONESHELF_BENCH_PIN).
"""

from __future__ import annotations

import argparse
import getpass
import json
import os
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from _common import Api, Verdict, median, random_pin

from oneshelf.settings import defaults

TARGETS: dict[str, float] = {
    "mangadex": defaults.TARGET_FIRST_PAGE_COLD_S,
    "3asq": defaults.TARGET_FIRST_PAGE_COLD_3ASQ_S,
    "noorbook": defaults.TARGET_PDF_RENDER_OVERHEAD_S,
    "fake": defaults.TARGET_FIRST_PAGE_COLD_S,
}
DEFAULT_QUERY = {"mangadex": "berserk", "3asq": "ون", "noorbook": "رواية", "fake": "fake"}
# 3asq's target is a median target only (its chapter HTML sits behind a 1-per-3-s budget)
MEDIAN_ONLY = {"3asq", "noorbook"}


def verdict(times_s: list[float], *, target_s: float, per_run: bool = True) -> Verdict:
    v = Verdict()
    med = median(times_s)
    if med > target_s:
        v.fail(f"median {med:.2f}s exceeds target {target_s:.2f}s")
    if per_run:
        for i, t in enumerate(times_s, 1):
            if t > target_s:
                v.fail(f"run {i} took {t:.2f}s, target {target_s:.2f}s")
    return v


def cached_verdict(runs: list[tuple[float, str]], *, target_ms: float, tier: str) -> Verdict:
    v = Verdict()
    for i, (t, got) in enumerate(runs, 1):
        if t * 1000 > target_ms:
            v.fail(f"run {i} took {t * 1000:.0f} ms, target {target_ms:.0f} ms")
        if got != tier:
            v.fail(f"run {i} was served from '{got}', expected '{tier}'")
    return v


@dataclass
class Opened:
    unit_id: str
    title: str
    total_s: float
    e29_s: float
    e30_s: float
    e31_s: float
    cache: str
    timing: str
    prepare_s: float = 0.0


def open_first_page(api: Api, unit_id: str, title: str = "") -> Opened:
    """E29 -> E30 -> E31(0, hint=view). A PDF still downloading (202) is waited out and reported as `prepare_s`."""
    _, e29 = api.timed(f"/reader/units/{unit_id}")
    prepare = 0.0
    while True:
        pages, e30 = api.timed(f"/reader/units/{unit_id}/pages")
        if pages.status_code != 202:
            break
        prepare += e30 + 0.25
        time.sleep(0.25)
    url = pages.json()["pages"][0]["url"]
    img, e31 = api.timed(url.removeprefix("/api"))
    return Opened(
        unit_id=unit_id,
        title=title,
        total_s=e29 + e30 + e31,
        e29_s=e29,
        e30_s=e30,
        e31_s=e31,
        cache=img.headers.get("x-oneshelf-cache", "?"),
        timing=img.headers.get("server-timing", ""),
        prepare_s=prepare,
    )


def login(api: Api, profile_name: str | None, bootstrap: bool) -> None:
    state = api.json("GET", "/session")
    if state["setup_required"]:
        if not bootstrap:
            sys.exit(
                "this server has no profiles yet; finish setup in the browser (or use --bootstrap on a test server)"
            )
        api.json(
            "POST",
            "/setup",
            json={
                "name": "Bench",
                "avatar": "B",
                "color": "forest",
                "ui_language": "en",
                "pin": random_pin(),
            },
        )
        return
    profiles = api.json("GET", "/profiles")["items"]
    pick = next((p for p in profiles if profile_name and p["name"] == profile_name), None)
    pick = pick or next((p for p in profiles if not p["has_pin"]), profiles[0])
    body: dict[str, Any] = {"profile_id": pick["id"], "client_label": "bench"}
    if pick["has_pin"]:
        body["pin"] = os.environ.get("ONESHELF_BENCH_PIN") or getpass.getpass("Owner PIN: ")
    api.json("PUT", "/session", json=body)


def pick_chapters(api: Api, source: str, query: str, n: int, only: list[str]) -> list[tuple[str, str]]:
    if only:
        return [(u, u) for u in only]
    langs = ["ar", "en"]
    found: list[tuple[str, str]] = []
    for page in (1, 2, 3):
        res = api.json("GET", f"/sources/{source}/search", params={"q": query, "page": page, "lang": langs})
        for item in res["items"]:
            if len(found) >= n:
                break
            if item["content_type"] in ("book", "novel") and source != "noorbook":
                continue  # EPUB books have no page list; only Noor Book PDFs read as pages
            r = api.json(
                "POST", "/works/resolve", json={"source_id": source, "source_key": item["source_key"]}
            )
            units = api.json("GET", f"/tracks/{r['track_id']}/units")["units"]
            ok = [u for u in units if u["availability"] == "available" and not u["missing"]]
            if ok:
                u = ok[len(ok) // 2]
                found.append((u["id"], f"{item['title']} / {u['number'] or u['title']}"))
        if len(found) >= n or not res.get("next_page"):
            break
    return found


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--base", default="http://127.0.0.1:8420")
    ap.add_argument("--source", default="mangadex", choices=sorted(TARGETS))
    ap.add_argument("-n", type=int, default=5, help="chapters (default 5)")
    ap.add_argument("--query", help="search used to pick chapters")
    ap.add_argument(
        "--chapter", action="append", default=[], help="unit id to open (repeatable; skips the search)"
    )
    ap.add_argument("--profile", help="profile name (default: first profile without a PIN)")
    ap.add_argument("--cached", action="store_true", help="re-open the chapters of the last cold run")
    ap.add_argument(
        "--cold-ram", action="store_true", help="with --cached: expect the HDD tier (after a restart)"
    )
    ap.add_argument("--state", default=".bench-open-state.json")
    ap.add_argument(
        "--bootstrap", action="store_true", help="TEST SERVERS ONLY: create an owner with a random PIN"
    )
    a = ap.parse_args(argv)

    api = Api(a.base)
    try:
        login(api, a.profile, a.bootstrap)
        state_path = Path(a.state)
        if a.cached:
            saved = json.loads(state_path.read_text())
            chapters = [tuple(c) for c in saved["chapters"]]
        else:
            chapters = pick_chapters(api, a.source, a.query or DEFAULT_QUERY[a.source], a.n, a.chapter)
            if len(chapters) < a.n and not a.chapter:
                print(f"only {len(chapters)} chapters found; widen --query", file=sys.stderr)
        if not chapters:
            print("no chapters to open", file=sys.stderr)
            return 2
        if a.cached and a.cold_ram:
            print(
                "Expecting the disk tier: restart the server first (or ONESHELF_RAM_CACHE_MIB=0). Optional, as root on\n"
                "the host, for the no-page-cache number:  sync; echo 3 > /proc/sys/vm/drop_caches"
            )
        rows = [open_first_page(api, u, t) for u, t in chapters]
        print(f"{'chapter':40} {'E29':>7} {'E30':>7} {'E31':>7} {'total':>7}  cache  server-timing")
        for r in rows:
            print(
                f"{r.title[:40]:40} {r.e29_s:7.3f} {r.e30_s:7.3f} {r.e31_s:7.3f} {r.total_s:7.3f}  {r.cache:5}  {r.timing}"
                + (f"  download={r.prepare_s:.2f}s" if r.prepare_s else "")
            )
        times = [r.total_s for r in rows]
        print(f"median {median(times):.3f}s  max {max(times):.3f}s  (seconds, to last byte)")
        if a.cached:
            tier = "disk" if a.cold_ram else "ram"
            target = defaults.TARGET_DISK_OPEN_MS if a.cold_ram else defaults.TARGET_CACHED_OPEN_MS
            v = cached_verdict([(r.total_s, r.cache) for r in rows], target_ms=target, tier=tier)
        else:
            state_path.write_text(json.dumps({"source": a.source, "chapters": chapters}))
            v = verdict(times, target_s=TARGETS[a.source], per_run=a.source not in MEDIAN_ONLY)
        for reason in v.reasons:
            print("MISS:", reason)
        print("RESULT:", "pass" if v.ok else "FAIL")
        return 0 if v.ok else 1
    finally:
        api.close()


if __name__ == "__main__":
    sys.exit(main())
