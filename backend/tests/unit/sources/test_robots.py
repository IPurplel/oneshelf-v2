from __future__ import annotations

import logging
from pathlib import Path

import httpx
import pytest

from oneshelf.settings import defaults
from oneshelf.sources.base import Priority, SourceError, Ticket
from tests.unit.sources._http_helpers import FIXTURES, Rig, robots_ok, routes

T = Ticket(Priority.INTERACTIVE)


def rig(tmp_path: Path, robots: httpx.Response | str, hosts: tuple[str, ...] | None = None) -> Rig:
    resp = robots_ok(robots) if isinstance(robots, str) else robots
    kw = {"hosts": hosts} if hosts else {}
    return Rig(tmp_path, routes({"/robots.txt": resp}), **kw)


def allowed(r: Rig, url: str) -> bool:
    try:
        r.robots.check(httpx.URL(url), T)
    except SourceError as e:
        assert e.code == "robots_disallowed"
        return False
    return True


def test_allow_and_disallow_incl_wildcard(tmp_path: Path) -> None:
    r = rig(tmp_path, "User-agent: *\nDisallow: /private/\nDisallow: /*.pdf$\n")
    assert allowed(r, "https://api.mangadex.org/manga")
    assert not allowed(r, "https://api.mangadex.org/private/x")
    assert not allowed(r, "https://api.mangadex.org/a/b.pdf")
    assert allowed(r, "https://api.mangadex.org/a/b.pdf.txt")


def test_ua_token_matching_prefers_ours_over_star(tmp_path: Path) -> None:
    r = rig(tmp_path, "User-agent: *\nDisallow: /\n\nUser-agent: OneShelf\nAllow: /\n")
    assert allowed(r, "https://api.mangadex.org/manga")


@pytest.mark.parametrize("status", [404, 410])
def test_missing_robots_allows_all(tmp_path: Path, status: int) -> None:
    assert allowed(rig(tmp_path, httpx.Response(status)), "https://api.mangadex.org/anything")


@pytest.mark.parametrize("status", [400, 401, 403, 418])
def test_4xx_robots_means_no_rules_rfc9309(tmp_path: Path, status: int) -> None:
    # RFC 9309 2.3.1.3: a 4xx for robots.txt (an S3 bucket answers a missing file with 403 AccessDenied)
    # means the site published no rules. The page fetch itself still meets whatever the site answers.
    xml = '<?xml version="1.0"?><Error><Code>AccessDenied</Code></Error>'
    r = rig(tmp_path, httpx.Response(status, text=xml, headers={"content-type": "application/xml"}))
    assert allowed(r, "https://api.mangadex.org/anything")


def test_429_robots_is_unavailable_and_retried_soon(tmp_path: Path) -> None:
    r = rig(tmp_path, httpx.Response(429))
    assert code_of(r, "https://api.mangadex.org/x") == "unavailable"


def test_html_challenge_body_disallows(tmp_path: Path) -> None:
    body = (FIXTURES / "http" / "robots_challenge.html").read_text()
    r = rig(tmp_path, httpx.Response(200, text=body, headers={"content-type": "text/html"}))
    assert not allowed(r, "https://api.mangadex.org/manga")


def code_of(r: Rig, url: str) -> str | None:
    try:
        r.robots.check(httpx.URL(url), T)
    except SourceError as e:
        return e.code
    return None


@pytest.mark.parametrize("status", [500, 503])
def test_5xx_robots_is_unavailable_not_disallowed(tmp_path: Path, status: int) -> None:
    # The site did not say "no": we could not read its rules. Still no fetch, but an honest error code.
    r = rig(tmp_path, httpx.Response(status))
    assert code_of(r, "https://api.mangadex.org/anything") == "unavailable"


@pytest.mark.parametrize(
    "body",
    [
        "<html><title>Web Page Blocked!</title></html>",
        "<!DOCTYPE html><p>The URL you requested has been blocked. Attack ID: 20000051</p>",
        "<html><h1>ACCESS DENIED</h1></html>",
    ],
)
def test_a_block_page_for_robots_is_a_refusal(tmp_path: Path, body: str) -> None:
    r = rig(tmp_path, httpx.Response(500, text=body, headers={"content-type": "text/html"}))
    with pytest.raises(SourceError) as e:
        r.http.get_json("https://api.mangadex.org/x", priority=T)
    assert e.value.code == "unavailable" and "refused" in str(e.value.detail)
    assert r.http.last_transport_error() == "refused"
    assert r.paths() == []  # nothing but robots.txt was asked
    r.clock.t += defaults.ROBOTS_UNREACHABLE_RETRY_S + 1
    assert code_of(r, "https://api.mangadex.org/x") == "unavailable"
    assert len(r.requests) == 1  # a refusal is not asked again as soon as an outage is


@pytest.mark.parametrize(
    "resp",
    [
        httpx.Response(500),
        httpx.Response(502, text="<html>Bad gateway</html>", headers={"content-type": "text/html"}),
        httpx.Response(500, text="blocked", headers={"content-type": "text/plain"}),
    ],
)
def test_a_plain_5xx_for_robots_stays_a_connect_failure(tmp_path: Path, resp: httpx.Response) -> None:
    r = rig(tmp_path, resp)
    with pytest.raises(SourceError):
        r.http.get_json("https://api.mangadex.org/x", priority=T)
    assert r.http.last_transport_error() == "connect"


def test_network_failure_is_unavailable_not_disallowed(tmp_path: Path) -> None:
    def handler(req: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("no route", request=req)

    r = Rig(tmp_path, handler)
    assert code_of(r, "https://api.mangadex.org/x") == "unavailable"


def test_unreachable_robots_retried_after_short_window(tmp_path: Path) -> None:
    state = {"status": 500}

    def handler(req: httpx.Request) -> httpx.Response:
        if req.url.path == "/robots.txt":
            return httpx.Response(
                state["status"], text="User-agent: *\nDisallow:\n", headers={"content-type": "text/plain"}
            )
        return httpx.Response(200)

    r = Rig(tmp_path, handler)
    assert code_of(r, "https://api.mangadex.org/x") == "unavailable"
    state["status"] = 200
    r.clock.t += 60
    assert code_of(r, "https://api.mangadex.org/x") == "unavailable"  # inside ROBOTS_UNREACHABLE_RETRY_S
    assert len(r.requests) == 1
    r.clock.t += defaults.ROBOTS_UNREACHABLE_RETRY_S
    assert allowed(r, "https://api.mangadex.org/x")
    assert len(r.requests) == 2


def test_robots_failure_reason_is_logged(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.WARNING, logger="oneshelf.sources.robots")
    r = rig(tmp_path, httpx.Response(503))
    code_of(r, "https://api.mangadex.org/x")
    assert any("api.mangadex.org" in m and "503" in m for m in caplog.messages)


def test_cache_ttl(tmp_path: Path) -> None:
    r = rig(tmp_path, "User-agent: *\nDisallow:\n")
    allowed(r, "https://api.mangadex.org/a")
    allowed(r, "https://api.mangadex.org/b")
    assert len(r.requests) == 1  # cached: no I/O
    r.clock.t += 86401
    allowed(r, "https://api.mangadex.org/c")
    assert len(r.requests) == 2


def test_crawl_delay_clamps_governor(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    r = rig(tmp_path, "User-agent: *\nCrawl-delay: 10\n")
    calls: list[tuple[str, float]] = []
    monkeypatch.setattr(r.governor, "clamp_rate", lambda host, s: calls.append((host, s)))
    assert allowed(r, "https://api.mangadex.org/x")
    assert calls == [("api.mangadex.org", 10.0)]


def test_gutenberg_fixture(tmp_path: Path) -> None:
    r = rig(tmp_path, (FIXTURES / "http" / "robots_gutenberg.txt").read_text())
    for ok in (
        "https://www.gutenberg.org/cache/epub/feeds/pg_catalog.csv.gz",
        "https://www.gutenberg.org/ebooks/84.opds",
        "https://www.gutenberg.org/ebooks/84.epub3.images",
    ):
        assert allowed(r, ok), ok
    assert not allowed(r, "https://www.gutenberg.org/ebooks/search/?query=x")


def test_gutendex_fixture_blocks_books(tmp_path: Path) -> None:
    r = rig(tmp_path, (FIXTURES / "http" / "robots_gutendex.txt").read_text(), hosts=("gutendex.com",))
    assert not allowed(r, "https://gutendex.com/books/84")


def test_disallowed_url_never_requested_and_post_refused(tmp_path: Path) -> None:
    r = Rig(tmp_path, routes({"/robots.txt": robots_ok("User-agent: *\nDisallow: /ajax/\n")}))
    with pytest.raises(SourceError) as e:
        r.http.post_form(
            "https://api.mangadex.org/ajax/chapters",
            {"a": "b"},
            priority=Priority.INTERACTIVE,
            accept="text/html",
        )
    assert e.value.code == "robots_disallowed"
    with pytest.raises(SourceError):
        r.http.get_json("https://api.mangadex.org/ajax/x", priority=Priority.INTERACTIVE)
    assert r.paths() == []  # only robots.txt itself was fetched


def test_crawl_delay_spaces_real_requests_ten_seconds_apart(tmp_path: Path) -> None:
    """End to end on the fake clock: robots says Crawl-delay 10, so two GETs through SourceHttp are 10 s apart."""
    r = Rig(
        tmp_path,
        routes(
            {
                "/robots.txt": robots_ok("User-agent: *\nCrawl-delay: 10\n"),
                "/x": httpx.Response(200, text="ok"),
            }
        ),
        hosts=("api.mangadex.org",),
    )
    r.http.get_text("https://api.mangadex.org/x", priority=T, accept="text/plain")
    first = r.clock.t
    r.http.get_text("https://api.mangadex.org/x", priority=T, accept="text/plain")
    assert r.clock.t - first >= 10.0 - 1e-6


def test_cached_unreachable_error_carries_retry_after(tmp_path: Path) -> None:
    r = rig(tmp_path, httpx.Response(503))
    with pytest.raises(SourceError):
        r.robots.check(httpx.URL("https://api.mangadex.org/x"), T)
    r.clock.t += 100
    with pytest.raises(SourceError) as ei:
        r.robots.check(httpx.URL("https://api.mangadex.org/x"), T)
    assert ei.value.code == "unavailable"
    assert ei.value.retry_after == pytest.approx(defaults.ROBOTS_UNREACHABLE_RETRY_S - 100)


def test_rate_limited_robots_fetch_is_not_cached(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    # A local queue timeout (governor) is not the site's answer: re-raise it, do not lock the origin.
    r = rig(tmp_path, "User-agent: *\nDisallow:\n")
    calls = {"n": 0}
    real = r.robots._fetch

    def flaky(url: httpx.URL, ticket: Ticket) -> object:
        calls["n"] += 1
        if calls["n"] == 1:
            raise SourceError("rate_limited", "slot wait", retry_after=7.0)
        return real(url, ticket)

    monkeypatch.setattr(r.robots, "_fetch", flaky)
    with pytest.raises(SourceError) as ei:
        r.robots.check(httpx.URL("https://api.mangadex.org/x"), T)
    assert (ei.value.code, ei.value.retry_after) == ("rate_limited", 7.0)
    assert allowed(r, "https://api.mangadex.org/x")  # next call fetches again


def test_html_page_at_robots_path_means_no_rules(tmp_path: Path) -> None:
    # uploads.mangadex.org answers /robots.txt with its 200 HTML app page: there is no robots file there.
    page = "<!doctype html><html><head><title>MangaDex</title></head><body><div id='app'></div></body></html>"
    r = rig(tmp_path, httpx.Response(200, text=page, headers={"content-type": "text/html; charset=utf-8"}))
    assert allowed(r, "https://api.mangadex.org/covers/a/b.jpg.256.jpg")


def test_gzip_encoded_robots_is_read(tmp_path: Path) -> None:
    # 3asq, Gutenberg, Safahat and Standard Ebooks send robots.txt gzip-encoded; it was decoded twice.
    import gzip

    body = gzip.compress(b"User-agent: *\nDisallow: /private/\n")
    resp = httpx.Response(
        200, content=body, headers={"content-type": "text/plain", "content-encoding": "gzip"}
    )
    r = rig(tmp_path, resp)
    assert allowed(r, "https://api.mangadex.org/manga")
    assert not allowed(r, "https://api.mangadex.org/private/x")


# ---- the one owner-approved exception (2026-12-22): MangaDex's official reader API ------------------------------
MANGADEX_ROBOTS = "User-agent: *\nDisallow: /at-home/\nDisallow: /private/\n"


def test_owner_exception_allows_only_mangadex_at_home(tmp_path: Path) -> None:
    r = rig(tmp_path, MANGADEX_ROBOTS)
    assert allowed(r, "https://api.mangadex.org/at-home/server/0b4a4b1e-1b2c-4d5e-8f90-1234567890ab")
    # the rest of the same robots.txt still binds
    assert not allowed(r, "https://api.mangadex.org/private/x")
    assert not allowed(r, "https://api.mangadex.org/at-home/other")  # only the documented path
    assert not allowed(r, "https://api.mangadex.org/at-home/server")  # prefix needs the trailing slash


def test_owner_exception_does_not_reach_other_hosts(tmp_path: Path) -> None:
    r = rig(tmp_path, "User-agent: *\nDisallow: /at-home/\n")
    assert not allowed(r, "https://www.gutenberg.org/at-home/server/x")


def test_owner_exception_still_needs_a_readable_robots_txt(tmp_path: Path) -> None:
    # an unreachable robots.txt is still "unavailable": the exception only overrides an explicit rule
    r = rig(tmp_path, httpx.Response(503))
    assert code_of(r, "https://api.mangadex.org/at-home/server/x") == "unavailable"


def test_exceptions_are_listed_in_defaults_with_a_reason() -> None:
    assert defaults.ROBOTS_OWNER_EXCEPTIONS == (
        "https://api.mangadex.org/at-home/server/",
        "https://api.mangadex.network/report",
    )


@pytest.mark.parametrize("media", ["text/plain", "text/plain; charset=iso-8859-1", "text/html"])
def test_a_byte_order_mark_does_not_hide_the_first_group(tmp_path: Path, media: str) -> None:
    body = b"\xef\xbb\xbfUser-agent: *\r\nCrawl-delay: 30\r\nDisallow: /private/\r\n"
    r = rig(tmp_path, httpx.Response(200, content=body, headers={"content-type": media}))
    clamped: list[float] = []
    r.governor.clamp_rate = lambda host, s: clamped.append(s)  # type: ignore[method-assign]
    assert not allowed(r, "https://api.mangadex.org/private/x")
    assert allowed(r, "https://api.mangadex.org/manga")
    assert clamped == [30.0]


def test_a_disallow_line_with_only_a_comment_allows_all(tmp_path: Path) -> None:
    body = b"\xef\xbb\xbfUser-agent: *\r\nCrawl-delay: 30\r\nDisallow: # allow all\r\n"  # iiif.wellcomecollection.org
    r = rig(tmp_path, httpx.Response(200, content=body, headers={"content-type": "text/plain"}))
    assert allowed(r, "https://api.mangadex.org/image/x")
