"""RFC 9309 2.3.1.2: robots.txt redirects (phase-1 LATER 2). Same-origin hops are followed; a hop to another
origin makes the original origin disallow-all (the stricter reading); every hop passes the egress policy."""

from __future__ import annotations

from pathlib import Path

import httpx

from oneshelf.sources.base import Priority, SourceError, Ticket
from tests.unit.sources._http_helpers import Rig, robots_ok

T = Ticket(Priority.INTERACTIVE)
HOME = "https://api.mangadex.org"
OTHER = "https://www.gutenberg.org"


def allowed(r: Rig, url: str) -> bool:
    try:
        r.robots.check(httpx.URL(url), T)
    except SourceError as e:
        assert e.code == "robots_disallowed"
        return False
    return True


def redirect(to: str, status: int = 301) -> httpx.Response:
    return httpx.Response(status, headers={"Location": to})


def test_same_origin_redirect_is_followed(tmp_path: Path) -> None:
    def handler(req: httpx.Request) -> httpx.Response:
        if req.url.path == "/robots.txt":
            return redirect("/static/robots.txt")
        if req.url.path == "/static/robots.txt":
            return robots_ok("User-agent: *\nDisallow: /private/\n")
        return httpx.Response(404)

    r = Rig(tmp_path, handler)
    assert allowed(r, f"{HOME}/manga")
    assert not allowed(r, f"{HOME}/private/x")


def test_cross_origin_redirect_disallows_original_origin_only(tmp_path: Path) -> None:
    def handler(req: httpx.Request) -> httpx.Response:
        if req.url.host == "api.mangadex.org" and req.url.path == "/robots.txt":
            return redirect(f"{OTHER}/robots.txt")
        if req.url.host == "www.gutenberg.org" and req.url.path == "/robots.txt":
            return robots_ok("User-agent: *\nDisallow: /private/\n")
        return httpx.Response(404)

    r = Rig(tmp_path, handler)
    assert not allowed(r, f"{HOME}/manga")  # original origin: disallow-all
    n = len(r.requests)
    assert allowed(r, f"{OTHER}/ebooks")  # the target file applies to the target origin
    assert not allowed(r, f"{OTHER}/private/x")
    assert len(r.requests) == n  # ... and was not fetched a second time


def test_more_than_five_hops_disallows_all(tmp_path: Path) -> None:
    def handler(req: httpx.Request) -> httpx.Response:
        if req.url.path == "/robots.txt":
            return redirect("/r1")
        n = int(req.url.path[2:])
        return redirect(f"/r{n + 1}") if n < 9 else robots_ok()

    r = Rig(tmp_path, handler)
    assert not allowed(r, f"{HOME}/manga")
    assert len(r.requests) == 6  # the first fetch plus five followed hops, then give up


def test_five_hops_are_still_followed(tmp_path: Path) -> None:
    def handler(req: httpx.Request) -> httpx.Response:
        if req.url.path == "/robots.txt":
            return redirect("/r1")
        n = int(req.url.path[2:])
        return redirect(f"/r{n + 1}") if n < 5 else robots_ok("User-agent: *\nDisallow: /private/\n")

    r = Rig(tmp_path, handler)
    assert allowed(r, f"{HOME}/manga")
    assert not allowed(r, f"{HOME}/private/x")


def test_off_allowlist_hop_is_never_fetched(tmp_path: Path) -> None:
    def handler(req: httpx.Request) -> httpx.Response:
        if req.url.path == "/robots.txt" and req.url.host == "api.mangadex.org":
            return redirect("https://evil.example.com/robots.txt")
        return robots_ok()

    r = Rig(tmp_path, handler)
    assert not allowed(r, f"{HOME}/manga")
    assert all(q.url.host != "evil.example.com" for q in r.requests)


def test_plain_http_hop_is_never_fetched(tmp_path: Path) -> None:
    def handler(req: httpx.Request) -> httpx.Response:
        if req.url.scheme == "https" and req.url.path == "/robots.txt":
            return redirect("http://api.mangadex.org/robots.txt")
        return robots_ok()

    r = Rig(tmp_path, handler)
    assert not allowed(r, f"{HOME}/manga")
    assert all(q.url.scheme == "https" for q in r.requests)
