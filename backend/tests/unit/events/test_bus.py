"""P4-6 EventBus (docs/plan/phase-4.md P4-6; Review focus 7)."""

from __future__ import annotations

import asyncio
import threading
import time

import pytest

from oneshelf.events.bus import EventBus
from oneshelf.events.types import Event
from oneshelf.settings import defaults

pytestmark = pytest.mark.anyio


def ev(n: int = 0) -> Event:
    return Event("notification", {"unread": n})


async def take(sub: object, n: int, timeout: float = 2.0) -> list:
    out = []

    async def run() -> None:
        async for frame in sub:  # type: ignore[attr-defined]
            out.append(frame)
            if len(out) >= n:
                return

    await asyncio.wait_for(run(), timeout)
    return out


async def test_publish_reaches_only_that_profile() -> None:
    bus = EventBus()
    a, b = bus.subscribe("a", None), bus.subscribe("b", None)
    bus.publish("a", ev(1))
    (fa,) = await take(a, 1)
    assert fa.event.data == {"unread": 1}
    bus.publish("b", ev(2))
    (fb,) = await take(b, 1)
    assert fb.event.data == {"unread": 2}
    bus.close()


async def test_replay_after_last_event_id() -> None:
    bus = EventBus(first_id=0)
    for i in range(1, 5):
        bus.publish("a", ev(i))
    sub = bus.subscribe("a", 2)
    frames = await take(sub, 2)
    assert [f.event.data["unread"] for f in frames] == [3, 4]
    assert [f.id for f in frames] == [3, 4]
    bus.publish("a", ev(5))
    (live,) = await take(sub, 1)
    assert live.id == 5
    bus.close()


async def test_too_old_last_event_id_gets_resync() -> None:
    bus = EventBus()
    for i in range(defaults.EVENTS_REPLAY_MAX + 5):
        bus.publish("a", ev(i))
    sub = bus.subscribe("a", 1)
    (first,) = await take(sub, 1)
    assert first.event.type == "resync"
    bus.close()


async def test_unknown_future_last_event_id_gets_resync() -> None:
    bus = EventBus()
    sub = bus.subscribe("a", 999)  # e.g. the server restarted
    (first,) = await take(sub, 1)
    assert first.event.type == "resync"
    bus.close()


async def test_slow_subscriber_gets_resync_and_never_blocks_publish() -> None:
    bus = EventBus()
    slow = bus.subscribe("a", None)
    fast = bus.subscribe("a", None)
    n = defaults.EVENTS_QUEUE_MAX + 20
    started = time.perf_counter()
    for i in range(n):
        bus.publish("a", ev(i))
        if i % 10 == 0:
            await asyncio.sleep(0)  # let the loop deliver, never reading `slow`
    assert time.perf_counter() - started < 1.0
    await asyncio.sleep(0.05)
    got = []
    while True:
        try:
            got.append(await asyncio.wait_for(slow.__anext__(), 0.05))
        except TimeoutError:
            break
    assert any(f.event.type == "resync" for f in got)
    assert len(got) <= defaults.EVENTS_QUEUE_MAX
    # the fast consumer is unaffected by the slow one
    bus.publish("a", ev(-1))
    seen = []
    while not seen or seen[-1].event.data.get("unread") != -1:
        seen.append(await asyncio.wait_for(fast.__anext__(), 1))
    bus.close()


async def test_publish_from_another_thread() -> None:
    bus = EventBus()
    sub = bus.subscribe("a", None)
    t = threading.Thread(target=lambda: bus.publish("a", ev(7)))
    t.start()
    t.join()
    (f,) = await take(sub, 1)
    assert f.event.data["unread"] == 7
    bus.close()


async def test_publish_cost_is_constant() -> None:
    """F-4: publishing to a profile costs the same whether other profiles have many streams or not."""

    def timed(bus: EventBus) -> float:
        t0 = time.perf_counter()
        for i in range(2000):
            bus.publish("a", ev(i))
        return time.perf_counter() - t0

    quiet = EventBus()
    quiet.subscribe("a", None)
    base = timed(quiet)
    busy = EventBus()
    busy.subscribe("a", None)
    for p in range(40):
        busy.subscribe(f"other{p}", None)
    loaded = timed(busy)
    assert loaded < max(base * 3, 0.05)
    quiet.close()
    busy.close()


async def test_per_profile_limit_closes_oldest() -> None:
    bus = EventBus()
    subs = [bus.subscribe("a", None) for _ in range(defaults.EVENTS_MAX_PER_PROFILE + 1)]
    with pytest.raises(StopAsyncIteration):
        await asyncio.wait_for(subs[0].__anext__(), 1)
    bus.publish("a", ev(1))
    (f,) = await take(subs[-1], 1)
    assert f.event.type == "notification"
    bus.close()


async def test_total_limit_closes_oldest() -> None:
    bus = EventBus()
    first = bus.subscribe("p0", None)
    for i in range(1, defaults.EVENTS_MAX_TOTAL):
        bus.subscribe(f"p{i}", None)
    bus.subscribe("extra", None)
    with pytest.raises(StopAsyncIteration):
        await asyncio.wait_for(first.__anext__(), 1)
    bus.close()


async def test_close_ends_streams() -> None:
    bus = EventBus()
    sub = bus.subscribe("a", None)
    bus.close()
    with pytest.raises(StopAsyncIteration):
        await asyncio.wait_for(sub.__anext__(), 1)
    late = bus.subscribe("a", None)
    with pytest.raises(StopAsyncIteration):
        await asyncio.wait_for(late.__anext__(), 1)
    bus.publish("a", ev(1))  # never raises after close


async def test_subscription_close_unregisters() -> None:
    bus = EventBus()
    sub = bus.subscribe("a", None)
    sub.close()
    assert bus.stream_count("a") == 0
    bus.close()


async def test_an_id_from_before_a_restart_gets_resync() -> None:
    old = EventBus()
    for i in range(3):
        old.publish("a", ev(i))
    (*_, last) = await take(old.subscribe("a", old_first(old)), 3)
    old.close()
    await asyncio.sleep(0.01)
    bus = EventBus()  # the server restarted, and more was published than the old stream had seen
    for i in range(5):
        bus.publish("a", ev(i))
    (first,) = await take(bus.subscribe("a", last.id), 1)
    assert first.event.type == "resync"
    bus.close()


def old_first(bus: EventBus) -> int:
    return bus._rings["a"][0].id - 1  # noqa: SLF001
