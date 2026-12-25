"""Exercise the full network path with independent fake direct and SOCKS endpoints."""

from __future__ import annotations

from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Event

import httpx
import pytest

from oneshelf.config import Config
from oneshelf.settings import defaults
from oneshelf.sources.base import HostClass, Priority, SourceError
from oneshelf.sources.http import HttpStack, build_http
from tests.unit.sources._http_helpers import FakeClock, public_resolver, robots_ok

HOST = "www.noor-book.com"
URL = f"https://{HOST}/book"


class Links:
    def __init__(self) -> None:
        self.requests: list[tuple[str, httpx.Request]] = []
        self.fail: dict[tuple[str, str], Exception | httpx.Response] = {}
        self.ip = "1.1.1.1"
        self.paused = Event()
        self.resume = Event()
        self.block = False

    def handle(self, route: str, req: httpx.Request) -> httpx.Response:
        self.requests.append((route, req))
        path = req.url.path
        if self.block and route == "direct" and path == "/book":
            self.paused.set()
            assert self.resume.wait(4)
        error = self.fail.get((route, path))
        if isinstance(error, Exception):
            raise error
        if error is not None:
            return error
        if path == "/dns-query":
            assert route == "warp"
            a = req.url.params["type"] == "A"
            return httpx.Response(
                200, json={"Status": 0, "Answer": [{"type": 1, "data": self.ip}] if a else []}
            )
        if path == "/robots.txt":
            return robots_ok()
        return httpx.Response(200, text=route)

    def routes(self, path: str = "/book") -> list[str]:
        return [r for r, q in self.requests if q.url.path == path]


@pytest.fixture
def links(monkeypatch: pytest.MonkeyPatch) -> Iterator[Links]:
    pair = Links()
    monkeypatch.setattr(
        "oneshelf.sources.http.DualStackTransport",
        lambda **kw: httpx.MockTransport(lambda r: pair.handle("direct", r)),
    )
    monkeypatch.setattr(
        "oneshelf.sources.http._SocksTransport",
        lambda **kw: httpx.MockTransport(lambda r: pair.handle("warp", r)),
    )
    yield pair


@pytest.fixture
def clock(monkeypatch: pytest.MonkeyPatch) -> FakeClock:
    fake = FakeClock()
    monkeypatch.setattr("oneshelf.sources.failover._clock", fake)
    return fake


def make(sid: str = "noorbook", **env: str) -> HttpStack:
    cfg = Config.from_env({"ONESHELF_WARP_AUTO": "1", **env})
    stack = build_http(
        sid, cfg, (HOST,), (HostClass("site", (HOST,), rate_per_s=1000, burst=80, concurrency=5),)
    )
    if not cfg.noorbook_warp:
        stack.policy._resolver = public_resolver
    return stack


@pytest.fixture
def stack(links: Links) -> Iterator[HttpStack]:
    s = make()
    yield s
    s.close()


def read(s: HttpStack) -> str:
    return s.http.get_text(URL, priority=Priority.VIEW, accept="text/html")


def test_success_never_contacts_warp(stack: HttpStack, links: Links) -> None:
    assert read(stack) == "direct"
    assert {r for r, _ in links.requests} == {"direct"}


def test_prefers_working_route_per_source_then_recovers(
    stack: HttpStack, links: Links, clock: FakeClock
) -> None:
    links.fail["direct", "/book"] = httpx.ConnectTimeout("timeout")
    assert read(stack) == "warp"
    assert links.routes() == ["direct", "warp"]
    assert links.routes("/robots.txt") == ["direct", "warp"]
    assert links.routes("/dns-query") == ["warp", "warp"]
    assert stack.http.last_transport_error() is None
    links.fail.clear()
    other = make("adab")
    try:
        assert read(other) == "direct"
    finally:
        other.close()
    clock.sleep(defaults.WARP_RECHECK_S - 1)
    assert read(stack) == "warp"
    clock.sleep(2)
    assert read(stack) == read(stack) == "direct"
    assert links.routes() == ["direct", "warp", "direct", "warp", "direct", "direct"]


@pytest.mark.parametrize("stage", ["dns", "/robots.txt", "/book"])
def test_when_warp_drops_try_direct_immediately(stack: HttpStack, links: Links, stage: str) -> None:
    if stage == "dns":
        stack.policy._resolver = lambda *args, **kw: []
    else:
        links.fail["direct", stage] = httpx.ReadTimeout("timeout")
    assert read(stack) == "warp"
    links.fail.clear()
    stack.policy._resolver = public_resolver
    links.fail["warp", "/book"] = httpx.ProxyError("WARP proxy handshake failed")
    assert read(stack) == read(stack) == "direct"


def test_failed_alternative_does_not_pin(stack: HttpStack, links: Links) -> None:
    links.fail["direct", "/book"] = httpx.ConnectError("down")
    links.fail["warp", "/dns-query"] = httpx.ConnectError("proxy down")
    with pytest.raises(SourceError):
        read(stack)
    links.fail.clear()
    assert read(stack) == "direct"


@pytest.mark.parametrize(
    "stage,error",
    [
        ("/book", httpx.Response(403)),
        ("/book", httpx.Response(429)),
        ("/book", httpx.Response(404)),
        ("/book", httpx.Response(503)),
        ("/book", httpx.ConnectError("certificate verify failed")),
        ("/robots.txt", robots_ok("User-agent: *\nDisallow: /book")),
        ("/robots.txt", httpx.Response(429)),
        ("/robots.txt", httpx.ConnectError("certificate verify failed")),
        ("/book", httpx.Response(302, headers={"Location": "https://outside.test/"})),
    ],
)
def test_site_and_security_decisions_do_not_switch(
    stack: HttpStack, links: Links, stage: str, error: Exception | httpx.Response
) -> None:
    links.fail["direct", stage] = error
    with pytest.raises(SourceError):
        read(stack)
    assert all(route == "direct" for route, _ in links.requests)


def test_warp_verifies_dns_before_retry(stack: HttpStack, links: Links) -> None:
    links.fail["direct", "/book"] = httpx.ConnectError("offline")
    links.ip = "127.0.0.1"
    with pytest.raises(SourceError, match="forbidden_host"):
        read(stack)
    assert links.routes() == ["direct"] and links.routes("/dns-query") == ["warp", "warp"]


def test_no_replay_of_unsafe_post(stack: HttpStack, links: Links) -> None:
    links.fail["direct", "/book"] = httpx.ReadTimeout("connection lost")
    with pytest.raises(SourceError):
        stack.http.post_form(URL, {}, priority=Priority.VIEW, accept="text/html")
    assert links.routes() == ["direct"]


def test_force_warp_stays_private_and_auto_can_be_disabled(links: Links) -> None:
    for env, expected in [({"ONESHELF_NOORBOOK_WARP": "1"}, "warp"), ({"ONESHELF_WARP_AUTO": "0"}, "direct")]:
        s = make(**env)
        try:
            assert read(s) == expected
        finally:
            s.close()


def test_only_one_direct_probe(stack: HttpStack, links: Links, clock: FakeClock) -> None:
    links.fail["direct", "/book"] = httpx.ConnectTimeout("timeout")
    assert read(stack) == "warp"
    links.fail.clear()
    clock.sleep(defaults.WARP_RECHECK_S)
    links.block = True
    with ThreadPoolExecutor(1) as pool:
        pending = pool.submit(read, stack)
        try:
            assert links.paused.wait(2)
            assert read(stack) == "warp"
        finally:
            links.resume.set()
        assert pending.result() == "direct"
    assert read(stack) == "direct"


def test_resume_across_routes(
    stack: HttpStack, links: Links, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    class Broken(httpx.SyncByteStream):
        def __iter__(self) -> Iterator[bytes]:
            yield b"part"
            raise httpx.ReadError("lost")

    monkeypatch.setattr(defaults, "DOWNLOAD_CHUNK_BYTES", 4)
    links.fail["direct", "/book"] = httpx.Response(200, headers={"etag": '"book"'}, stream=Broken())
    links.fail["warp", "/book"] = httpx.Response(
        206, headers={"Content-Range": "bytes 4-7/8"}, content=b"done"
    )
    dest = tmp_path / "book"
    assert stack.http.download(URL, dest, priority=Priority.VIEW, max_bytes=32) == 8
    assert dest.read_bytes() == b"partdone"
    assert links.requests[-1][1].headers["range"] == "bytes=4-"


def test_failed_probe_keeps_warp_for_one_more_interval(
    stack: HttpStack, links: Links, clock: FakeClock
) -> None:
    links.fail["direct", "/book"] = httpx.ConnectError("offline")
    assert read(stack) == "warp"
    clock.sleep(defaults.WARP_RECHECK_S)
    assert read(stack) == "warp"
    links.fail.clear()
    assert read(stack) == "warp"
    clock.sleep(defaults.WARP_RECHECK_S)
    assert read(stack) == "direct"
    assert links.routes() == ["direct", "warp", "direct", "warp", "warp", "direct"]


def test_fixed_warp_never_tries_direct(links: Links) -> None:
    links.fail["warp", "/dns-query"] = httpx.ConnectError("down")
    stack = make(ONESHELF_NOORBOOK_WARP="1")
    try:
        with pytest.raises(SourceError):
            read(stack)
        assert {r for r, _ in links.requests} == {"warp"}
    finally:
        stack.close()


def test_cancelled_request_is_not_replayed(stack: HttpStack, links: Links) -> None:
    from oneshelf.sources.base import Ticket

    links.fail["direct", "/book"] = httpx.ReadTimeout("offline")
    with pytest.raises(SourceError, match="preempted"):
        stack.http.get_bytes(URL, priority=Ticket(Priority.VIEW, should_abort=lambda: True), max_bytes=100)
    assert not links.routes("/dns-query")


def test_no_failover_on_non_public_dns(stack: HttpStack, links: Links) -> None:
    stack.policy._resolver = lambda *args, **kwargs: [(2, 1, 6, "", ("192.168.1.2", 443))]
    with pytest.raises(SourceError, match="forbidden_host"):
        read(stack)
    assert not links.requests


def test_automatic_setting_opt_in() -> None:
    assert not Config.from_env({}).warp_auto
    assert Config.from_env({"ONESHELF_WARP_AUTO": "1"}).warp_auto
