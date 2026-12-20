"""Sort keys place bookmarks and highlights by position in the unit (plan 4.3 E91/E92)."""

from __future__ import annotations

import pytest

from oneshelf.api.schemas import EpubLocator, EpubTextAnchor, PageRegionAnchor, PagesLocator
from oneshelf.organise import annotations


def test_bookmark_sort_key_orders_by_position() -> None:
    p = [
        annotations.bookmark_sort_key(PagesLocator(type="pages", page_index=i, page_count=10))
        for i in (0, 3, 9)
    ]
    assert p == sorted(p) and p[0] == 0.0 and p[1] == pytest.approx(0.3)
    e = [
        annotations.bookmark_sort_key(EpubLocator(type="epub", spine_index=s, progression=g, spine_count=4))
        for s, g in ((0, 0.0), (0, 0.5), (1, 0.0), (3, 1.0))
    ]
    assert e == sorted(e) and e[1] == pytest.approx(0.125) and e[3] == 1.0


def _epub(spine: int, start: int) -> EpubTextAnchor:
    return EpubTextAnchor(
        type="epub_text",
        spine_index=spine,
        spine_count=4,
        start=start,
        end=start + 5,
        exact="hello",
        sanitizer_version=1,
    )


def test_highlight_sort_key_for_both_anchor_types() -> None:
    a = annotations.highlight_sort_key(_epub(1, 0))
    b = annotations.highlight_sort_key(_epub(1, 500_000))
    c = annotations.highlight_sort_key(_epub(1, 5_000_000))  # clamped at 1e6
    d = annotations.highlight_sort_key(_epub(2, 0))
    assert a == pytest.approx(0.25) and a < b < c < d
    assert c == pytest.approx((1 + 0.999) / 4)
    r1 = annotations.highlight_sort_key(
        PageRegionAnchor(type="page_region", page_index=2, page_count=10, x=0, y=0.5, w=0.2, h=0.1)
    )
    r2 = annotations.highlight_sort_key(
        PageRegionAnchor(type="page_region", page_index=3, page_count=10, x=0, y=0, w=0.2, h=0.1)
    )
    assert r1 == pytest.approx((2 + 0.4995) / 10) and r1 < r2
