from __future__ import annotations

import ssl
from pathlib import Path

import httpx
import pytest

from oneshelf.config import Config
from oneshelf.settings import defaults
from oneshelf.sources.base import HostClass, Priority, SourceError
from oneshelf.sources.http import ClientPool
from tests.unit.sources._http_helpers import Rig, robots_ok, routes

I = Priority.INTERACTIVE  # noqa: E741


def ok_json(_: httpx.Request) -> httpx.Response:
    return httpx.Response(200, json={"a": 1})


# ---- ClientPool -------------------------------------------------------------------------------
def test_pool_one_client_per_host_http2_limits_ua(tmp_path: Path) -> None:
    pool = ClientPool(Config(data_dir=tmp_path))
    c = pool.client_for("api.mangadex.org", max_connections=3)
    assert pool.client_for("api.mangadex.org", max_connections=3) is c
    assert pool.client_for("uploads.mangadex.org", max_connections=3) is not c
    assert c.headers["user-agent"] == defaults.USER_AGENT
    assert c.follow_redirects is False
    assert len(c.cookies) == 0
    p = c._transport._pool  # type: ignore[attr-defined]
    assert p._http2 is True
    assert p._max_connections == 3
    assert p._max_keepalive_connections == 3
    assert p._keepalive_expiry == defaults.HTTP_KEEPALIVE_EXPIRY_S
    pool.close()
    assert c.is_closed


def test_pool_respects_http2_kill_switch(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(defaults, "HTTP2_ENABLED", False)
    c = ClientPool(Config(data_dir=tmp_path)).client_for("a.test", max_connections=1)
    assert c._transport._pool._http2 is False  # type: ignore[attr-defined]


def test_user_agent_header_is_sent_exactly(tmp_path: Path) -> None:
    r = Rig(tmp_path, routes({"/x": ok_json}))
    r.http.get_json("https://api.mangadex.org/x", priority=I)
    assert r.requests[-1].headers["user-agent"] == defaults.USER_AGENT


# ---- extras ----------------------------------------------------------------------------------
def test_post_form_encoding_headers_and_retry_rule(tmp_path: Path) -> None:
    n = {"c": 0}

    def flaky(req: httpx.Request) -> httpx.Response:
        n["c"] += 1
        return httpx.Response(500) if n["c"] == 1 else httpx.Response(200, text="<li/>")

    r = Rig(tmp_path, routes({"/ajax": flaky}))
    out = r.http.post_form(
        "https://api.mangadex.org/ajax",
        {"k": "v w"},
        priority=I,
        accept="text/html",
        headers={"X-Requested-With": "XMLHttpRequest", "Referer": "https://api.mangadex.org/work/"},
        idempotent=True,
    )
    assert out == "<li/>"
    req = [q for q in r.requests if q.url.path == "/ajax"][-1]
    assert req.headers["content-type"] == "application/x-www-form-urlencoded"
    assert req.content == b"k=v+w"
    assert req.headers["x-requested-with"] == "XMLHttpRequest"
    assert n["c"] == 2  # idempotent POST retried

    n["c"] = 0
    with pytest.raises(SourceError) as e:
        r.http.post_form("https://api.mangadex.org/ajax", {}, priority=I, accept="text/html")
    assert e.value.code == "unavailable"
    assert n["c"] == 1  # not idempotent: no retry


@pytest.mark.parametrize(
    "hdr", ["User-Agent", "Cookie", "Sec-CH-UA", "Sec-Fetch-Mode", "sec-ch-ua-mobile", "Authorization"]
)
def test_forbidden_headers_rejected(tmp_path: Path, hdr: str) -> None:
    r = Rig(tmp_path, routes({"/x": ok_json}))
    with pytest.raises(ValueError):
        r.http.get_text("https://api.mangadex.org/x", priority=I, accept="*/*", headers={hdr: "v"})
    assert r.requests == []


def test_referer_must_be_on_allowlist(tmp_path: Path) -> None:
    r = Rig(tmp_path, routes({"/x": ok_json}))
    with pytest.raises(ValueError):
        r.http.get_text(
            "https://api.mangadex.org/x", priority=I, accept="*/*", headers={"Referer": "https://evil.test/"}
        )
    r.http.get_text(
        "https://api.mangadex.org/x",
        priority=I,
        accept="*/*",
        headers={"Referer": "https://api.mangadex.org/y"},
    )


def test_download_streams_caps_and_progress(tmp_path: Path) -> None:
    body = b"x" * 5000
    r = Rig(tmp_path, routes({"/f": httpx.Response(200, content=body)}))
    seen: list[tuple[int, int | None]] = []
    dest = tmp_path / "f.bin"
    n = r.http.download(
        "https://api.mangadex.org/f",
        dest,
        priority=I,
        max_bytes=10_000,
        on_progress=lambda a, b: seen.append((a, b)),
    )
    assert n == 5000 and dest.read_bytes() == body
    assert seen and seen[-1][0] == 5000

    dest2 = tmp_path / "g.bin"
    with pytest.raises(SourceError) as e:
        r.http.download("https://api.mangadex.org/f", dest2, priority=I, max_bytes=1000)
    assert e.value.code == "too_large"
    assert not dest2.exists()


def test_download_cap_enforced_mid_stream_without_content_length(tmp_path: Path) -> None:
    def gen() -> list[bytes]:
        return [b"a" * 400] * 10

    r = Rig(tmp_path, routes({"/f": httpx.Response(200, content=iter(gen()))}))
    dest = tmp_path / "h.bin"
    with pytest.raises(SourceError) as e:
        r.http.download("https://api.mangadex.org/f", dest, priority=I, max_bytes=1000)
    assert e.value.code == "too_large" and not dest.exists()


@pytest.mark.parametrize(
    "cause,expected", [(ssl.SSLError("handshake"), "tls"), (OSError("refused"), "connect")]
)
def test_transport_error_classes(tmp_path: Path, cause: Exception, expected: str) -> None:
    def boom(req: httpx.Request) -> httpx.Response:
        if req.url.path == "/robots.txt":
            return robots_ok()
        err = httpx.ConnectError("connect failed")
        err.__cause__ = cause
        raise err

    r = Rig(tmp_path, boom)
    with pytest.raises(SourceError) as e:
        r.http.get_json("https://api.mangadex.org/x", priority=I)
    assert e.value.code == "unavailable"
    assert r.http.last_transport_error() == expected
    r2 = Rig(tmp_path, routes({"/x": ok_json}))
    r2.http.get_json("https://api.mangadex.org/x", priority=I)
    assert r2.http.last_transport_error() is None


# ---- status mapping / redirects / retries ------------------------------------------------------
def test_status_mapping(tmp_path: Path) -> None:
    r = Rig(
        tmp_path,
        routes(
            {
                "/nf": httpx.Response(404),
                "/rl": httpx.Response(429, headers={"Retry-After": "7"}),
                "/bad": httpx.Response(403),
                "/json": httpx.Response(200, text="not json"),
            }
        ),
    )
    for path, code in (
        ("/nf", "not_found"),
        ("/rl", "rate_limited"),
        ("/bad", "unavailable"),
        ("/json", "parse_error"),
    ):
        with pytest.raises(SourceError) as e:
            r.http.get_json("https://api.mangadex.org" + path, priority=I)
        assert e.value.code == code, path
    with pytest.raises(SourceError) as e:
        r.http.get_json("https://api.mangadex.org/rl", priority=I)
    assert e.value.retry_after == 7


def test_a_visitor_check_is_told_apart_from_a_plain_refusal(tmp_path: Path) -> None:
    """Cloudflare marks its "are you human" page; the reader can pass it in a browser, the server never tries to."""
    r = Rig(
        tmp_path,
        routes(
            {
                "/check": httpx.Response(403, headers={"cf-mitigated": "challenge"}, text="<html>"),
                "/bad": httpx.Response(403),
            }
        ),
    )
    with pytest.raises(SourceError) as check:
        r.http.get_json("https://api.mangadex.org/check", priority=I)
    assert (check.value.code, check.value.detail, check.value.reason) == (
        "unavailable",
        "HTTP 403",
        "visitor_check",
    )
    assert len([q for q in r.requests if q.url.path == "/check"]) == 1  # asked once, never retried
    with pytest.raises(SourceError) as plain:
        r.http.get_json("https://api.mangadex.org/bad", priority=I)
    assert plain.value.reason is None


def test_429_cools_down_only_matched_classes(tmp_path: Path) -> None:
    classes = (
        HostClass("api", ("api.mangadex.org",), rate_per_s=100.0, burst=10, concurrency=2),
        HostClass("nodes", ("*.mangadex.network",), rate_per_s=100.0, burst=10, concurrency=2, per_host=True),
    )
    r = Rig(
        tmp_path,
        routes({"/rl": httpx.Response(429, headers={"Retry-After": "30"}), "/ok": ok_json}),
        classes=classes,
    )
    with pytest.raises(SourceError):
        r.http.get_json("https://api.mangadex.org/rl", priority=I)
    snap = r.governor.snapshot()
    assert snap["api"].cooldown_until > r.clock.t
    assert all(v.cooldown_until == 0.0 for k, v in snap.items() if k.startswith("nodes"))


def test_redirects_rechecked_per_hop(tmp_path: Path) -> None:
    r = Rig(
        tmp_path,
        routes(
            {
                "/a": httpx.Response(302, headers={"Location": "/b"}),
                "/b": ok_json,
                "/off": httpx.Response(302, headers={"Location": "https://evil.test/x"}),
                "/loop": httpx.Response(302, headers={"Location": "/loop"}),
                "/http": httpx.Response(302, headers={"Location": "http://api.mangadex.org/b"}),
            }
        ),
    )
    assert r.http.get_json("https://api.mangadex.org/a", priority=I) == {"a": 1}
    for path in ("/off", "/http"):
        with pytest.raises(SourceError) as e:
            r.http.get_json("https://api.mangadex.org" + path, priority=I)
        assert e.value.code == "forbidden_host"
    with pytest.raises(SourceError):
        r.http.get_json("https://api.mangadex.org/loop", priority=I)
    assert not any(q.url.host == "evil.test" for q in r.requests)


def test_get_retries_5xx_with_jitter_then_gives_up(tmp_path: Path) -> None:
    r = Rig(tmp_path, routes({"/x": httpx.Response(502)}))
    with pytest.raises(SourceError) as e:
        r.http.get_json("https://api.mangadex.org/x", priority=I)
    assert e.value.code == "unavailable"
    assert r.paths().count("/x") == defaults.HTTP_RETRY_ATTEMPTS
    assert len(r.clock.sleeps) == defaults.HTTP_RETRY_ATTEMPTS - 1
    assert all(s > 0 for s in r.clock.sleeps)


def test_get_bytes_metadata_and_cap(tmp_path: Path) -> None:
    r = Rig(
        tmp_path,
        routes(
            {
                "/i": httpx.Response(
                    200, content=b"abc", headers={"content-type": "image/png; x=1", "X-Cache": "HIT"}
                )
            }
        ),
    )
    res = r.http.get_bytes("https://api.mangadex.org/i", priority=I, max_bytes=10)
    assert (res.data, res.media_type, res.x_cache) == (b"abc", "image/png", "HIT")
    assert res.elapsed_ms >= 0 and res.http_version is not None
    with pytest.raises(SourceError) as e:
        r.http.get_bytes("https://api.mangadex.org/i", priority=I, max_bytes=2)
    assert e.value.code == "too_large"


def test_post_json_sends_json(tmp_path: Path) -> None:
    r = Rig(tmp_path, routes({"/report": httpx.Response(200)}))
    r.http.post_json(
        "https://api.mangadex.org/report", {"url": "u", "success": True}, priority=Priority.BACKGROUND
    )
    req = [q for q in r.requests if q.url.path == "/report"][0]
    assert req.method == "POST" and b'"success"' in req.content


def test_policy_blocks_before_any_request(tmp_path: Path) -> None:
    r = Rig(tmp_path, routes({}))
    with pytest.raises(SourceError) as e:
        r.http.get_json("https://evil.test/x", priority=I)
    assert e.value.code == "forbidden_host"
    assert r.requests == []


def test_unreachable_robots_counts_as_a_transport_failure(tmp_path: Path) -> None:
    # Settings must not say "working" for a site whose robots.txt (and so everything) cannot be reached.
    def boom(req: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("reset by peer")

    r = Rig(tmp_path, boom)
    with pytest.raises(SourceError) as e:
        r.http.get_json("https://api.mangadex.org/x", priority=I)
    assert e.value.code == "unavailable"
    assert r.http.last_transport_error() == "connect"


@pytest.mark.parametrize("fail_robots", [True, False])
def test_a_failed_fire_and_forget_post_leaves_source_status_alone(tmp_path: Path, fail_robots: bool) -> None:
    # live 2026-12-23: api.mangadex.network (image reports) answered 522, and MangaDex showed "unavailable"
    # in Settings while search and reading worked. Reports are telemetry, not the source.
    def handler(req: httpx.Request) -> httpx.Response:
        if req.url.path == "/robots.txt" and not fail_robots:
            return robots_ok()
        raise httpx.ConnectError("timed out")

    r = Rig(tmp_path, handler)
    with pytest.raises(SourceError):
        r.http.post_json("https://api.mangadex.network/report", {"success": True}, priority=I)
    assert r.http.last_transport_error() is None
