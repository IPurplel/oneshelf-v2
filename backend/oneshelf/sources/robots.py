"""RobotsGate (ARCHITECTURE 7.2 step 2): robots.txt per origin, RFC 9309 via protego, stricter on purpose.

2xx text/plain, or any body that reads as a robots file -> parsed. 4xx other than 429 -> allow all (RFC 9309 2.3.1.3: no rules published; e.g. a file
host answering a missing robots.txt with 403 AccessDenied). A 2xx non-text body is no robots file (allow all) unless it is a bot-challenge page; a challenge page, a
cross-origin redirect, or an egress refusal -> disallow all (``robots_disallowed``) until ``ROBOTS_FAILURE_RETRY_S``
later. 429, 5xx, network or DNS failure
-> nothing is fetched either, but the error is ``unavailable`` (the site said nothing; we could not read it) and
the file is tried again after ``ROBOTS_UNREACHABLE_RETRY_S``; a 5xx that is a block page is a refusal
(``unavailable``, ``RobotsRefused``, asked again after ``ROBOTS_FAILURE_RETRY_S``); otherwise rules read before stay in force meanwhile (RFC 9309 2.4). Every failure is logged with its reason. The check is by path and
applies to every method (a POST is no way around robots). robots.txt redirects (RFC 9309 2.3.1.2): up to
``HTTP_MAX_REDIRECTS`` hops, each through the egress policy; a hop to another origin makes the original origin
disallow-all (the target's file serves the target origin only); more hops -> disallow-all. ``Crawl-delay`` -> ``governor.clamp_rate``.
"""

from __future__ import annotations

import logging
import re
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING, Any

import httpx
from protego import Protego

from oneshelf.settings import defaults
from oneshelf.sources.base import SourceError, Ticket
from oneshelf.sources.failover import NetworkFailure, connection_failed

if TYPE_CHECKING:
    from oneshelf.sources.governor import Governor
    from oneshelf.sources.http import ClientPool
    from oneshelf.sources.policy import EgressPolicy

log = logging.getLogger(__name__)

_MAX_ROBOTS_BYTES = 512 * 1024
_BOM = b"\xef\xbb\xbf"  # left in place, it would hide the first line, and with it the first group of rules
_CHALLENGE = re.compile(
    r"just a moment|challenge-platform|cf-chl|cf_chl|captcha|ddos-guard|attention required|access denied",
    re.IGNORECASE,
)
_BLOCK_PAGE = re.compile(r"blocked|attack id|access denied", re.IGNORECASE)
_REDIRECTS = frozenset({301, 302, 303, 307, 308})
_RULES_LINE = re.compile(r"^[ \t]*user-agent[ \t]*:", re.IGNORECASE | re.MULTILINE)


def _is_rules_file(text: str) -> bool:
    """A robots file served with a wrong (or no) media type; a page that only quotes one starts with markup."""
    body = text.lstrip("\ufeff \t\r\n")
    return not body.startswith("<") and _RULES_LINE.search(body) is not None


class RobotsRefused(SourceError):
    """robots.txt was answered with a block page: the site (or its firewall) refuses our client."""


def _is_block_page(resp: httpx.Response) -> bool:
    text = resp.text[:65536]
    media = resp.headers.get("content-type", "").split(";")[0].strip().lower()
    html = media == "text/html" or text.lstrip("\ufeff \t\r\n").startswith("<")
    return html and _BLOCK_PAGE.search(text) is not None


@dataclass
class _Entry:
    rules: Any | None  # Protego, or None = disallow all
    expires: float
    code: str = "robots_disallowed"  # the SourceError code while rules is None
    reason: str = ""
    refused: bool = False  # a block page: still "unavailable", but the site said no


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
        failover: bool = False,
    ) -> None:
        self._failover = failover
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
                    stale, entry = entry, self._load(origin, url, ticket)
                    if (
                        entry.code == "unavailable"
                        and not entry.refused
                        and stale is not None
                        and stale.rules is not None
                    ):
                        # RFC 9309 2.4: a cached copy may outlive its 24 hours while the file is unreachable
                        entry = replace(stale, expires=entry.expires)
                    self._entries[origin] = entry
        if entry.rules is None:
            if entry.code == "unavailable":
                wait = max(0.0, entry.expires - self._clock())
                if entry.refused:
                    raise RobotsRefused("unavailable", f"refused: {entry.reason}", retry_after=wait)
                raise SourceError("unavailable", f"robots.txt unreachable: {entry.reason}", retry_after=wait)
            raise SourceError("robots_disallowed", f"robots.txt unreadable: {entry.reason}")
        target = url.raw_path.decode()
        full = f"{origin}{target}"
        if not entry.rules.can_fetch(full, self._ua):
            if full.startswith(defaults.ROBOTS_OWNER_EXCEPTIONS):
                return  # owner-approved official-API exception (defaults.ROBOTS_OWNER_EXCEPTIONS)
            raise SourceError("robots_disallowed", f"robots.txt disallows {url.path}")

    # ---- fetching --------------------------------------------------------------------------
    def _fail(self, origin: str, reason: str) -> _Entry:
        log.warning("robots.txt for %s refused or unreadable (%s); treated as disallow-all", origin, reason)
        return _Entry(None, self._clock() + defaults.ROBOTS_FAILURE_RETRY_S, "robots_disallowed", reason)

    def _unreachable(self, origin: str, reason: str) -> _Entry:
        log.warning("robots.txt for %s could not be fetched (%s); retrying soon", origin, reason)
        return _Entry(None, self._clock() + defaults.ROBOTS_UNREACHABLE_RETRY_S, "unavailable", reason)

    def _refused(self, origin: str, reason: str) -> _Entry:
        log.warning("robots.txt for %s refused our client (%s); nothing is fetched", origin, reason)
        expires = self._clock() + defaults.ROBOTS_FAILURE_RETRY_S
        return _Entry(None, expires, "unavailable", reason, refused=True)

    def _load(self, origin: str, url: httpx.URL, ticket: Ticket) -> _Entry:
        try:
            resp, final = self._fetch(httpx.URL(f"{origin}/robots.txt"), ticket)
        except SourceError as e:
            if self._failover and isinstance(e, NetworkFailure):
                raise
            if (
                e.code == "rate_limited"
            ):  # our own queue timed out; not the site's answer, so nothing is cached
                raise
            if e.code == "forbidden_host":  # egress policy: an off-allowlist redirect or a non-public address
                return self._fail(origin, f"{e.code}: {e.detail}")
            return self._unreachable(origin, f"{e.code}: {e.detail}")
        except httpx.HTTPError as e:
            if self._failover and connection_failed(e):
                # No negative cache for a broken route. HTTP refusals and rules remain authoritative.
                raise NetworkFailure("unavailable", "robots.txt connection failed") from e
            return self._unreachable(origin, f"{type(e).__name__}: {e}")
        if resp is None:
            return self._fail(origin, "too many redirects")
        final_origin = f"{final.scheme}://{final.netloc.decode()}"
        entry = self._interpret(resp, origin, url.host if final_origin == origin else final.host)
        if final_origin == origin:
            return entry
        # RFC 9309 2.3.1.2, stricter reading: the file of another origin is not this origin's file. It is kept
        # for the origin it came from; the original origin is disallow-all.
        if entry.rules is not None:
            self._entries.setdefault(final_origin, entry)
        return self._fail(origin, f"redirected to another origin {final_origin}")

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

    def _interpret(self, resp: httpx.Response, origin: str, host: str) -> _Entry:
        status = resp.status_code
        if status >= 500 and _is_block_page(resp):
            return self._refused(origin, f"HTTP {status}, block page")
        if status == 429 or status >= 500:
            return self._unreachable(origin, f"HTTP {status}")
        if 400 <= status < 500:  # RFC 9309 2.3.1.3: "unavailable" -> the site published no rules
            self._apply_delay(host, None)
            return _Entry(Protego.parse(""), self._clock() + self._ttl)
        if not 200 <= status < 300:
            return self._fail(origin, f"HTTP {status}")
        media = resp.headers.get("content-type", "").split(";")[0].strip().lower()
        if media != "text/plain" and not _is_rules_file(resp.text):
            if _CHALLENGE.search(
                resp.text[:65536]
            ):  # a bot-challenge page: the site is screening automated access
                return self._fail(origin, f"HTTP {status}, bot-challenge page")
            # a site's ordinary page served at /robots.txt (an app's catch-all route): no robots file exists there
            log.info(
                "robots.txt for %s is a %s page, not a robots file; no rules", origin, media or "typeless"
            )
            self._apply_delay(host, None)
            return _Entry(Protego.parse(""), self._clock() + self._ttl)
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
            # iter_bytes() already decoded any Content-Encoding: drop the encoding headers, or httpx decodes again
            headers = [
                (k, v)
                for k, v in r.headers.multi_items()
                if k.lower() not in ("content-encoding", "content-length", "transfer-encoding")
            ]
            return httpx.Response(r.status_code, headers=headers, content=bytes(buf.removeprefix(_BOM)))

    def _apply_delay(self, host: str, delay: float | None) -> None:
        if self._governor is not None:
            self._governor.clamp_rate(host, float(delay) if delay else 0.0)
