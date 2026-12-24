import threading
import time

import httpx
import pytest

from oneshelf.settings import defaults
from oneshelf.sources.base import HostClass, Priority, SourceError, Ticket
from oneshelf.sources.governor import Governor, check_caps


class FakeTime:
    """Deterministic clock: sleeping just advances it."""

    def __init__(self) -> None:
        self.t = 1000.0
        self.slept: list[float] = []

    def clock(self) -> float:
        return self.t

    def sleep(self, dt: float) -> None:
        self.slept.append(dt)
        self.t += dt


def gov(*classes: HostClass, ft: FakeTime | None = None) -> tuple[Governor, FakeTime]:
    ft = ft or FakeTime()
    return Governor(classes, clock=ft.clock, sleep=ft.sleep), ft


U = httpx.URL


def test_token_bucket_timing_per_class() -> None:
    g, ft = gov(HostClass("api", ("a.test",), rate_per_s=2.0, burst=2, concurrency=10))
    t0 = ft.t
    for _ in range(2):  # the burst
        with g.slot(U("https://a.test/x"), Ticket(Priority.INTERACTIVE)):
            pass
    assert ft.t == t0
    with g.slot(U("https://a.test/x"), Ticket(Priority.INTERACTIVE)):
        pass
    assert ft.t - t0 == pytest.approx(0.5, abs=0.01)  # 1 token / 2 per s
    with g.slot(U("https://a.test/x"), Ticket(Priority.INTERACTIVE)):
        pass
    assert ft.t - t0 == pytest.approx(1.0, abs=0.01)


def test_request_charged_to_two_classes_consumes_from_both() -> None:
    api = HostClass("api", ("m.test",), rate_per_s=100.0, burst=100, concurrency=5)
    athome = HostClass(
        "athome", ("m.test",), path_prefix="/at-home/server/", rate_per_s=1.0, burst=1, concurrency=1
    )
    g, ft = gov(api, athome)
    url = U("https://m.test/at-home/server/abc")
    assert g.classes_for(url) == ["api", "athome"]
    assert g.classes_for(U("https://m.test/manga")) == ["api"]
    with g.slot(url, Ticket(Priority.VIEW)):
        snap = g.snapshot()
        assert snap["api"].in_use == 1 and snap["athome"].in_use == 1
        assert snap["api"].tokens == pytest.approx(99.0) and snap["athome"].tokens == pytest.approx(0.0)
    t0 = ft.t
    with g.slot(url, Ticket(Priority.VIEW)):  # athome (1/s) is the bottleneck
        pass
    assert ft.t - t0 == pytest.approx(1.0, abs=0.01)
    assert g.snapshot()["api"].in_use == 0


def test_exclude_prefixes_split_one_host_into_two_budgets() -> None:
    site = HostClass(
        "site", ("3asq.online",), exclude_prefixes=("/wp-content/uploads/",), rate_per_s=1.0, burst=1
    )
    uploads = HostClass(
        "uploads", ("3asq.online",), path_prefix="/wp-content/uploads/", rate_per_s=2.0, burst=4
    )
    g, _ = gov(site, uploads)
    assert g.classes_for(U("https://3asq.online/wp-content/uploads/2024/a.jpg")) == ["uploads"]
    assert g.classes_for(U("https://3asq.online/manga/x/")) == ["site"]
    assert g.classes_for(U("https://3asq.online/")) == ["site"]
    assert g.classes_for(U("https://other.test/manga/x/")) == []


def test_wildcard_host_matches_subdomain_not_apex() -> None:
    g, _ = gov(HostClass("nodes", ("*.mangadex.network",), per_host=True))
    assert g.classes_for(U("https://x.abc.mangadex.network/data/1")) == ["nodes"]
    assert g.classes_for(U("https://mangadex.network/")) == []


def test_clamp_rate_limits_class_and_never_raises_budget() -> None:
    g, ft = gov(HostClass("site", ("s.test",), rate_per_s=5.0, burst=5, concurrency=5))
    g.clamp_rate("s.test", 10.0)
    t0 = ft.t
    with g.slot(U("https://s.test/a"), Ticket(Priority.VIEW)):
        pass
    assert ft.t == t0  # the first request goes through
    with g.slot(U("https://s.test/a"), Ticket(Priority.VIEW)):
        pass
    assert ft.t - t0 == pytest.approx(10.0, abs=0.05)
    g.clamp_rate("s.test", 0)  # cleared: declared budget restored
    g2, ft2 = gov(HostClass("site", ("s.test",), rate_per_s=5.0, burst=5, concurrency=5))
    g2.clamp_rate("s.test", 0.01)  # a Crawl-delay far faster than declared must not raise the budget
    t1 = ft2.t
    for _ in range(3):
        with g2.slot(U("https://s.test/a"), Ticket(Priority.VIEW)):
            pass
    assert ft2.t - t1 == pytest.approx(0.4, abs=0.05)  # still the declared 5/s, burst 1 (2 waits of 0.2)


def test_clamp_cleared_restores_declared_budget() -> None:
    g, ft = gov(HostClass("site", ("s.test",), rate_per_s=5.0, burst=5, concurrency=5))
    g.clamp_rate("s.test", 10.0)
    g.clamp_rate("s.test", 0)
    t0 = ft.t
    for _ in range(3):
        with g.slot(U("https://s.test/a"), Ticket(Priority.VIEW)):
            pass
    assert ft.t - t0 < 0.5  # tokens refill from the restored rate; no 10 s waits


def test_per_host_buckets_are_independent() -> None:
    g, ft = gov(
        HostClass("nodes", ("*.mangadex.network",), rate_per_s=1.0, burst=1, concurrency=1, per_host=True)
    )
    t0 = ft.t
    with (
        g.slot(U("https://a.mangadex.network/x"), Ticket(Priority.VIEW)),
        g.slot(U("https://b.mangadex.network/x"), Ticket(Priority.VIEW)),  # other node: own slot + token
    ):
        pass
    assert ft.t == t0
    snap = g.snapshot()
    assert "nodes@a.mangadex.network" in snap and "nodes@b.mangadex.network" in snap


def wait_for(cond, timeout: float = 5.0) -> None:  # type: ignore[no-untyped-def]
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if cond():
            return
        time.sleep(0.002)
    raise AssertionError("condition not reached")


def waiting(g: Governor, cls: str = "c") -> int:
    return sum(g.snapshot()[cls].waiters.values())


FAST = HostClass("c", ("h.test",), rate_per_s=100000.0, burst=1000, concurrency=1)
URL = U("https://h.test/x")


def test_waiters_served_in_priority_order() -> None:
    g = Governor([FAST])
    order: list[str] = []
    threads = []
    with g.slot(URL, Ticket(Priority.VIEW)):
        for i, (name, prio) in enumerate(
            [("prefetch", Priority.PREFETCH), ("ahead", Priority.AHEAD), ("view", Priority.VIEW)]
        ):

            def run(n: str = name, p: Priority = prio) -> None:
                with g.slot(URL, Ticket(p)):
                    order.append(n)

            t = threading.Thread(target=run)
            t.start()
            threads.append(t)
            wait_for(lambda i=i: waiting(g) == i + 1)  # type: ignore[misc]
    for t in threads:
        t.join(5)
    assert order == ["view", "ahead", "prefetch"]


def test_same_priority_is_fifo() -> None:
    g = Governor([FAST])
    order: list[int] = []
    threads = []
    with g.slot(URL, Ticket(Priority.VIEW)):
        for i in range(4):

            def run(n: int = i) -> None:
                with g.slot(URL, Ticket(Priority.NEAR)):
                    order.append(n)

            t = threading.Thread(target=run)
            t.start()
            threads.append(t)
            wait_for(lambda i=i: waiting(g) == i + 1)  # type: ignore[misc]
    for t in threads:
        t.join(5)
    assert order == [0, 1, 2, 3]


def test_ticket_raise_resorts_a_waiting_ticket_ahead_of_older_waiters() -> None:
    g = Governor([FAST])
    order: list[str] = []
    slow = Ticket(Priority.BACKGROUND)
    threads = []
    with g.slot(URL, Ticket(Priority.VIEW)):
        for name, tk in [("old", slow), ("newer", Ticket(Priority.PREFETCH))]:

            def run(n: str = name, t: Ticket = tk) -> None:
                with g.slot(URL, t):
                    order.append(n)

            th = threading.Thread(target=run)
            th.start()
            threads.append(th)
            wait_for(lambda: waiting(g) == len(threads))
        slow.raise_to(Priority.VIEW)
    for t in threads:
        t.join(5)
    assert order == ["old", "newer"]
    slow.raise_to(Priority.BACKGROUND)  # never lowered
    assert slow.priority == Priority.VIEW


def test_low_priority_never_takes_last_slot_view_is_granted_immediately() -> None:
    g = Governor([HostClass("c", ("h.test",), rate_per_s=100000.0, burst=1000, concurrency=3)])
    holders = [g.slot(URL, Ticket(Priority.VIEW)) for _ in range(2)]
    for h in holders:
        h.__enter__()
    done: list[int] = []
    threads = []
    for i in range(30):
        t = threading.Thread(
            target=lambda i=i: (g.slot(URL, Ticket(Priority.PREFETCH)).__enter__(), done.append(i))
        )  # type: ignore[misc]
        t.daemon = True
        t.start()
        threads.append(t)
    wait_for(lambda: waiting(g) == 30)
    time.sleep(0.05)
    assert done == []  # 2 of 3 busy: the last slot is reserved
    t0 = time.monotonic()
    with g.slot(URL, Ticket(Priority.VIEW)):  # granted at once, not behind the 30 waiters
        assert time.monotonic() - t0 < 0.2
    for h in holders:
        h.__exit__(None, None, None)


def test_low_priority_never_takes_last_token() -> None:
    g, ft = gov(HostClass("c", ("h.test",), rate_per_s=1.0, burst=3, concurrency=10))
    t0 = ft.t
    for _ in range(2):  # AHEAD may use tokens while more than one remains (3 -> 1)
        with g.slot(URL, Ticket(Priority.AHEAD)):
            pass
    assert ft.t == t0
    with g.slot(URL, Ticket(Priority.VIEW)):  # the last token is for VIEW/NEAR/INTERACTIVE
        pass
    assert ft.t == t0
    with g.slot(URL, Ticket(Priority.AHEAD)):  # 0 tokens: needs 2 before it may take one
        pass
    assert ft.t - t0 == pytest.approx(2.0, abs=0.05)


def test_cool_down_honours_seconds_only_for_matched_classes() -> None:
    g, ft = gov(
        HostClass("a", ("a.test",), rate_per_s=1000.0, burst=10, concurrency=5),
        HostClass("b", ("b.test",), rate_per_s=1000.0, burst=10, concurrency=5),
    )
    g.cool_down(U("https://a.test/x"), 5.0)
    t0 = ft.t
    with g.slot(U("https://b.test/x"), Ticket(Priority.VIEW)):
        pass
    assert ft.t == t0
    with g.slot(U("https://a.test/x"), Ticket(Priority.VIEW)):
        pass
    assert ft.t - t0 == pytest.approx(5.0, abs=0.05)


def test_max_wait_raises_rate_limited_with_retry_after() -> None:
    g, ft = gov(HostClass("c", ("h.test",), rate_per_s=0.001, burst=1, concurrency=1))
    with g.slot(URL, Ticket(Priority.INTERACTIVE)):
        pass
    t0 = ft.t
    with pytest.raises(SourceError) as e, g.slot(URL, Ticket(Priority.INTERACTIVE)):
        pass
    assert e.value.code == "rate_limited"
    assert e.value.retry_after is not None and e.value.retry_after >= 1
    assert ft.t - t0 == pytest.approx(defaults.GOVERNOR_MAX_WAIT_S[Priority.INTERACTIVE], abs=0.5)
    assert g.snapshot()["c"].in_use == 0 and waiting(g) == 0  # nothing leaked


def test_min_priority_rejects_more_urgent_tickets() -> None:
    g, _ = gov(HostClass("report", ("r.test",), min_priority=Priority.BACKGROUND))
    with pytest.raises(AssertionError), g.slot(U("https://r.test/x"), Ticket(Priority.VIEW)):
        pass
    with g.slot(U("https://r.test/x"), Ticket(Priority.BACKGROUND)):
        pass


def test_url_matching_no_class_is_unrestricted() -> None:
    g, ft = gov(HostClass("a", ("a.test",)))
    with g.slot(U("https://nothing.test/x"), Ticket(Priority.VIEW)):
        pass
    assert ft.t == 1000.0


def test_check_caps_rejects_budget_above_defaults() -> None:
    ok = [
        HostClass(
            n,
            ("api.mangadex.org",),
            rate_per_s=float(c["rate_per_s"]),
            burst=int(c["burst"]),  # type: ignore[arg-type]
            concurrency=int(c["concurrency"]),
        )
        for n, c in defaults.MANGADEX_CLASSES.items()
        if n == "api"
    ]  # type: ignore[arg-type]
    check_caps("mangadex", ok)
    with pytest.raises(ValueError, match="rate"):
        check_caps(
            "mangadex", [HostClass("api", ("api.mangadex.org",), rate_per_s=10.0, burst=4, concurrency=3)]
        )
    with pytest.raises(ValueError, match="concurrency"):
        check_caps(
            "mangadex", [HostClass("api", ("api.mangadex.org",), rate_per_s=4.0, burst=4, concurrency=9)]
        )
    with pytest.raises(ValueError, match="burst"):
        check_caps(
            "mangadex", [HostClass("api", ("api.mangadex.org",), rate_per_s=4.0, burst=40, concurrency=3)]
        )
    check_caps("mangadex", [HostClass("api", ("api.mangadex.org",), rate_per_s=1.0, burst=1, concurrency=1)])
    with pytest.raises(ValueError, match="unknown"):
        check_caps("mangadex", [HostClass("nope", ("x",))])


def test_gutenberg_background_download_leaves_a_slot_for_a_book_open() -> None:
    """Review S4: the weekly catalogue download (BACKGROUND) must not hold the only slot of the class."""
    spec = defaults.GUTENBERG_CLASSES["gutenberg"]
    g, ft = gov(HostClass("gutenberg", ("www.gutenberg.org",), **spec))  # type: ignore[arg-type]
    url = U("https://www.gutenberg.org/cache/epub/feeds/pg_catalog.csv.gz")
    with g.slot(url, Ticket(Priority.BACKGROUND)):  # the download holds its slot for the whole transfer
        before = ft.t
        with g.slot(U("https://www.gutenberg.org/ebooks/84.opds"), Ticket(Priority.INTERACTIVE)):
            pass
    assert ft.t - before < 5  # no wait for the download to finish (the fake clock only moves on sleeps)


def test_opening_a_book_goes_before_the_covers_queued_by_the_search() -> None:
    """Home server 2026-12-24: a work waited 12.6 s behind three covers, at Gutenberg's one request per 2 s."""
    g = Governor([FAST])
    order: list[str] = []
    asked = [
        ("next chapter", Ticket(Priority.AHEAD)),
        ("cover 1", Ticket(Priority.INTERACTIVE, after_peers=True)),
        ("cover 2", Ticket(Priority.INTERACTIVE, after_peers=True)),
        ("work", Ticket(Priority.INTERACTIVE)),
    ]
    threads = []
    with g.slot(URL, Ticket(Priority.VIEW)):
        for name, tk in asked:

            def run(n: str = name, t: Ticket = tk) -> None:
                with g.slot(URL, t):
                    order.append(n)

            th = threading.Thread(target=run)
            th.start()
            threads.append(th)
            wait_for(lambda: waiting(g) == len(threads))
    for t in threads:
        t.join(5)
    assert order == ["work", "cover 1", "cover 2", "next chapter"]
