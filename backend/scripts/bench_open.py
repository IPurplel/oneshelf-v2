#!/usr/bin/env python3
"""Live open-time bench (home server only; never in CI). ARCHITECTURE 8.6, S-1 / S-1a / S-1b / S-2 / S-6 / S-7 / S-8.

Cold run (default): for N chapters of the source that are most likely not cached, times E29 -> E30 -> E31(0, hint=view)
to the last byte. Exits non-zero if the median or any run misses the target. The chapters are saved to a state file.
`--cached` re-opens the saved chapters (RAM tier, S-2); `--cached --cold-ram` after a server restart or with
ONESHELF_RAM_CACHE_MIB=0 (HDD tier, S-6). Budgets are never raised to pass: a miss is reported with Server-Timing.

Phase-2 sources (`--source webtoon|tapas|safahat|arxiv|standardebooks`):
  webtoon, tapas   S-1b, first page <= 2.5 s median, ONLY at access `read` (refused otherwise). They have no search:
                   pass the series with `--url https://...` (repeatable); the first free episode is opened.
  safahat,         EPUB: S-8. Reports download time (from the 202 progress of E32) and the overhead after it
  standardebooks   (parse + first spine item) separately; the target is overhead <= 1 s per run. safahat needs
                   SAFAHAT_BOOK_FILES_ENABLED (else its book is "open on Safahat" and there is nothing to time).
  arxiv            PDF pages: like Noor Book (median of the post-download overhead <= 1 s). A second paper within
                   15 s of the last arxiv.org request waits for the Crawl-delay: that wait shows as `download=`.
S-9 (search first answer, medians, live): `--search-timing`, no chapters opened; arXiv's target is 4 s, the rest 3 s.

Phase 3 (files; needs an owner PIN where the profile has one, via getpass or ONESHELF_BENCH_PIN, never an argument):
  --local            S-10/S-11: queue downloads of the chosen chapters (E47), wait until they are files, then open them.
                     Expect `X-OneShelf-Cache: local|ram`; RAM <= 150 ms. `--local --cached` re-opens the saved chapters
                     (RAM tier); `--local --cached --cold-ram` expects the content HDD (p95 <= 400 ms): start the server with
                     ONESHELF_RAM_CACHE_MIB=0 (a plain restart is not enough, the start-up warm-up refills RAM).
  --during-download N  S-12c: queue downloads of N further chapters and open the --n chapters (cold, S-1) while they run.
  --during-backup    S-13: start a backup (E56) and open the chapters while it runs; prints the backup duration. With
                     --cached --cold-ram this is the S-6 p95 during a backup.

The owner PIN is never an argument: a profile with a PIN asks on the terminal (or ONESHELF_BENCH_PIN).
"""

from __future__ import annotations

import argparse
import getpass
import json
import os
import sys
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from _common import Api, ApiError, Verdict, median, percentile, random_pin

from oneshelf.settings import defaults

TARGETS: dict[str, float] = {
    "mangadex": defaults.TARGET_FIRST_PAGE_COLD_S,
    "3asq": defaults.TARGET_FIRST_PAGE_COLD_3ASQ_S,
    "noorbook": defaults.TARGET_PDF_RENDER_OVERHEAD_S,
    "fake": defaults.TARGET_FIRST_PAGE_COLD_S,
    "webtoon": defaults.TARGET_FIRST_PAGE_COLD_WEBCOMIC_S,
    "tapas": defaults.TARGET_FIRST_PAGE_COLD_WEBCOMIC_S,
    "safahat": defaults.TARGET_BOOK_FILE_OVERHEAD_S,
    "standardebooks": defaults.TARGET_BOOK_FILE_OVERHEAD_S,
    "arxiv": defaults.TARGET_PDF_RENDER_OVERHEAD_S,
}
DEFAULT_QUERY = {
    "mangadex": "berserk",
    "3asq": "ون",
    "noorbook": "رواية",
    "fake": "fake",
    "safahat": "تاريخ",
    "standardebooks": "sherlock",
    "arxiv": "diffusion",
}
# WEBTOON and Tapas robots-disallow search: their series are named by pasted URL (E20), and only `read` has pages.
URL_ONLY = {"webtoon", "tapas"}
NEEDS_READ_ACCESS = {"webtoon", "tapas"}
EPUB_SOURCES = {"safahat", "standardebooks"}  # E32/E33, not E30/E31
SEARCH_TARGETS = {
    "arxiv": defaults.TARGET_SEARCH_FIRST_ANSWER_ARXIV_S
}  # S-9; everyone else TARGET_SEARCH_FIRST_ANSWER_S
# 3asq's target is a median target only (its chapter HTML sits behind a 1-per-3-s budget)
MEDIAN_ONLY = {"3asq", "noorbook", "arxiv"}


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


LOCAL_TIERS_RAM = frozenset({"ram", "local"})
LOCAL_TIERS_DISK = frozenset({"local"})


def local_verdict(
    runs: list[tuple[float, str]], *, target_ms: float, tiers: frozenset[str], p95: bool
) -> Verdict:
    """S-10/S-11 live: every run is served from a local tier. With ``p95`` (the content HDD, RAM cold) the target is
    the 95th percentile of the run times; otherwise (RAM) each run must meet it."""
    v = Verdict()
    for i, (_, got) in enumerate(runs, 1):
        if got not in tiers:
            v.fail(f"run {i} was served from '{got}', expected one of {sorted(tiers)}")
    times_ms = [t * 1000 for t, _ in runs]
    if p95:
        top = percentile(times_ms, 95)
        if top > target_ms:
            v.fail(f"p95 {top:.0f} ms exceeds target {target_ms:.0f} ms")
    else:
        for i, t in enumerate(times_ms, 1):
            if t > target_ms:
                v.fail(f"run {i} took {t:.0f} ms, target {target_ms:.0f} ms")
    return v


def overlap_verdict(active_flags: list[bool], *, what: str) -> Verdict:
    """S-12c/S-13 only mean something when the opens really ran while the download/backup was going: the flags say,
    for each open, whether it started while the side load was still active. At least half of them must have."""
    v = Verdict()
    if not active_flags or sum(active_flags) * 2 < len(active_flags):
        v.fail(f"{what} was no longer running for most of the opens: not a valid overlap, queue more work")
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


@dataclass
class EpubOpened:
    """E29 -> E32 (polled through 202) -> E33(0). `download_s` is the part the source dictates (S-8 allows it in full)."""

    unit_id: str
    title: str
    download_s: float
    parse_s: float
    spine_s: float
    cache: str
    timing: str

    @property
    def overhead_s(self) -> float:
        return self.parse_s + self.spine_s

    @property
    def total_s(self) -> float:
        return self.download_s + self.overhead_s


def download_done_at(polls: list[tuple[float, int, int | None]]) -> float | None:
    """From the 202 bodies of E32 as (seconds since the first request, received_bytes, total_bytes): when the file was
    complete, or None when the progress never showed it (then the whole wait is counted as overhead: pessimistic)."""
    for t, got, total in polls:
        if total is not None and got >= total:
            return t
    return None


def open_first_spine(api: Api, unit_id: str, title: str = "") -> EpubOpened:
    _, e29 = api.timed(f"/reader/units/{unit_id}")
    t0 = time.perf_counter()
    polls: list[tuple[float, int, int | None]] = []
    while True:
        r = api.request("GET", f"/reader/units/{unit_id}/book")
        _ = r.content
        now = time.perf_counter() - t0
        if r.status_code != 202:
            break
        body = r.json()
        polls.append((now, int(body.get("received_bytes", 0)), body.get("total_bytes")))
        time.sleep(0.05)
    ready = time.perf_counter() - t0
    spine, e33 = api.timed(f"/reader/units/{unit_id}/book/spine/0")
    done = download_done_at(polls)
    download = min(done, ready) if done is not None else 0.0
    return EpubOpened(
        unit_id=unit_id,
        title=title,
        download_s=download,
        parse_s=ready - download + e29,
        spine_s=e33,
        cache=spine.headers.get("x-oneshelf-cache", "?"),
        timing=spine.headers.get("server-timing", ""),
    )


def epub_verdict(rows: list[EpubOpened], *, target_s: float) -> Verdict:
    v = Verdict()
    for i, r in enumerate(rows, 1):
        if r.overhead_s > target_s:
            v.fail(
                f"run {i}: overhead {r.overhead_s:.2f}s after a {r.download_s:.2f}s download, target {target_s:.2f}s"
            )
    return v


def access_problem(source: str, info: dict[str, Any]) -> str | None:
    """S-1b exists only at access `read`; a source left at link/catalog has no pages to time."""
    if source not in NEEDS_READ_ACCESS:
        return None
    level = (info.get("settings") or {}).get("access")
    if level == "read":
        return None
    return f"{source} is at access '{level}': S-1b applies only at 'read' (owner: Settings > Sources). Nothing timed."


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


def first_available(api: Api, track_id: str, *, middle: bool) -> dict[str, Any] | None:
    units = api.json("GET", f"/tracks/{track_id}/units")["units"]
    ok = [u for u in units if u["availability"] == "available" and not u["missing"]]
    if not ok:
        return None
    return ok[len(ok) // 2] if middle else ok[0]


def pick_chapters(
    api: Api,
    source: str,
    query: str,
    n: int,
    only: list[str],
    urls: list[str] | None = None,
    *,
    epub: bool = False,
) -> list[tuple[str, str]]:
    if only:
        return [(u, u) for u in only]
    found: list[tuple[str, str]] = []
    if (
        source in URL_ONLY
    ):  # no search (robots): a pasted series URL is the only way in; its first free episode opens
        for url in urls or []:
            res = api.json("GET", f"/sources/{source}/search", params={"q": url})
            for item in res["items"][:1]:
                r = api.json(
                    "POST", "/works/resolve", json={"source_id": source, "source_key": item["source_key"]}
                )
                u = first_available(api, r["track_id"], middle=False)
                if u:
                    found.append((u["id"], f"{item['title']} / {u['number'] or u['title']}"))
        return found[:n]
    langs = ["ar", "en"]
    for page in (1, 2, 3):
        res = api.json("GET", f"/sources/{source}/search", params={"q": query, "page": page, "lang": langs})
        for item in res["items"]:
            if len(found) >= n:
                break
            is_book = item["content_type"] in ("book", "novel")
            if is_book != epub and source not in ("arxiv", "noorbook"):
                continue  # EPUB books have no page list (and PDF sources no spine): pick the kind being timed
            if source == "noorbook" and is_book:
                continue
            r = api.json(
                "POST", "/works/resolve", json={"source_id": source, "source_key": item["source_key"]}
            )
            u = first_available(api, r["track_id"], middle=True)
            if u:
                found.append((u["id"], f"{item['title']} / {u['number'] or u['title']}"))
        if len(found) >= n or not res.get("next_page"):
            break
    return found


def search_timing(api: Api, source: str, queries: list[str]) -> int:
    """S-9: the first search answer, cold then repeated (10-minute cache). Medians per the plan; live only."""
    target = SEARCH_TARGETS.get(source, defaults.TARGET_SEARCH_FIRST_ANSWER_S)
    cold: list[float] = []
    print(f"{'query':30} {'cold':>7} {'repeat':>7}")
    for q in queries:
        params = {"q": q, "page": 1, "lang": ["ar", "en"]}
        r1, t1 = api.timed(f"/sources/{source}/search", params=params)
        _, t2 = api.timed(f"/sources/{source}/search", params=params)
        cold.append(t1)
        print(f"{q[:30]:30} {t1:7.3f} {t2:7.3f}  items={len(r1.json()['items'])}")
    v = verdict(cold, target_s=target, per_run=False)
    print(f"S-9 median {median(cold):.3f}s target {target:.1f}s")
    for reason in v.reasons:
        print("MISS:", reason)
    print("RESULT:", "pass" if v.ok else "FAIL")
    return 0 if v.ok else 1


def run_epub(
    api: Api,
    a: argparse.Namespace,
    chapters: list[tuple[str, str]],
    state_path: Path,
    before_each: Callable[[], None] | None = None,
) -> tuple[int, Verdict]:
    rows: list[EpubOpened] = []
    for u, t in chapters:
        if before_each is not None:
            before_each()
        rows.append(open_first_spine(api, u, t))
    print(f"{'book':40} {'download':>8} {'parse':>7} {'spine':>7} {'overhead':>8}  cache  server-timing")
    for r in rows:
        print(
            f"{r.title[:40]:40} {r.download_s:8.3f} {r.parse_s:7.3f} {r.spine_s:7.3f} {r.overhead_s:8.3f}  {r.cache:5}  {r.timing}"
        )
    print(
        f"median overhead {median([r.overhead_s for r in rows]):.3f}s  median download {median([r.download_s for r in rows]):.3f}s"
    )
    if a.local and a.cached:  # S-11: after the first open, 150 ms from RAM, 400 ms p95 from the content disk
        v = local_verdict(
            [(r.spine_s, r.cache) for r in rows],
            target_ms=defaults.TARGET_LOCAL_DISK_OPEN_MS if a.cold_ram else defaults.TARGET_LOCAL_RAM_OPEN_MS,
            tiers=LOCAL_TIERS_DISK if a.cold_ram else LOCAL_TIERS_RAM,
            p95=a.cold_ram,
        )
    elif a.local:  # S-11: the first ever open of a local EPUB (sanitize included) within 1 s
        v = local_verdict(
            [(r.overhead_s, r.cache) for r in rows],
            target_ms=defaults.TARGET_LOCAL_EPUB_FIRST_OPEN_MS,
            tiers=LOCAL_TIERS_RAM,
            p95=False,
        )
    elif a.cached:
        v = cached_verdict(
            [(r.spine_s, r.cache) for r in rows],
            target_ms=defaults.TARGET_DISK_OPEN_MS if a.cold_ram else defaults.TARGET_CACHED_OPEN_MS,
            tier="disk" if a.cold_ram else "ram",
        )
    else:
        v = epub_verdict(rows, target_s=TARGETS.get(a.source, defaults.TARGET_BOOK_FILE_OVERHEAD_S))
    return 0, v


def start_downloads(api: Api, unit_ids: list[str]) -> list[str]:
    """E47: queue downloads (units that are already files are skipped by the server). Returns the new job ids."""
    if not unit_ids:
        return []
    body = api.json("POST", "/files/downloads", json={"unit_ids": unit_ids})
    for sk in body["skipped"]:
        print(f"  not queued: {sk['unit_id']} ({sk['reason']})")
    return [j["id"] for j in body["created"]]


def wait_downloads(api: Api, job_ids: list[str], *, timeout_s: float = 900.0) -> dict[str, str]:
    """Poll E46 until none of the jobs is active; returns job id -> final state."""
    wanted = set(job_ids)
    end = time.monotonic() + timeout_s
    while wanted:
        active = {j["id"] for j in api.json("GET", "/files/jobs", params={"scope": "active"})["jobs"]}
        if not (wanted & active):
            break
        if time.monotonic() > end:
            raise ApiError(0, "TIMEOUT", "waiting for downloads")
        time.sleep(1.0)
    done = {j["id"]: j["state"] for j in api.json("GET", "/files/jobs", params={"scope": "finished"})["jobs"]}
    return {i: done.get(i, "unknown") for i in job_ids}


def downloads_active(api: Api, job_ids: list[str]) -> bool:
    active = {j["id"] for j in api.json("GET", "/files/jobs", params={"scope": "active"})["jobs"]}
    return bool(set(job_ids) & active)


def backup_running(api: Api) -> bool:
    return bool(api.json("GET", "/backups")["running"])


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--base", default="http://127.0.0.1:8420")
    ap.add_argument("--source", default="mangadex", choices=sorted(TARGETS))
    ap.add_argument("-n", type=int, default=5, help="chapters (default 5)")
    ap.add_argument("--query", help="search used to pick chapters")
    ap.add_argument(
        "--chapter", action="append", default=[], help="unit id to open (repeatable; skips the search)"
    )
    ap.add_argument("--url", action="append", default=[], help="webtoon/tapas: a series URL (repeatable)")
    ap.add_argument(
        "--epub", action="store_true", help="time E32/E33 (EPUB) even for a source not known to be one"
    )
    ap.add_argument(
        "--search-timing",
        action="store_true",
        help="S-9: time the first search answer (cold, then repeated) for --search-query values; opens nothing",
    )
    ap.add_argument(
        "--search-query",
        action="append",
        default=[],
        help="with --search-timing (repeatable; default: --query)",
    )
    ap.add_argument("--profile", help="profile name (default: first profile without a PIN)")
    ap.add_argument("--cached", action="store_true", help="re-open the chapters of the last cold run")
    ap.add_argument(
        "--cold-ram", action="store_true", help="with --cached: expect the HDD tier (after a restart)"
    )
    ap.add_argument(
        "--local",
        action="store_true",
        help="S-10/S-11: download the chapters first, then time the local opens",
    )
    ap.add_argument(
        "--during-download",
        type=int,
        default=0,
        metavar="N",
        help="S-12c: queue N further chapters and time the opens while they download",
    )
    ap.add_argument(
        "--during-backup", action="store_true", help="S-13: start a backup and time the opens while it runs"
    )
    ap.add_argument("--state", default=".bench-open-state.json")
    ap.add_argument(
        "--bootstrap", action="store_true", help="TEST SERVERS ONLY: create an owner with a random PIN"
    )
    a = ap.parse_args(argv)

    api = Api(a.base)
    try:
        login(api, a.profile, a.bootstrap)
        info = next((i for i in api.json("GET", "/sources")["items"] if i["id"] == a.source), None)
        if info is None or info["status"] == "unavailable":
            print(
                f"{a.source} is not available on this server: {info and info.get('status_detail')}",
                file=sys.stderr,
            )
            return 2
        problem = access_problem(a.source, info)
        if problem:
            print(problem, file=sys.stderr)
            return 2
        if a.search_timing:
            if a.source in URL_ONLY:
                print(f"{a.source} has no search (robots); S-9 does not apply", file=sys.stderr)
                return 2
            return search_timing(api, a.source, a.search_query or [a.query or DEFAULT_QUERY[a.source]])
        epub = a.epub or a.source in EPUB_SOURCES
        state_path = Path(a.state)
        extra = max(0, a.during_download)
        queued: list[tuple[str, str]] = []
        if a.cached:
            saved = json.loads(state_path.read_text())
            chapters = [tuple(c) for c in saved["chapters"]]
        else:
            if a.source in URL_ONLY and not (a.url or a.chapter):
                print(f"{a.source} needs --url <series url> (it has no search)", file=sys.stderr)
                return 2
            chapters = pick_chapters(
                api,
                a.source,
                a.query or DEFAULT_QUERY.get(a.source, ""),
                a.n + extra,
                a.chapter,
                a.url,
                epub=epub,
            )
            if len(chapters) < a.n + extra and not a.chapter:
                print(f"only {len(chapters)} chapters found; widen --query", file=sys.stderr)
            if extra:  # the first `extra` chapters download in the background; the rest are the ones timed
                queued, chapters = chapters[:extra], chapters[extra:]
        if not chapters:
            print("no chapters to open", file=sys.stderr)
            return 2
        if a.cached and a.cold_ram:
            print(
                "Expecting the disk tier: restart the server first (or ONESHELF_RAM_CACHE_MIB=0). Optional, as root on\n"
                "the host, for the no-page-cache number:  sync; echo 3 > /proc/sys/vm/drop_caches"
            )
        if a.local and not a.cached:
            ids = start_downloads(api, [u for u, _ in chapters])
            states = wait_downloads(api, ids)
            bad = {i: st for i, st in states.items() if st != "done"}
            if bad:
                print(f"downloads did not finish: {bad}", file=sys.stderr)
                return 2
            print(f"{len(ids)} chapter(s) are files now; opening them")
        side_ids: list[str] = []
        if queued:
            side_ids = start_downloads(api, [u for u, _ in queued])
            print(f"{len(side_ids)} download(s) queued while the opens are timed")
        backup_started = 0.0
        if a.during_backup:
            api.request("POST", "/backups", ok=(202,))
            backup_started = time.monotonic()
            print("backup started")
        if not a.cached:
            state_path.write_text(
                json.dumps({"source": a.source, "chapters": chapters})
            )  # for --cached re-runs
        flags: list[bool] = []

        def before_each() -> None:
            if side_ids:
                flags.append(downloads_active(api, side_ids))
            elif a.during_backup:
                flags.append(backup_running(api))

        if epub:
            _, v = run_epub(api, a, chapters, state_path, before_each)
        else:
            rows = []
            for u, t in chapters:
                before_each()
                rows.append(open_first_page(api, u, t))
            print(f"{'chapter':40} {'E29':>7} {'E30':>7} {'E31':>7} {'total':>7}  cache  server-timing")
            for r in rows:
                print(
                    f"{r.title[:40]:40} {r.e29_s:7.3f} {r.e30_s:7.3f} {r.e31_s:7.3f} {r.total_s:7.3f}  {r.cache:5}  {r.timing}"
                    + (f"  download={r.prepare_s:.2f}s" if r.prepare_s else "")
                )
            times = [r.total_s for r in rows]
            print(f"median {median(times):.3f}s  max {max(times):.3f}s  (seconds, to last byte)")
            if a.local and a.cached:
                v = local_verdict(
                    [(r.total_s, r.cache) for r in rows],
                    target_ms=defaults.TARGET_LOCAL_DISK_OPEN_MS
                    if a.cold_ram
                    else defaults.TARGET_LOCAL_RAM_OPEN_MS,
                    tiers=LOCAL_TIERS_DISK if a.cold_ram else LOCAL_TIERS_RAM,
                    p95=a.cold_ram,
                )
            elif a.local:  # right after the download the first open is served from the file or from RAM
                v = local_verdict(
                    [(r.total_s, r.cache) for r in rows],
                    target_ms=defaults.TARGET_LOCAL_DISK_OPEN_MS,
                    tiers=LOCAL_TIERS_RAM,
                    p95=True,
                )
            elif a.cached:
                tier = "disk" if a.cold_ram else "ram"
                target = defaults.TARGET_DISK_OPEN_MS if a.cold_ram else defaults.TARGET_CACHED_OPEN_MS
                v = cached_verdict([(r.total_s, r.cache) for r in rows], target_ms=target, tier=tier)
            else:
                v = verdict(times, target_s=TARGETS[a.source], per_run=a.source not in MEDIAN_ONLY)
        if side_ids or a.during_backup:
            what = "the download" if side_ids else "the backup"
            ov = overlap_verdict(flags, what=what)
            for reason in ov.reasons:
                v.fail(reason)
        if side_ids:
            print("downloads after the opens:", wait_downloads(api, side_ids))
        if a.during_backup:
            end = time.monotonic() + 600
            while backup_running(api) and time.monotonic() < end:
                time.sleep(0.5)
            listing = api.json("GET", "/backups")
            print(
                f"backup took {time.monotonic() - backup_started:.1f}s; last error: {listing['last_error_code']};"
                f" {len(listing['items'])} backup(s) kept"
            )
        for reason in v.reasons:
            print("MISS:", reason)
        print("RESULT:", "pass" if v.ok else "FAIL")
        return 0 if v.ok else 1
    except ApiError as e:
        print(f"bench stopped: {e}", file=sys.stderr)
        return 2
    finally:
        api.close()


if __name__ == "__main__":
    sys.exit(main())
