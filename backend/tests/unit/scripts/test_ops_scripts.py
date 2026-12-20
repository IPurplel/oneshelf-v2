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


# ---- phase 2 (P2-8): new --source values ----------------------------------------------------------
NEW_SOURCES = ("webtoon", "tapas", "safahat", "arxiv", "standardebooks")


@pytest.mark.parametrize("source", NEW_SOURCES)
def test_phase2_sources_have_a_target_and_a_query_or_an_url_mode(source: str) -> None:
    assert source in bench_open.TARGETS
    assert source in bench_open.DEFAULT_QUERY or source in bench_open.URL_ONLY


def test_comic_sources_use_the_s1b_target_and_only_at_read() -> None:
    for s in ("webtoon", "tapas"):
        assert bench_open.TARGETS[s] == defaults.TARGET_FIRST_PAGE_COLD_WEBCOMIC_S
        assert s in bench_open.URL_ONLY and s in bench_open.NEEDS_READ_ACCESS


def test_book_file_sources_use_the_s8_overhead_target() -> None:
    for s in ("safahat", "standardebooks"):
        assert bench_open.TARGETS[s] == defaults.TARGET_BOOK_FILE_OVERHEAD_S
        assert s in bench_open.EPUB_SOURCES


def test_arxiv_is_a_pdf_source_median_only_with_the_pdf_overhead_target() -> None:
    assert bench_open.TARGETS["arxiv"] == defaults.TARGET_PDF_RENDER_OVERHEAD_S
    assert "arxiv" in bench_open.MEDIAN_ONLY and "arxiv" not in bench_open.EPUB_SOURCES


def test_epub_overhead_is_what_remains_after_the_download() -> None:
    o = bench_open.EpubOpened("u", "t", download_s=4.0, parse_s=0.3, spine_s=0.2, cache="ram", timing="")
    assert o.overhead_s == pytest.approx(0.5)
    assert o.total_s == pytest.approx(4.5)


def test_epub_verdict_ignores_a_slow_download_but_not_slow_overhead() -> None:
    fast = bench_open.EpubOpened("u", "t", 30.0, 0.4, 0.2, "miss", "")
    slow = bench_open.EpubOpened("u", "t", 1.0, 1.5, 0.2, "miss", "")
    assert bench_open.epub_verdict([fast, fast], target_s=1.0).ok
    v = bench_open.epub_verdict([fast, slow], target_s=1.0)
    assert not v.ok and any("run 2" in r for r in v.reasons)


def test_read_access_gate_refuses_link_and_catalog_only() -> None:
    assert bench_open.access_problem("tapas", {"settings": {"access": "link"}}) is not None
    assert bench_open.access_problem("webtoon", {"settings": {"access": "catalog"}}) is not None
    assert bench_open.access_problem("tapas", {"settings": {"access": "read"}}) is None
    assert bench_open.access_problem("safahat", {"settings": {}}) is None


def test_book_download_is_taken_from_the_preparing_progress() -> None:
    polls = [(0.0, 10, 100), (0.2, 100, 100), (0.4, 100, 100)]
    assert bench_open.download_done_at(polls) == pytest.approx(0.2)
    assert bench_open.download_done_at([(0.0, 5, None)]) is None


def test_local_verdict_ram_needs_every_run_fast_and_local() -> None:
    ok = bench_open.local_verdict(
        [(0.05, "ram"), (0.1, "local")], target_ms=150, tiers=bench_open.LOCAL_TIERS_RAM, p95=False
    )
    assert ok.ok
    v = bench_open.local_verdict(
        [(0.05, "ram"), (0.2, "ram"), (0.05, "disk")],
        target_ms=150,
        tiers=bench_open.LOCAL_TIERS_RAM,
        p95=False,
    )
    assert not v.ok and any("run 2" in r for r in v.reasons) and any("'disk'" in r for r in v.reasons)


def test_local_verdict_disk_uses_p95_and_refuses_ram_hits() -> None:
    runs = [(0.1, "local")] * 19 + [(0.9, "local")]  # one slow run in 20 is the 95th percentile's edge
    assert bench_open.local_verdict(runs, target_ms=400, tiers=bench_open.LOCAL_TIERS_DISK, p95=True).ok
    slow = [(0.1, "local")] * 10 + [(0.9, "local")] * 2
    assert not bench_open.local_verdict(slow, target_ms=400, tiers=bench_open.LOCAL_TIERS_DISK, p95=True).ok
    ram = bench_open.local_verdict(
        [(0.01, "ram")], target_ms=400, tiers=bench_open.LOCAL_TIERS_DISK, p95=True
    )
    assert not ram.ok  # a cold-RAM run must come from the file, not RAM


def test_overlap_verdict_needs_the_side_load_to_run_during_most_opens() -> None:
    assert bench_open.overlap_verdict([True, True, False], what="the download").ok
    v = bench_open.overlap_verdict([True, False, False, False], what="the backup")
    assert not v.ok and "backup" in v.reasons[0]
    assert not bench_open.overlap_verdict([], what="the download").ok


def test_the_phase3_targets_are_the_plan_numbers() -> None:
    assert (defaults.TARGET_LOCAL_RAM_OPEN_MS, defaults.TARGET_LOCAL_DISK_OPEN_MS) == (150, 400)
    assert defaults.TARGET_LOCAL_EPUB_FIRST_OPEN_MS == 1000
