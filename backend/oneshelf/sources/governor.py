"""Per-host-class rate/concurrency governor with priorities (CONTRACT FILE; ARCHITECTURE 7.2).

One Governor per adapter, built from its HostClass list. A request is charged to EVERY matching class (one
token + one concurrency slot each, per concrete host for ``per_host`` classes). Waiters are ordered by their
ticket's *current* priority then arrival (``after_peers`` tickets last). AHEAD/PREFETCH/BACKGROUND can never take the last free slot nor the
last token of a class that has more than one, so the page on screen never waits behind prefetch (P-6).
"""

from __future__ import annotations

import threading
import time
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field

import httpx

from oneshelf.settings import defaults
from oneshelf.sources.base import RESERVED_FOR, HostClass, Priority, SourceError, Ticket

_POLL_S = 0.25  # re-check period while waiting for a slot (a release also wakes waiters at once)


def _host_matches(patterns: Sequence[str], host: str) -> bool:
    host = host.lower()
    for p in patterns:
        p = p.lower()
        if p.startswith("*."):
            if host.endswith(p[1:]) and len(host) > len(p) - 1:
                return True
        elif host == p:
            return True
    return False


def _class_matches(c: HostClass, host: str, path: str) -> bool:
    if not _host_matches(c.hosts, host):
        return False
    if c.path_prefix is not None and not path.startswith(c.path_prefix):
        return False
    return not any(path.startswith(x) for x in c.exclude_prefixes)


_PROBE_PATHS = ("/robots.txt", "/")


def ungoverned_probes(hosts: Sequence[str], classes: Sequence[HostClass]) -> list[tuple[str, str]]:
    """(host, path) pairs among ``/robots.txt`` and ``/`` on each concrete allowed host that no class matches:
    such a request would pass the egress policy and robots but get no rate, burst or concurrency limit."""
    return [
        (host, path)
        for host in hosts
        if not host.startswith("*")
        for path in _PROBE_PATHS
        if not any(_class_matches(c, host, path) for c in classes)
    ]


@dataclass
class _Bucket:
    cls: HostClass
    key: str
    tokens: float
    last: float
    in_use: int = 0
    cooldown_until: float = 0.0
    min_interval: float | None = None  # robots Crawl-delay clamp

    def rate(self) -> float:
        r = self.cls.rate_per_s
        return min(r, 1.0 / self.min_interval) if self.min_interval else r

    def burst(self) -> int:
        return 1 if self.min_interval else self.cls.burst

    def refill(self, now: float) -> None:
        if now > self.last:
            self.tokens = min(float(self.burst()), self.tokens + (now - self.last) * self.rate())
        self.last = now


@dataclass(eq=False)
class _Waiter:
    ticket: Ticket
    seq: int
    arrived: float
    buckets: list[_Bucket]

    def order(self) -> tuple[int, bool, int]:
        return int(self.ticket.priority), self.ticket.after_peers, self.seq


@dataclass(frozen=True)
class ClassState:
    tokens: float
    in_use: int
    waiters: dict[Priority, int] = field(default_factory=dict)
    cooldown_until: float = 0.0


class Governor:
    def __init__(
        self,
        classes: Sequence[HostClass],
        *,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._classes = tuple(classes)
        self._clock = clock
        self._sleep = sleep
        self._real_wait = sleep is time.sleep
        self._cond = threading.Condition()
        self._buckets: dict[tuple[str, str], _Bucket] = {}
        self._waiters: list[_Waiter] = []
        self._seq = 0

    # ---- matching --------------------------------------------------------------------------
    def classes_for(self, url: httpx.URL) -> list[str]:
        return [c.name for c in self._matching(url)]

    def _matching(self, url: httpx.URL) -> list[HostClass]:
        return [c for c in self._classes if _class_matches(c, url.host, url.path or "/")]

    def _bucket(self, c: HostClass, host: str) -> _Bucket:
        key = (c.name, host.lower() if c.per_host else "")
        b = self._buckets.get(key)
        if b is None:
            name = f"{c.name}@{key[1]}" if key[1] else c.name
            b = self._buckets[key] = _Bucket(c, name, float(c.burst), self._clock())
        return b

    # ---- eligibility -----------------------------------------------------------------------
    def _eligible(self, w: _Waiter, now: float) -> tuple[bool, float | None, bool]:
        """(grantable, token/cooldown wait hint in seconds, blocked on a concurrency slot)."""
        low = w.ticket.priority > RESERVED_FOR
        ok, hint, slot_blocked = True, None, False
        for b in w.buckets:
            b.refill(now)
            if now < b.cooldown_until:
                ok = False
                hint = max(hint or 0.0, b.cooldown_until - now)
            need_slots = 2 if low and b.cls.concurrency > 1 else 1
            if b.cls.concurrency - b.in_use < need_slots:
                ok = False
                slot_blocked = True
            need_tokens = 2.0 if low and b.burst() > 1 else 1.0
            if b.tokens < need_tokens - 1e-9:
                ok = False
                hint = max(hint or 0.0, (need_tokens - b.tokens) / b.rate())
        return ok, hint, slot_blocked

    def _blocked_by_better_waiter(self, w: _Waiter, now: float) -> bool:
        mine = {id(b) for b in w.buckets}
        for v in self._waiters:
            if v is w or v.order() >= w.order():
                continue
            if mine.isdisjoint(id(b) for b in v.buckets):
                continue
            if self._eligible(v, now)[0]:
                return True
        return False

    # ---- the slot --------------------------------------------------------------------------
    @contextmanager
    def slot(self, url: httpx.URL, ticket: Ticket) -> Iterator[None]:
        classes = self._matching(url)
        if not classes:
            yield
            return
        for c in classes:
            if ticket.priority < c.min_priority:
                raise AssertionError(
                    f"class {c.name!r} accepts only priority >= {c.min_priority.name}, got {ticket.priority.name}"
                )
        with self._cond:
            buckets = [self._bucket(c, url.host) for c in classes]
            self._seq += 1
            w = _Waiter(ticket, self._seq, self._clock(), buckets)
            self._waiters.append(w)
        wake = self._wake
        ticket.add_listener(wake)
        granted = False
        try:
            with self._cond:
                while True:
                    now = self._clock()
                    ok, hint, slot_blocked = self._eligible(w, now)
                    if ok and not self._blocked_by_better_waiter(w, now):
                        for b in buckets:
                            b.tokens -= 1.0
                            b.in_use += 1
                        granted = True
                        self._waiters.remove(w)  # no longer waiting: it holds the slot now
                        self._cond.notify_all()
                        break
                    waited = now - w.arrived
                    limit = float(defaults.GOVERNOR_MAX_WAIT_S[ticket.priority])
                    if waited >= limit:
                        raise SourceError(
                            "rate_limited",
                            "waited too long for a request slot",
                            retry_after=max(1.0, hint or 1.0),
                        )
                    resting = max(b.cooldown_until for b in buckets) - now
                    if resting > limit - waited:  # the site asked for a longer rest than this caller waits
                        raise SourceError("rate_limited", "the site asked us to wait", retry_after=resting)
                    timeout = hint if (hint is not None and not slot_blocked) else _POLL_S
                    timeout = max(1e-4, min(timeout, limit - waited))
                    if self._real_wait:
                        self._cond.wait(timeout)
                    else:
                        self._cond.release()
                        try:
                            self._sleep(timeout)
                        finally:
                            self._cond.acquire()
            yield
        finally:
            ticket.remove_listener(wake)
            with self._cond:
                if w in self._waiters:
                    self._waiters.remove(w)
                if granted:
                    for b in buckets:
                        b.in_use -= 1
                self._cond.notify_all()

    def _wake(self) -> None:
        with self._cond:
            self._cond.notify_all()

    def better_waiting(self, url: httpx.URL, ticket: Ticket) -> bool:
        """True when a waiter with a lower priority value than ``ticket`` is blocked on a *concurrency slot* of a
        bucket this URL charges, i.e. giving up the slot we hold would let it start (a waiter that only waits for
        tokens gains nothing from us yielding). Used by preemptible downloads between chunks."""
        classes = self._matching(url)
        if not classes:
            return False
        with self._cond:
            mine = {id(self._bucket(c, url.host)) for c in classes}
            mine_prio = ticket.priority
            for w in self._waiters:
                if w.ticket.priority >= mine_prio:
                    continue
                low = w.ticket.priority > RESERVED_FOR
                for b in w.buckets:
                    if id(b) not in mine:
                        continue
                    need_slots = 2 if low and b.cls.concurrency > 1 else 1
                    if b.cls.concurrency - b.in_use < need_slots:
                        return True
        return False

    # ---- external pressure -----------------------------------------------------------------
    def cool_down(self, url: httpx.URL, seconds: float) -> None:
        """429/503 with Retry-After: the class(es) this URL matched accept nothing for ``seconds``."""
        with self._cond:
            until = self._clock() + seconds
            for c in self._matching(url):
                b = self._bucket(c, url.host)
                b.cooldown_until = max(b.cooldown_until, until)
            self._cond.notify_all()

    def clamp_rate(self, host: str, min_interval_s: float) -> None:
        """robots Crawl-delay: every class matching ``host`` is limited to one request per interval, burst 1.
        Never raises a declared budget; ``min_interval_s <= 0`` clears the clamp."""
        with self._cond:
            now = self._clock()
            for c in self._classes:
                if not _host_matches(c.hosts, host):
                    continue
                b = self._bucket(c, host)
                b.refill(now)
                b.min_interval = min_interval_s if min_interval_s > 0 else None
                b.tokens = min(b.tokens, float(b.burst()))
            self._cond.notify_all()

    def snapshot(self) -> dict[str, ClassState]:
        with self._cond:
            now = self._clock()
            out: dict[str, ClassState] = {}
            for b in self._buckets.values():
                b.refill(now)
                waiting: dict[Priority, int] = {}
                for w in self._waiters:
                    if any(x is b for x in w.buckets):
                        waiting[w.ticket.priority] = waiting.get(w.ticket.priority, 0) + 1
                out[b.key] = ClassState(b.tokens, b.in_use, waiting, b.cooldown_until)
            for c in self._classes:  # classes never used yet still appear (full bucket)
                if c.name not in out and not c.per_host:
                    out[c.name] = ClassState(float(c.burst), 0, {}, 0.0)
            return out


_CAPS: dict[str, dict[str, dict[str, object]]] = {
    "mangadex": defaults.MANGADEX_CLASSES,
    "gutenberg": defaults.GUTENBERG_CLASSES,
    "3asq": defaults.THREEASQ_CLASSES,
    "noorbook": defaults.NOORBOOK_CLASSES,
    "safahat": defaults.SAFAHAT_CLASSES,
    "standardebooks": defaults.STANDARDEBOOKS_CLASSES,
    "arxiv": defaults.ARXIV_CLASSES,
    "webtoon": defaults.WEBTOON_CLASSES,
    "tapas": defaults.TAPAS_CLASSES,
    "archive": defaults.ARCHIVE_CLASSES,
    "openiti": defaults.OPENITI_CLASSES,
    "aco": defaults.ACO_CLASSES,
    "peppercarrot": defaults.PEPPERCARROT_CLASSES,
    "openstax": defaults.OPENSTAX_CLASSES,
    "greentea": defaults.GREENTEA_CLASSES,
    "factbook": defaults.FACTBOOK_CLASSES,
    "nasa": defaults.NASA_CLASSES,
    "mitocw": defaults.MITOCW_CLASSES,
    "tomorrows": defaults.TOMORROWS_CLASSES,
    "dadd": defaults.DADD_CLASSES,
    "enwikisource": defaults.ENWIKISOURCE_CLASSES,
    "arwikibooks": defaults.ARWIKIBOOKS_CLASSES,
    "enwikibooks": defaults.ENWIKIBOOKS_CLASSES,
    "arwikiquote": defaults.ARWIKIQUOTE_CLASSES,
    "enwikiquote": defaults.ENWIKIQUOTE_CLASSES,
    "arwikiversity": defaults.ARWIKIVERSITY_CLASSES,
    "enwikiversity": defaults.ENWIKIVERSITY_CLASSES,
    "eswikisource": defaults.ESWIKISOURCE_CLASSES,
    "dewikisource": defaults.DEWIKISOURCE_CLASSES,
    "itwikisource": defaults.ITWIKISOURCE_CLASSES,
    "fawikisource": defaults.FAWIKISOURCE_CLASSES,
    "trwikisource": defaults.TRWIKISOURCE_CLASSES,
    "urwikisource": defaults.URWIKISOURCE_CLASSES,
    "storybooks": defaults.STORYBOOKS_CLASSES,
    "letsread": defaults.LETSREAD_CLASSES,
    "aozora": defaults.AOZORA_CLASSES,
    "ebookslibres": defaults.EBOOKSLIBRES_CLASSES,
    "wolnelektury": defaults.WOLNELEKTURY_CLASSES,
    "ganjoor": defaults.GANJOOR_CLASSES,
    "blackjack": defaults.BLACKJACK_CLASSES,
    "grisebouille": defaults.GRISEBOUILLE_CLASSES,
    "mimieunice": defaults.MIMIEUNICE_CLASSES,
    "wikisource": defaults.WIKISOURCE_CLASSES,
    "oapen": defaults.OAPEN_CLASSES,
    "fadedpage": defaults.FADEDPAGE_CLASSES,
    "xkcd": defaults.XKCD_CLASSES,
    "siyavula": defaults.SIYAVULA_CLASSES,
    "sandraandwoo": defaults.SANDRAANDWOO_CLASSES,
    "dieselsweeties": defaults.DIESELSWEETIES_CLASSES,
    "positivenegatives": defaults.POSITIVENEGATIVES_CLASSES,
    "local": {},  # phase 3: imported files, no network, no host classes
}


def check_caps(adapter_id: str, classes: Sequence[HostClass]) -> None:
    """A declared budget above the defaults cap is a startup error. The test adapter ('fake') has no caps."""
    if adapter_id == "fake":
        return
    caps = _CAPS.get(adapter_id)
    if caps is None:
        raise ValueError(f"no budget caps are defined for adapter {adapter_id!r}")
    for c in classes:
        cap = caps.get(c.name)
        if cap is None:
            raise ValueError(f"{adapter_id}: unknown host class {c.name!r}")
        if c.rate_per_s > float(cap["rate_per_s"]) + 1e-9:  # type: ignore[arg-type]
            raise ValueError(
                f"{adapter_id}/{c.name}: rate {c.rate_per_s}/s exceeds cap {cap['rate_per_s']}/s"
            )
        if c.burst > int(cap["burst"]):  # type: ignore[call-overload]
            raise ValueError(f"{adapter_id}/{c.name}: burst {c.burst} exceeds cap {cap['burst']}")
        if c.concurrency > int(cap["concurrency"]):  # type: ignore[call-overload]
            raise ValueError(
                f"{adapter_id}/{c.name}: concurrency {c.concurrency} exceeds cap {cap['concurrency']}"
            )
