"""Home-server-only WEBTOON checks (P2-1 step 0 / V-1). Skipped unless ONESHELF_LIVE=1 and ``-m live``.

Run on the home server, from backend/:

    ONESHELF_LIVE=1 ONESHELF_LIVE_REPORT=/tmp/webtoon-live.json uv run pytest -m live tests/live/test_live_webtoon.py -s

Uses the project's own SourceHttp (honest UA, robots gate, governor). Results go into docs/source-ledger/webtoon.md.
No image is fetched: reading inside OneShelf is not built (O-11).
"""

from __future__ import annotations

import json
import os
import time
from collections.abc import Callable
from typing import Any

import pytest

from oneshelf.sources.base import Priority, SourceError, Ticket

pytestmark = [
    pytest.mark.live,
    pytest.mark.skipif(os.environ.get("ONESHELF_LIVE") != "1", reason="live tests need ONESHELF_LIVE=1"),
]

REPORT: dict[str, Any] = {}
SERIES = "https://www.webtoons.com/en/fantasy/tower-of-god/list?title_no=95"


def _record(key: str, value: Any) -> None:
    REPORT[key] = value
    print(f"[live] {key}: {value}")  # noqa: T201
    path = os.environ.get("ONESHELF_LIVE_REPORT")
    if path:
        with open(path, "w", encoding="utf-8") as f:
            json.dump(REPORT, f, ensure_ascii=False, indent=2, default=str)


def _timed(fn: Callable[[], Any]) -> tuple[Any, float]:
    t0 = time.perf_counter()
    out = fn()
    return out, round((time.perf_counter() - t0) * 1000)


@pytest.fixture(scope="module")
def webtoon() -> Any:
    from oneshelf.config import Config
    from oneshelf.settings import defaults
    from oneshelf.sources.registry import build_http
    from oneshelf.sources.webtoon import WebtoonAdapter

    a = WebtoonAdapter()
    a.bind_stack(build_http("webtoon", Config.from_env({}), defaults.WEBTOON_HOSTS, a.host_classes))
    yield a
    a.close()


def test_webtoon_robots_verdicts(webtoon: Any) -> None:
    import httpx

    out: dict[str, str] = {}
    robots = webtoon._stack.robots  # noqa: SLF001
    for u in [
        SERIES,
        SERIES + "&page=1",
        "https://www.webtoons.com/en/search?keyword=tower",
        "https://m.webtoons.com/api/v1/webtoon/95/episodes?pageSize=30&cursor=0",
        "https://www.webtoons.com/en/fantasy/tower-of-god/season-1-ep-2/viewer?title_no=95&episode_no=3",
    ]:
        try:
            robots.check(httpx.URL(u), Ticket(Priority.INTERACTIVE))
            out[u] = "allowed"
        except SourceError as e:
            out[u] = f"{e.code}: {e.detail}"
    _record("webtoon.robots", out)


def test_webtoon_work_and_episode_list(webtoon: Any) -> None:
    key = webtoon.resolve_url(SERIES)
    assert key == "en:95"
    work, ms = _timed(lambda: webtoon.get_work(key))
    _record(
        "webtoon.work",
        {"ms": ms, "title": work.title, "source_url": work.source_url, "cover": work.cover_url},
    )
    webtoon.configure({"access": "catalog"})
    first: list[Any] = []
    res, ms = _timed(
        lambda: webtoon.list_units(
            key,
            "en",
            ticket=Ticket(Priority.INTERACTIVE),
            progress=lambda b: first.append(list(b)) or False,
        )
    )
    assert first and first[0]
    sample = first[0]
    _record(
        "webtoon.episodes_page1",
        {
            "ms": ms,
            "count": len(sample),
            "first": sample[0],
            "last": sample[-1],
            "stopped_early": res.stopped_early,
        },
    )
