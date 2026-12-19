#!/usr/bin/env python3
"""RSS soak (home server): open ~200 chapters through the API and sample the server process RSS from /proc.
RSS must level off at or below RAM cap + 1 GiB [PERF-MEM-010]. MemCache.stats() is not exposed by the API, so
only /proc is sampled; record the numbers printed here in the ledger.

Needs the server's PID (--pid, or --pidfile) and read access to /proc/<pid>/status (same host).
"""

from __future__ import annotations

import argparse
import os
import re
import sys
import time
from pathlib import Path

from _common import Api, Verdict
from bench_open import DEFAULT_QUERY, login

from oneshelf.settings import defaults

GIB = 2**30
LEVEL_OFF_TOLERANCE = 64 * 2**20  # RSS may still creep by this much over the last third of the run


def parse_rss_bytes(status_text: str) -> int:
    m = re.search(r"^VmRSS:\s+(\d+)\s*kB", status_text, re.MULTILINE)
    if not m:
        raise ValueError("no VmRSS line")
    return int(m.group(1)) * 1024


def rss_verdict(samples: list[int], *, cap_bytes: int) -> Verdict:
    v = Verdict()
    if max(samples) > cap_bytes + GIB:
        v.fail(
            f"peak RSS {max(samples) / 2**20:.0f} MiB exceeds RAM cap + 1 GiB ({(cap_bytes + GIB) / 2**20:.0f} MiB)"
        )
    third = max(2, len(samples) // 3)
    tail = samples[-third:]
    if tail[-1] - tail[0] > LEVEL_OFF_TOLERANCE:
        v.fail(
            f"RSS did not level off: grew {(tail[-1] - tail[0]) / 2**20:.0f} MiB over the last {len(tail)} samples"
        )
    return v


def collect_units(api: Api, source: str, query: str, want: int) -> list[str]:
    ids: list[str] = []
    for page in range(1, 51):
        res = api.json(
            "GET", f"/sources/{source}/search", params={"q": query, "page": page, "lang": ["ar", "en"]}
        )
        for item in res["items"]:
            if item["content_type"] in ("book", "novel"):
                continue  # EPUBs have no page list
            r = api.json(
                "POST", "/works/resolve", json={"source_id": source, "source_key": item["source_key"]}
            )
            units = api.json("GET", f"/tracks/{r['track_id']}/units")["units"]
            ids += [u["id"] for u in units if u["availability"] == "available" and not u["missing"]]
            if len(ids) >= want:
                return ids[:want]
        if not res.get("next_page"):
            break
    return ids


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--base", default="http://127.0.0.1:8420")
    ap.add_argument("--pid", type=int)
    ap.add_argument("--pidfile", type=Path)
    ap.add_argument("--source", default="mangadex")
    ap.add_argument("--query")
    ap.add_argument("--chapters", type=int, default=200)
    ap.add_argument("--sample-every", type=int, default=5, help="chapters between RSS samples")
    ap.add_argument(
        "--cap-mib",
        type=int,
        default=int(os.environ.get("ONESHELF_RAM_CACHE_MIB", defaults.RAM_CACHE_MAX_BYTES // 2**20)),
    )
    ap.add_argument("--profile")
    ap.add_argument(
        "--bootstrap", action="store_true", help="TEST SERVERS ONLY: create an owner with a random PIN"
    )
    a = ap.parse_args(argv)
    pid = a.pid or (int(a.pidfile.read_text()) if a.pidfile else 0)
    if not pid:
        ap.error("give --pid or --pidfile")

    def rss() -> int:
        return parse_rss_bytes(Path(f"/proc/{pid}/status").read_text())

    api = Api(a.base)
    try:
        login(api, a.profile, a.bootstrap)
        units = collect_units(api, a.source, a.query or DEFAULT_QUERY.get(a.source, "a"), a.chapters)
        if len(units) < a.chapters:
            print(f"only {len(units)} chapters available (wanted {a.chapters})")
        comm = Path(f"/proc/{pid}/comm").read_text().strip()
        if comm == "uv":
            print(
                "WARNING: that PID is `uv run`, not the Python server; RSS below is meaningless (use the child PID)"
            )
        samples = [rss()]
        print(f"start RSS {samples[0] / 2**20:.0f} MiB, cap {a.cap_mib} MiB, {len(units)} chapters")
        t0 = time.perf_counter()
        for n, uid in enumerate(units, 1):
            if api.json("GET", f"/reader/units/{uid}")["kind"] != "pages":
                continue
            body = api.json("GET", f"/reader/units/{uid}/pages")
            for p in body["pages"]:
                api.request(
                    "GET", p["url"].removeprefix("/api") + ("&" if "?" in p["url"] else "?") + "hint=view"
                )
            if n % a.sample_every == 0 or n == len(units):
                samples.append(rss())
                print(
                    f"  {n:4d} chapters  RSS {samples[-1] / 2**20:7.0f} MiB  ({time.perf_counter() - t0:.0f}s)"
                )
        v = rss_verdict(samples, cap_bytes=a.cap_mib * 2**20)
        for reason in v.reasons:
            print("MISS:", reason)
        print("RESULT:", "pass" if v.ok else "FAIL")
        return 0 if v.ok else 1
    finally:
        api.close()


if __name__ == "__main__":
    sys.exit(main())
