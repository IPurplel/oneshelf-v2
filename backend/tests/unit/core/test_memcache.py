import threading
import time

from oneshelf.core.memcache import MemCache


def test_byte_cap_respected_after_many_puts() -> None:
    m = MemCache(1000, max_item_bytes=500)
    for i in range(200):
        m.put("pages", f"k{i}", b"x" * 100, "image/png")
        assert m.stats().total.bytes <= 1000
    assert m.stats().total.items == 10


def test_lru_order_get_protects_entry() -> None:
    m = MemCache(300, max_item_bytes=300)
    for k in "abc":
        m.put("n", k, b"x" * 100, "t")
    assert m.get("n", "a") is not None  # a is now most recent
    m.put("n", "d", b"x" * 100, "t")  # evicts b (least recent)
    assert m.get("n", "b") is None
    assert m.get("n", "a") is not None
    assert m.get("n", "c") is not None


def test_item_over_max_not_admitted() -> None:
    m = MemCache(10_000, max_item_bytes=100)
    m.put("n", "big", b"x" * 101, "t")
    assert m.get("n", "big") is None
    m.put("n", "ok", b"x" * 100, "t")
    assert m.get("n", "ok") is not None


def test_replace_updates_accounting() -> None:
    m = MemCache(1000, max_item_bytes=1000)
    m.put("n", "k", b"x" * 400, "t")
    m.put("n", "k", b"y" * 100, "t")
    st = m.stats()
    assert st.total.bytes == 100 and st.total.items == 1
    e = m.get("n", "k")
    assert e is not None and e.data == b"y" * 100


def test_zero_bytes_always_misses() -> None:
    m = MemCache(0)
    m.put("n", "k", b"x", "t")
    assert m.get("n", "k") is None
    assert m.stats().total.bytes == 0


def test_per_namespace_stats_and_discard() -> None:
    m = MemCache(10_000, max_item_bytes=1000)
    m.put("a", "k", b"1234", "t")
    m.put("b", "k", b"12", "t")
    assert m.get("a", "k") is not None
    assert m.get("a", "nope") is None
    st = m.stats()
    assert st.per_ns["a"].hits == 1 and st.per_ns["a"].misses == 1
    assert st.per_ns["a"].bytes == 4 and st.per_ns["b"].bytes == 2
    assert st.total.bytes == 6
    m.discard("a", "k")
    assert m.get("a", "k") is None
    assert m.stats().total.bytes == 2
    assert m.get("b", "k") is not None  # same key, other namespace untouched


def test_eviction_counted() -> None:
    m = MemCache(200, max_item_bytes=200)
    for i in range(5):
        m.put("n", str(i), b"x" * 100, "t")
    assert m.stats().total.evictions == 3


def test_thread_safety_totals_consistent() -> None:
    m = MemCache(50_000, max_item_bytes=1000)

    def work(seed: int) -> None:
        for i in range(1000):
            k = str((seed * 7 + i) % 97)
            op = i % 4
            if op == 0:
                m.put("n", k, b"x" * (50 + i % 50), "t")
            elif op == 1:
                m.get("n", k)
            elif op == 2:
                m.discard("n", k)
            else:
                m.put("m", k, b"y" * 30, "t")

    threads = [threading.Thread(target=work, args=(s,)) for s in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    st = m.stats()
    assert st.total.bytes <= 50_000
    assert st.total.bytes == sum(v.bytes for v in st.per_ns.values())
    assert st.total.items == sum(v.items for v in st.per_ns.values())


def test_get_is_fast() -> None:
    m = MemCache(10_000_000, max_item_bytes=1_000_000)
    for i in range(1000):
        m.put("n", str(i), b"x" * 100, "t")
    samples = []
    for i in range(2000):
        t0 = time.perf_counter()
        m.get("n", str(i % 1000))
        samples.append(time.perf_counter() - t0)
    samples.sort()
    assert samples[len(samples) // 2] < 50e-6
