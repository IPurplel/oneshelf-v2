"""Shared builders for SourceHttp/RobotsGate tests: MockTransport routes, fake clock and sleep."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

import httpx

from oneshelf.config import Config
from oneshelf.sources.base import HostClass
from oneshelf.sources.governor import Governor
from oneshelf.sources.http import ClientPool, SourceHttp
from oneshelf.sources.policy import EgressPolicy
from oneshelf.sources.robots import RobotsGate

FIXTURES = Path(__file__).parent.parent.parent / "fixtures" / "sources"


class FakeClock:
    def __init__(self) -> None:
        self.t = 1000.0
        self.sleeps: list[float] = []

    def __call__(self) -> float:
        return self.t

    def sleep(self, s: float) -> None:
        self.sleeps.append(s)
        self.t += s


def public_resolver(host: str, port: object, **kw: object) -> list[tuple[object, ...]]:
    return [(2, 1, 6, "", ("93.184.216.34", 443))]


class Rig:
    def __init__(
        self,
        tmp_path: Path,
        handler: Callable[[httpx.Request], httpx.Response],
        *,
        hosts: tuple[str, ...] = ("api.mangadex.org", "*.mangadex.network", "www.gutenberg.org"),
        classes: tuple[HostClass, ...] | None = None,
    ) -> None:
        self.clock = FakeClock()
        self.requests: list[httpx.Request] = []

        def wrapped(req: httpx.Request) -> httpx.Response:
            self.requests.append(req)
            return handler(req)

        self.pool = ClientPool(Config(data_dir=tmp_path), transport=httpx.MockTransport(wrapped))
        self.policy = EgressPolicy(hosts, resolver=public_resolver, clock=self.clock)
        self.governor = Governor(
            classes
            if classes is not None
            else (HostClass("all", hosts, rate_per_s=1000.0, burst=1000, concurrency=4),),
            clock=self.clock,
            sleep=self.clock.sleep,
        )
        self.robots = RobotsGate(
            self.pool,
            ua_token="OneShelf",
            ttl_s=86400,
            clock=self.clock,
            governor=self.governor,
            policy=self.policy,
        )
        self.http = SourceHttp(
            source_id="t",
            pool=self.pool,
            policy=self.policy,
            robots=self.robots,
            governor=self.governor,
            sleep=self.clock.sleep,
            rng=lambda: 0.5,
        )

    def paths(self, *, skip_robots: bool = True) -> list[str]:
        return [r.url.path for r in self.requests if not (skip_robots and r.url.path == "/robots.txt")]


def robots_ok(text: str = "User-agent: *\nDisallow:\n") -> httpx.Response:
    return httpx.Response(200, text=text, headers={"content-type": "text/plain"})


def routes(table: dict[str, Any]) -> Callable[[httpx.Request], httpx.Response]:
    """table maps path -> Response | callable(request) -> Response; /robots.txt defaults to allow-all."""

    def handler(req: httpx.Request) -> httpx.Response:
        v = table.get(req.url.path)
        if v is None and req.url.path == "/robots.txt":
            return robots_ok()
        if v is None:
            return httpx.Response(404)
        return v(req) if callable(v) else v

    return handler
