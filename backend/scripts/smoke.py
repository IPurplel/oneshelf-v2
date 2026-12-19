#!/usr/bin/env python3
"""Smoke test of a running instance with ONESHELF_FAKE_SOURCES=1 (ROADMAP phase-1 exit criteria 1, 2, 5, 6, 11, 12
plus the fake equivalents of 3 and 4). Two cookie jars act as two devices. It refuses a non-empty database, makes up
a random owner PIN for the run and never prints it. The server's clock-based 12 h re-prompt and a source flipped to
"unavailable" (an in-process hook) are not reachable over HTTP; the unit/integration suites cover them.

    python scripts/smoke.py --base http://127.0.0.1:8420
"""

from __future__ import annotations

import argparse
import sys
import time
from collections.abc import Callable
from typing import Any

from _common import Api, ApiError, random_pin


class SmokeError(Exception):
    pass


def require_empty(session: dict[str, Any]) -> None:
    if not session.get("setup_required"):
        raise SmokeError("the database is not empty: smoke only runs against a fresh instance")


def check(cond: bool, what: str) -> None:
    if not cond:
        raise SmokeError(f"FAILED: {what}")
    print(f"  ok  {what}")


def refused(code: str, fn: Callable[[], Any], what: str) -> None:
    try:
        fn()
    except ApiError as e:
        check(e.code == code, f"{what} -> {code} (HTTP {e.status})")
        return
    raise SmokeError(f"FAILED: {what}: expected {code}, the request succeeded")


def search(api: Api, q: str, source: str = "fake") -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    page: int | None = 1
    while page:
        res = api.json(
            "GET", f"/sources/{source}/search", params={"q": q, "page": page, "lang": ["ar", "en"]}
        )
        out += res["items"]
        page = res["next_page"]
    return out


def open_work(api: Api, key: str, lang: str | None = None) -> tuple[dict[str, Any], dict[str, Any]]:
    body: dict[str, Any] = {"source_id": "fake", "source_key": key}
    if lang:
        body["language"] = lang
    r = api.json("POST", "/works/resolve", json=body)
    return r, api.json("GET", f"/tracks/{r['track_id']}/units")


def poll(fn: Callable[[], Any], what: str, timeout_s: float = 30.0) -> Any:
    end = time.monotonic() + timeout_s
    while time.monotonic() < end:
        out = fn()
        if out is not None:
            return out
        time.sleep(0.2)
    raise SmokeError(f"FAILED: timed out waiting for {what}")


def run(base: str) -> None:
    dev1, dev2, dev3 = Api(base), Api(base), Api(base)
    pin = random_pin()  # never printed
    try:
        print("1. fresh install, setup with a PIN, second profile, second device")
        require_empty(dev1.json("GET", "/session"))
        owner = dev1.json(
            "POST",
            "/setup",
            json={"name": "Owner", "avatar": "O", "color": "forest", "ui_language": "ar", "pin": pin},
        )["profile"]
        check(owner["is_owner"] and owner["has_pin"], "setup created the owner with a PIN")
        refused(
            "SETUP_ALREADY_DONE",
            lambda: dev1.json(
                "POST", "/setup", json={"name": "X", "avatar": "X", "color": "sky", "pin": random_pin()}
            ),
            "setup works only once",
        )
        kid = dev1.json(
            "POST", "/profiles", json={"name": "Reader B", "avatar": "B", "color": "sky", "ui_language": "en"}
        )
        picker = dev2.json("GET", "/profiles")["items"]
        check(
            {p["name"] for p in picker} == {"Owner", "Reader B"},
            "both profiles appear in the picker on device 2",
        )
        check(
            next(p for p in picker if p["id"] == owner["id"])["has_pin"],
            "the owner profile is marked as PIN-protected",
        )
        refused(
            "PIN_REQUIRED",
            lambda: dev2.json("PUT", "/session", json={"profile_id": owner["id"]}),
            "device 2 cannot open the owner profile without the PIN",
        )
        sel = dev2.json("PUT", "/session", json={"profile_id": kid["id"], "client_label": "device 2"})
        check(sel["profile"]["id"] == kid["id"], "device 2 enters profile B without a PIN")
        dev3.json(
            "PUT", "/session", json={"profile_id": kid["id"], "client_label": "device 1"}
        )  # B on a second jar

        print("2. as profile B: search, work, read a chapter; a book as EPUB")
        for q in ("Fake Manga", "مانغا"):
            hits = search(dev2, q)
            check(any(h["source_key"] == "fake-manga" for h in hits), f"search '{q}' finds the work")
        r, units = open_work(dev2, "fake-manga")
        chapter = next(u for u in units["units"] if u["availability"] == "available")
        ctx = dev2.json("GET", f"/reader/units/{chapter['id']}")
        check(ctx["kind"] == "pages", "chapter opens as pages")
        pages = dev2.json("GET", f"/reader/units/{chapter['id']}/pages")
        check(pages["count"] >= 2, f"page list has {pages['count']} pages")
        for p in pages["pages"][:2]:
            img = dev2.request("GET", p["url"].removeprefix("/api"))
            check(
                img.headers["content-type"].startswith("image/") and len(img.content) > 100,
                f"page {p['index']} is an image",
            )
        again = dev2.request("GET", pages["pages"][0]["url"].removeprefix("/api"))
        check(again.headers.get("x-oneshelf-cache") == "ram", "re-opening a page is served from the RAM tier")
        external = next(u for u in units["units"] if u["availability"] == "external")
        check(
            dev2.json("GET", f"/reader/units/{external['id']}")["kind"] == "external",
            "an external chapter says so",
        )
        _, bunits = open_work(dev2, "fake-book")
        bctx = dev2.json("GET", f"/reader/units/{bunits['units'][0]['id']}")
        check(bctx["kind"] == "epub", "a book opens as EPUB")

        def manifest() -> Any:
            m = dev2.request("GET", f"/reader/units/{bunits['units'][0]['id']}/book")
            return m.json() if m.status_code == 200 else None

        man = poll(manifest, "the EPUB manifest")
        spine = dev2.request("GET", man["spine"][0]["url"].removeprefix("/api"))
        check(
            spine.status_code == 200 and b"<script" not in spine.content.lower(),
            "a sanitized spine item is served",
        )

        print("3/4. long list arrives progressively; a PDF prepares, then pages")
        lr = dev2.json("POST", "/works/resolve", json={"source_id": "fake", "source_key": "fake-long"})
        first = dev2.json("GET", f"/tracks/{lr['track_id']}/units")

        def complete() -> Any:
            u = dev2.json("GET", f"/tracks/{lr['track_id']}/units")
            return u if u["catalog"]["complete"] and not u["catalog"].get("refreshing") else None

        check(first["catalog"]["unit_count"] <= 120, "fake-long list starts (progressive)")
        done = poll(complete, "the long chapter list")
        check(len(done["units"]) == 120, "fake-long list completes with 120 chapters")
        _, punits = open_work(dev2, "fake-pdf")
        pctx = dev2.json("GET", f"/reader/units/{punits['units'][0]['id']}")
        check(pctx["kind"] == "pages" and pctx["page_source"] == "pdf", "a PDF opens in the pages reader")

        def pdf_pages() -> Any:
            r = dev2.request("GET", f"/reader/units/{punits['units'][0]['id']}/pages")
            return r.json() if r.status_code == 200 else None

        pl = poll(pdf_pages, "PDF pages")
        pimg = dev2.request("GET", pl["pages"][0]["url"].removeprefix("/api"))
        check(pimg.headers["content-type"] == "image/jpeg", "PDF page 0 is a rendered JPEG")

        print("5. progress syncs across devices; a stale write gets the conflict")
        cid = chapter["id"]
        loc = {"type": "pages", "page_index": 1, "page_count": pages["count"]}
        w = dev2.json(
            "PUT",
            f"/progress/units/{cid}",
            json={
                "base_revision": 0,
                "locator": loc,
                "fraction": 0.4,
                "client_id": "dev-1",
                "client_label": "device 1",
            },
        )
        seen = dev3.json("GET", f"/progress/units/{cid}")
        check(
            seen["revision"] == w["revision"] and seen["client_id"] == "dev-1",
            "device 2 is offered device 1's position",
        )
        refused(
            "PROGRESS_CONFLICT",
            lambda: dev3.json(
                "PUT",
                f"/progress/units/{cid}",
                json={
                    "base_revision": 0,
                    "locator": {**loc, "page_index": 0},
                    "fraction": 0.1,
                    "client_id": "dev-2",
                },
            ),
            "a stale write is refused (never rewinds silently)",
        )
        after = dev3.json("GET", f"/progress/units/{cid}")
        check(after["revision"] == w["revision"], "the stored position is unchanged by the refused write")

        print("6. profiles are isolated; owner routes are closed to B")
        dev1.json("PUT", f"/shelf/{r['work_id']}")
        check(
            any(i["work"]["id"] == r["work_id"] for i in dev1.json("GET", "/shelf")["items"]),
            "the owner's shelf has the work",
        )
        check(dev2.json("GET", "/shelf")["items"] == [], "profile B does not see the owner's shelf")
        refused(
            "OWNER_REQUIRED",
            lambda: dev2.json("POST", "/profiles", json={"name": "Z", "avatar": "Z", "color": "sand"}),
            "B cannot create profiles",
        )
        refused(
            "OWNER_REQUIRED",
            lambda: dev2.json(
                "PUT", f"/profiles/{kid['id']}/content-filter", json={"mangadex": ["safe", "erotica"]}
            ),
            "B cannot change a content filter",
        )

        print("12. content filter")
        cf = dev1.json("GET", f"/profiles/{kid['id']}/content-filter")
        check(cf["mangadex"] == ["safe", "suggestive"], "a new profile starts at safe + suggestive")
        check(
            not any(h["source_key"] == "fake-ecchi" for h in search(dev2, "Fake Ecchi")),
            "B's search hides the erotica work",
        )
        dev1.json(
            "PUT",
            f"/profiles/{kid['id']}/content-filter",
            json={"mangadex": ["safe", "suggestive", "erotica"]},
        )
        check(
            any(h["source_key"] == "fake-ecchi" for h in search(dev2, "Fake Ecchi")),
            "after the owner allows erotica, B finds it",
        )
        dev1.json("PUT", f"/profiles/{kid['id']}/content-filter", json={"mangadex": ["safe", "suggestive"]})

        print("11. PIN lockout (last: the lockout is per client address)")
        for _ in range(5):
            try:
                dev2.json(
                    "PUT",
                    "/session",
                    json={"profile_id": owner["id"], "pin": "0000" if pin != "0000" else "1111"},
                )
            except ApiError as e:
                check(e.code in ("PIN_INVALID", "PIN_LOCKED"), "a wrong PIN is refused")
        refused(
            "PIN_LOCKED",
            lambda: dev2.json("PUT", "/session", json={"profile_id": owner["id"], "pin": pin}),
            "after 5 wrong PINs this device is locked, even for the right PIN",
        )
        print("SMOKE PASSED")
    finally:
        dev1.close()
        dev2.close()
        dev3.close()


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--base", default="http://127.0.0.1:8420")
    a = ap.parse_args(argv)
    try:
        run(a.base)
    except (SmokeError, ApiError) as e:
        print(f"SMOKE FAILED: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
