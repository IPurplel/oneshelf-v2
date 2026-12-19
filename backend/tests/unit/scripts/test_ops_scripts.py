"""Pure logic of backend/scripts/{_common,bench_open,soak_rss,smoke}.py (the scripts themselves need a server)."""

from __future__ import annotations

import re
import sys
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parents[3] / "scripts"
sys.path.insert(0, str(SCRIPTS))

import _common  # noqa: E402
import bench_open  # noqa: E402
import smoke  # noqa: E402
import soak_rss  # noqa: E402

from oneshelf.settings import defaults  # noqa: E402


def test_median_of_even_and_odd_counts() -> None:
    assert _common.median([3.0, 1.0, 2.0]) == 2.0
    assert _common.median([4.0, 1.0, 2.0, 3.0]) == 2.5


def test_percentile_uses_nearest_rank() -> None:
    assert _common.percentile([float(i) for i in range(1, 101)], 95) == 95.0
    assert _common.percentile([5.0], 95) == 5.0


def test_random_pin_is_digits_of_valid_length_and_not_fixed() -> None:
    pins = {_common.random_pin() for _ in range(20)}
    assert len(pins) > 1
    assert all(re.fullmatch(r"\d{4,8}", p) for p in pins)


def test_cold_verdict_fails_when_median_is_over_target() -> None:
    v = bench_open.verdict([1.0, 3.0, 3.0], target_s=2.0)
    assert not v.ok and "median" in v.reasons[0]


def test_cold_verdict_fails_when_one_run_is_over_target_even_if_median_passes() -> None:
    v = bench_open.verdict([0.5, 0.6, 2.4], target_s=2.0)
    assert not v.ok and any("run 3" in r for r in v.reasons)


def test_cold_verdict_passes_when_every_run_is_within_target() -> None:
    assert bench_open.verdict([1.0, 1.5, 1.9], target_s=2.0).ok


def test_source_median_only_target_for_3asq_ignores_single_slow_run() -> None:
    v = bench_open.verdict([1.0, 1.2, 3.0], target_s=2.5, per_run=False)
    assert v.ok


def test_cached_verdict_requires_the_expected_cache_tier() -> None:
    v = bench_open.cached_verdict([(0.05, "ram"), (0.06, "disk")], target_ms=150, tier="ram")
    assert not v.ok and any("disk" in r for r in v.reasons)
    assert bench_open.cached_verdict([(0.05, "ram"), (0.06, "ram")], target_ms=150, tier="ram").ok


def test_targets_come_from_defaults_not_literals() -> None:
    assert bench_open.TARGETS["mangadex"] == defaults.TARGET_FIRST_PAGE_COLD_S
    assert bench_open.TARGETS["3asq"] == defaults.TARGET_FIRST_PAGE_COLD_3ASQ_S


def test_parse_rss_reads_vmrss_in_bytes() -> None:
    status = "Name:\tpython\nVmPeak:\t  999 kB\nVmRSS:\t  2048 kB\nThreads:\t4\n"
    assert soak_rss.parse_rss_bytes(status) == 2048 * 1024


def test_parse_rss_rejects_text_without_vmrss() -> None:
    with pytest.raises(ValueError):
        soak_rss.parse_rss_bytes("Name:\tpython\n")


def test_rss_verdict_passes_when_levelled_below_cap() -> None:
    mib = 2**20
    samples = [100 * mib, 900 * mib, 1500 * mib, 1510 * mib, 1512 * mib, 1512 * mib]
    assert soak_rss.rss_verdict(samples, cap_bytes=2 * 2**30).ok


def test_rss_verdict_fails_above_cap_plus_one_gib() -> None:
    gib = 2**30
    assert not soak_rss.rss_verdict([gib, 2 * gib, 3 * gib + 1], cap_bytes=2 * gib).ok


def test_rss_verdict_fails_when_still_growing_in_the_last_third() -> None:
    mib = 2**20
    samples = [100 * mib * i for i in range(1, 10)]  # grows steadily, still under cap + 1 GiB
    v = soak_rss.rss_verdict(samples, cap_bytes=2**40)
    assert not v.ok and "level" in v.reasons[0]


def test_smoke_refuses_a_non_empty_database() -> None:
    with pytest.raises(smoke.SmokeError, match="empty"):
        smoke.require_empty({"setup_required": False, "profile": None})


def test_smoke_accepts_an_empty_database() -> None:
    smoke.require_empty({"setup_required": True, "profile": None})
