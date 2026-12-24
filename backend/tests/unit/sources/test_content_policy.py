"""Owner rules (2026-12-24, docs/source-ledger.md "What belongs"): no Quran sites and no sites that are wholly or mostly
religious, and no children's story sites. Those that were live before the rules were taken out of the app."""

from __future__ import annotations

from pathlib import Path

import pytest

from oneshelf.config import Config
from oneshelf.sources.registry import build_registry


@pytest.mark.parametrize(
    "removed",
    [
        pytest.param({"islamhouse", "openhadith"}, id="religious"),
        pytest.param({"dadd", "storybooks", "letsread"}, id="children's stories"),
    ],
)
def test_the_sources_the_owner_ruled_out_are_not_in_the_app(removed: set[str], tmp_path: Path) -> None:
    reg = build_registry(Config(data_dir=tmp_path))
    assert not removed & set(reg.ids())
    reg.close()
