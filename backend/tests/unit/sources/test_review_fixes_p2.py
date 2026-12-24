"""Code-review fixes: lazy-index races, request caps, disk checks, download claims and input hardening."""

from __future__ import annotations

import shutil
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from oneshelf.settings import defaults
from oneshelf.sources import grisebouille
from oneshelf.sources.base import SourceError
from oneshelf.sources.enwikisource import EnWikisourceAdapter
from oneshelf.sources.wikisource import adapter as wikisource
from tests.fakes.source_http import FakeSourceHttp
from tests.unit.sources import test_wikisource_family as wf


def _race(fn: Callable[[], Any]) -> list[Any]:
    out: list[Any] = []
    threads = [threading.Thread(target=lambda: out.append(fn())) for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(10)
    return out


def _slow(made: list[int]) -> type:
    class Slow:
        def __init__(self, *a: object, **kw: object) -> None:
            made.append(1)
            time.sleep(0.05)

        def close(self) -> None:
            pass

    return Slow


def test_wikisource_index_is_made_once(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    made: list[int] = []
    monkeypatch.setattr(wikisource, "CatalogIndex", _slow(made))
    ad = wikisource.WikisourceAdapter(data_dir=tmp_path)
    ad._http = FakeSourceHttp({})
    assert len({id(x) for x in _race(ad._idx)}) == 1 and len(made) == 1


@pytest.mark.parametrize(
    ("pattern", "value"),
    [
        (grisebouille._POST_SLUG, "slug"),
    ],
)
def test_patterns_reject_a_trailing_newline(pattern: Any, value: str) -> None:
    assert pattern.match(value) and not pattern.match(value + "\n")


def test_wikisource_build_needs_free_disk_space(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    assert 24 * defaults.GiB == defaults.ENWIKISOURCE_MIN_FREE_BYTES
    assert 2 * defaults.GiB == defaults.WIKISOURCE_MIN_FREE_BYTES
    free = [0]
    monkeypatch.setattr(shutil, "disk_usage", lambda p: shutil._ntuple_diskusage(10**15, 0, free[0]))
    http = FakeSourceHttp(wf.routes("enwikisource", "export_enwikisource.xml"))
    ad = EnWikisourceAdapter(data_dir=tmp_path, http=http)
    ad.start_build()
    assert not ad.wait_built(10)
    assert not any("bz2" in c.url and "SHA256" not in c.url for c in http.calls)
    with pytest.raises(SourceError) as e:
        ad.search("a", 1, languages=("en",))
    assert e.value.code == "unavailable" and e.value.retry_after
