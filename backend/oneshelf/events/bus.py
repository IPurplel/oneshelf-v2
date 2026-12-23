"""In-process event bus behind ``GET /api/events`` (P4-6; docs/plan/phase-4.md P4-6; API-EVENT-003/-009).

``publish`` is thread-safe and never blocks: it stamps a per-profile id, appends to a bounded replay ring and hands
the frame to each open stream of *that profile* with ``loop.call_soon_threadsafe``. A stream whose queue is full
loses its backlog and gets one ``resync`` (the client refetches), so a slow reader can never hold up a publisher
(Review focus 7). Cost per publish is O(open streams of the profile), independent of other profiles (F-4).
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import threading
import time
from collections import deque
from dataclasses import dataclass

from oneshelf.events.types import Event
from oneshelf.settings import defaults

log = logging.getLogger("oneshelf.events")


@dataclass(frozen=True)
class Frame:
    """One delivered event; ``id`` is the per-profile sequence number sent as the SSE ``id:``."""

    id: int
    event: Event


class Subscription:
    """An open stream: an async iterator of ``Frame`` that ends when closed. ``close`` is thread-safe."""

    def __init__(self, bus: EventBus, profile_id: str, loop: asyncio.AbstractEventLoop) -> None:
        self._bus = bus
        self.profile_id = profile_id
        self._loop = loop
        self._queue: asyncio.Queue[Frame | None] = asyncio.Queue(defaults.EVENTS_QUEUE_MAX)
        self._ended = False  # touched only on the loop thread
        self._serial = 0
        self.position: int | None = (
            None  # where a stream that named no last id starts (its first SSE ``id:``)
        )

    def __aiter__(self) -> Subscription:
        return self

    async def __anext__(self) -> Frame:
        if self._ended and self._queue.empty():
            raise StopAsyncIteration
        item = await self._queue.get()
        if item is None:
            self._ended = True
            raise StopAsyncIteration
        return item

    # ---- loop-thread helpers ---------------------------------------------------------------
    def _offer(self, frame: Frame) -> None:
        if self._ended:
            return
        try:
            self._queue.put_nowait(frame)
        except asyncio.QueueFull:
            self._drain()
            self._queue.put_nowait(Frame(frame.id, Event("resync")))

    def _drain(self) -> None:
        while not self._queue.empty():
            self._queue.get_nowait()

    def _finish(self) -> None:
        if self._ended:
            return
        self._ended = True
        self._drain()
        self._queue.put_nowait(None)

    # ---- any thread ------------------------------------------------------------------------
    def close(self) -> None:
        self._bus._unregister(self)
        self._call(self._finish)

    def _call(self, fn: object, *args: Frame) -> None:
        with contextlib.suppress(RuntimeError):  # the loop is already closed (shutdown)
            self._loop.call_soon_threadsafe(fn, *args)  # type: ignore[arg-type]


class EventBus:
    def __init__(self, first_id: int | None = None) -> None:
        # Ids start at the clock, not at 0: after a restart a browser returns with an id of the old process, and a
        # small number could look like a place in the new ring and hide what it missed. Below the floor = resync.
        self._base = int(time.time() * 1000) if first_id is None else first_id
        self._lock = threading.Lock()
        self._subs: dict[str, list[Subscription]] = {}
        self._rings: dict[str, deque[Frame]] = {}
        self._seq: dict[str, int] = {}
        self._floor: dict[str, int] = {}  # id of the newest event evicted from the ring
        self._closed = False

    # ---- publisher side (any thread) -------------------------------------------------------
    def publish(self, profile_id: str, event: Event) -> None:
        try:
            with self._lock:
                if self._closed:
                    return
                seq = self._seq.get(profile_id, self._base) + 1
                self._seq[profile_id] = seq
                frame = Frame(seq, event)
                ring = self._rings.setdefault(profile_id, deque())
                ring.append(frame)
                if len(ring) > defaults.EVENTS_REPLAY_MAX:
                    self._floor[profile_id] = ring.popleft().id
                targets = list(self._subs.get(profile_id, ()))
            for sub in targets:
                sub._call(sub._offer, frame)
        except Exception:  # the contract: never raises
            log.exception("event publish failed")

    # ---- subscriber side (call from the event loop that will iterate) ----------------------
    def subscribe(self, profile_id: str, last_event_id: int | None) -> Subscription:
        sub = Subscription(self, profile_id, asyncio.get_running_loop())
        evicted: list[Subscription] = []
        with self._lock:
            if self._closed:
                sub._finish()
                return sub
            mine = self._subs.setdefault(profile_id, [])
            while len(mine) >= defaults.EVENTS_MAX_PER_PROFILE:
                evicted.append(mine.pop(0))
            total = sum(len(v) for v in self._subs.values())
            if total - len(evicted) >= defaults.EVENTS_MAX_TOTAL:
                oldest = min(
                    (s for v in self._subs.values() for s in v), key=lambda s: s._serial, default=None
                )
                if oldest is not None:
                    self._subs[oldest.profile_id].remove(oldest)
                    evicted.append(oldest)
            sub._serial = self._next_serial()
            mine.append(sub)
            seq = self._seq.get(profile_id, self._base)
            if last_event_id is None:
                sub.position = seq
            else:
                if last_event_id > seq or last_event_id < self._floor.get(profile_id, self._base):
                    sub._offer(Frame(seq, Event("resync")))
                else:
                    for frame in self._rings.get(profile_id, ()):
                        if frame.id > last_event_id:
                            sub._offer(frame)
        for old in evicted:
            old._call(old._finish)
        return sub

    _serial_counter = 0

    def _next_serial(self) -> int:
        self._serial_counter += 1
        return self._serial_counter

    def _unregister(self, sub: Subscription) -> None:
        with self._lock:
            subs = self._subs.get(sub.profile_id)
            if subs and sub in subs:
                subs.remove(sub)
            if subs is not None and not subs:
                self._subs.pop(sub.profile_id, None)

    def stream_count(self, profile_id: str | None = None) -> int:
        with self._lock:
            if profile_id is not None:
                return len(self._subs.get(profile_id, ()))
            return sum(len(v) for v in self._subs.values())

    def close(self) -> None:
        with self._lock:
            self._closed = True
            subs = [s for v in self._subs.values() for s in v]
            self._subs.clear()
        for sub in subs:
            sub._call(sub._finish)
