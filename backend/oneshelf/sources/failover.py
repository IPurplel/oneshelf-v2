"""One in-memory route preference per source. No probes while the library is idle."""

from __future__ import annotations

import logging
import ssl
import threading
import time
from collections.abc import Callable

import httpx

from oneshelf.settings import defaults
from oneshelf.sources.base import SourceError, Ticket

log = logging.getLogger(__name__)
_clock = time.monotonic


class NetworkFailure(SourceError):
    """Only connectivity failures can trigger a different route."""


class Failover:
    """Claim one direct probe when due. Never hold the lock over network or disk operations."""

    def __init__(self, source_id: str) -> None:
        self.source_id = source_id
        self._lock = threading.Lock()
        self._warp = False
        self._probe_at = 0.0
        self._generation = 0

    @property
    def warp(self) -> bool:
        with self._lock:
            return self._warp

    def run[T](self, send: Callable[[bool], T], ticket: Ticket) -> T:
        with self._lock:
            generation = self._generation
            use_warp = self._warp
            probe = use_warp and _clock() >= self._probe_at
            if probe:
                # Other readers continue over WARP during this probe, even for long downloads.
                self._probe_at = float("inf")
                use_warp = False
        try:
            try:
                result = send(use_warp)
            except NetworkFailure:
                if ticket.aborted:
                    raise SourceError("preempted", "request cancelled") from None
                use_warp = not use_warp
                result = send(use_warp)
            with self._lock:
                # An older request cannot undo a newer route change.
                if generation == self._generation and use_warp != self._warp:
                    self._generation += 1
                    self._warp = use_warp
                    self._probe_at = _clock() + defaults.WARP_RECHECK_S
                    log.info("Source %s switched to %s", self.source_id, "WARP" if use_warp else "direct")
            return result
        finally:
            with self._lock:
                if probe and generation == self._generation:
                    self._probe_at = _clock() + defaults.WARP_RECHECK_S


def transport_class(exc: BaseException) -> str:
    """'tls' | 'connect' | 'timeout' for a failed request (the failure class feeds adapter.status(), as does
    'refused' for a site whose robots.txt is a block page)."""
    if isinstance(exc, httpx.ProxyError):
        return "connect"
    seen: set[int] = set()
    cur: BaseException | None = exc
    while cur is not None and id(cur) not in seen:
        seen.add(id(cur))
        if isinstance(cur, ssl.SSLError):
            return "tls"
        msg = str(cur).lower()
        if "ssl" in msg or "tls" in msg or "certificate" in msg or "handshake" in msg:
            return "tls"
        cur = cur.__cause__ or cur.__context__
    if isinstance(exc, httpx.TimeoutException):
        return "timeout"
    return "connect"


def connection_failed(exc: httpx.HTTPError) -> bool:
    return (
        isinstance(
            exc, (httpx.NetworkError, httpx.TimeoutException, httpx.ProxyError, httpx.RemoteProtocolError)
        )
        and not isinstance(exc, httpx.PoolTimeout)
        and transport_class(exc) != "tls"
    )
