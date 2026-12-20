"""Governor.better_waiting: should a preemptible BACKGROUND download give up its slot? (plan 4.4)"""

from __future__ import annotations

import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager

import httpx

from oneshelf.sources.base import HostClass, Priority, Ticket
from oneshelf.sources.governor import Governor

U = httpx.URL
URL = U("https://a.test/file")


def gov(**kw: object) -> Governor:
    cls = HostClass("files", ("a.test",), rate_per_s=1000.0, burst=1000, concurrency=1, **kw)  # type: ignore[arg-type]
    other = HostClass("api", ("b.test",), rate_per_s=1000.0, burst=1000, concurrency=1)
    return Governor((cls, other))


@contextmanager
def waiter(g: Governor, url: httpx.URL, prio: Priority) -> Iterator[None]:
    """A thread that blocks in ``g.slot`` for ``url``; it is waiting by the time the body runs."""
    done = threading.Event()

    def run() -> None:
        with g.slot(url, Ticket(prio)):
            done.set()

    t = threading.Thread(target=run, daemon=True)
    t.start()
    deadline = time.monotonic() + 2
    while not any(s.waiters for s in g.snapshot().values()) and time.monotonic() < deadline:
        time.sleep(0.005)
    try:
        yield
    finally:
        t.join(0)  # released by the caller leaving its own slot; the daemon thread ends on its own


def test_false_without_waiters() -> None:
    g = gov()
    t = Ticket(Priority.BACKGROUND, preemptible=True)
    with g.slot(URL, t):
        assert g.better_waiting(URL, t) is False


def test_true_for_a_view_waiter_blocked_on_the_slot() -> None:
    g = gov()
    t = Ticket(Priority.BACKGROUND, preemptible=True)
    with g.slot(URL, t), waiter(g, URL, Priority.VIEW):
        assert g.better_waiting(URL, t) is True


def test_false_for_a_waiter_that_is_not_better() -> None:
    g = gov()
    t = Ticket(Priority.BACKGROUND, preemptible=True)
    with g.slot(URL, t), waiter(g, URL, Priority.BACKGROUND):
        assert g.better_waiting(URL, t) is False


def test_false_for_a_better_waiter_on_another_bucket() -> None:
    g = gov()
    t = Ticket(Priority.BACKGROUND, preemptible=True)
    blocker = Ticket(Priority.VIEW)
    with (
        g.slot(URL, t),
        g.slot(U("https://b.test/x"), blocker),
        waiter(g, U("https://b.test/y"), Priority.VIEW),
    ):
        assert g.better_waiting(URL, t) is False  # it waits for b.test, which yielding on a.test cannot free


def test_false_for_a_better_waiter_that_waits_only_for_tokens() -> None:
    cls = HostClass("files", ("a.test",), rate_per_s=0.2, burst=1, concurrency=3)
    g = Governor((cls,))
    t = Ticket(Priority.BACKGROUND, preemptible=True)
    with g.slot(URL, t), waiter(g, URL, Priority.VIEW):  # the only token is ours; slots are free
        assert g.better_waiting(URL, t) is False


def test_a_url_no_class_governs_never_yields() -> None:
    g = gov()
    t = Ticket(Priority.BACKGROUND, preemptible=True)
    assert g.better_waiting(U("https://unknown.test/x"), t) is False


def test_only_background_tickets_may_be_preemptible() -> None:
    import pytest

    with pytest.raises(AssertionError):
        Ticket(Priority.VIEW, preemptible=True)
    assert Ticket(Priority.BACKGROUND).preemptible is False
    assert Ticket(Priority.BACKGROUND, preemptible=True).preemptible is True
    t = Ticket(Priority.BACKGROUND, preemptible=True)
    t.raise_to(Priority.VIEW)  # a preemptible ticket that gets raised stops being preemptible
    assert t.preemptible is False
