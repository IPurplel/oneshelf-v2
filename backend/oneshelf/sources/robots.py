"""RobotsGate (ARCHITECTURE 7.2 step 2): robots.txt per origin, RFC 9309 via protego, stricter on purpose.

2xx text/plain -> parsed. 404/410 -> allow all. 401/403/429, a non-text body (bot-challenge HTML), other
4xx, 5xx, network failure -> disallow all until ``ROBOTS_FAILURE_RETRY_S`` later. The check is by path and
applies to every method (a POST is no way around robots). robots.txt redirects (RFC 9309 2.3.1.2): up to
``HTTP_MAX_REDIRECTS`` hops, each through the egress policy; a hop to another origin makes the original origin
disallow-all (the target's file serves the target origin only); more hops -> disallow-all. ``Crawl-delay`` -> ``governor.clamp_rate``.
"""

from __future__ import annotations

import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

import httpx
from protego import Protego

from oneshelf.settings import defaults
from oneshelf.sources.base import SourceError, Ticket

if TYPE_CHECKING:
    from oneshelf.sources.governor import Governor
    from oneshelf.sources.http import ClientPool
    from oneshelf.sources.policy import EgressPolicy

_MAX_ROBOTS_BYTES = 512 * 1024
_REDIRECTS = frozenset({301, 302, 303, 307, 308})


@dataclass
class _Entry:
    rules: Any | None  # Protego, or None = disallow all
    expires: float


class RobotsGate:
    def __init__(
        self,
        pool: ClientPool,
        *,
        ua_token: str,
        ttl_s: int,
        clock: Callable[[], float] = time.monotonic,
        governor: Governor | None = None,
        policy: EgressPolicy | None = None,
        max_connections: int = 2,
    ) -> None:
        self._pool = pool
        self._ua = ua_token
        self._ttl = ttl_s
        self._clock = clock
        self._governor = governor
        self._policy = policy
        self._max_connections = max_connections
        self._entries: dict[str, _Entry] = {}
        self._locks: dict[str, threading.Lock] = {}
        self._guard = threading.Lock()

    def check(self, url: httpx.URL, ticket: Ticket) -> None:
        origin = f"{url.scheme}://{url.netloc.decode()}"
        entry = self._entries.get(origin)
        if entry is None or entry.expires <= self._clock():
            with self._guard:
                lock = self._locks.setdefault(origin, threading.Lock())
            with lock:  # single-flight per origin
                entry = self._entries.get(origin)
                if entry is None or entry.expires <= self._clock():
                    entry = self._load(origin, url, ticket)
                    self._entries[origin] = entry
        if entry.rules is None:
            raise SourceError("robots_disallowed", "robots.txt unavailable or unreadable")
        target = url.raw_path.decode()
        if not entry.rules.can_fetch(f"{origin}{target}", self._ua):
            raise SourceError("robots_disallowed", f"robots.txt disallows {url.path}")

    # ---- fetching --------------------------------------------------------------------------
    def _fail(self) -> _Entry:
        return _Entry(None, self._clock() + defaults.ROBOTS_FAILURE_RETRY_S)

    def _load(self, origin: str, url: httpx.URL, ticket: Ticket) -> _Entry:
        try:
            resp, final = self._fetch(httpx.URL(f"{origin}/robots.txt"), ticket)
        except SourceError:
            return self._fail()
        except httpx.HTTPError:
            return self._fail()
        if resp is None:  # too many redirects
            return self._fail()
        final_origin = f"{final.scheme}://{final.netloc.decode()}"
        entry = self._interpret(resp, url.host if final_origin == origin else final.host)
        if final_origin == origin:
            return entry
        # RFC 9309 2.3.1.2, stricter reading: the file of another origin is not this origin's file. It is kept
        # for the origin it came from; the original origin is disallow-all.
        if entry.rules is not None:
            self._entries.setdefault(final_origin, entry)
        return self._fail()

    def _fetch(self, robots_url: httpx.URL, ticket: Ticket) -> tuple[httpx.Response | None, httpx.URL]:
        """GET robots.txt following up to HTTP_MAX_REDIRECTS hops; every hop passes the egress policy."""
        for _hop in range(defaults.HTTP_MAX_REDIRECTS + 1):
            if self._policy is not None:
                robots_url = self._policy.check_url(str(robots_url))
                self._policy.check_resolved(robots_url.host)
            client = self._pool.client_for(robots_url.host, max_connections=self._max_connections)
            if self._governor is not None:
                with self._governor.slot(robots_url, ticket):
                    resp = self._get(client, robots_url)
            else:
                resp = self._get(client, robots_url)
            location = resp.headers.get("Location")
            if resp.status_code in _REDIRECTS and location:
                robots_url = robots_url.join(location)
                continue
            return resp, robots_url
        return None, robots_url

    def _interpret(self, resp: httpx.Response, host: str) -> _Entry:
        status = resp.status_code
        if status in (404, 410):
            self._apply_delay(host, None)
            return _Entry(Protego.parse(""), self._clock() + self._ttl)
        if not 200 <= status < 300:
            return self._fail()
        media = resp.headers.get("content-type", "").split(";")[0].strip().lower()
        if media != "text/plain":
            return self._fail()
        rules = Protego.parse(resp.text)
        self._apply_delay(host, rules.crawl_delay(self._ua))
        return _Entry(rules, self._clock() + self._ttl)

    @staticmethod
    def _get(client: httpx.Client, url: httpx.URL) -> httpx.Response:
        with client.stream("GET", url, headers={"Accept": "text/plain"}) as r:
            buf = bytearray()
            for chunk in r.iter_bytes(8192):
                buf += chunk
                if len(buf) > _MAX_ROBOTS_BYTES:
                    break
            return httpx.Response(r.status_code, headers=r.headers, content=bytes(buf))

    def _apply_delay(self, host: str, delay: float | None) -> None:
        if self._governor is not None:
            self._governor.clamp_rate(host, float(delay) if delay else 0.0)
