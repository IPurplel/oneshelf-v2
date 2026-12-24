"""Owner rule (2026-12-24, docs/source-ledger.md "What belongs"): no Quran sites and no sites that are wholly or mostly
religious. The two that were live before the rule were taken out of the app."""

from __future__ import annotations

from pathlib import Path

from oneshelf.config import Config
from oneshelf.sources.registry import build_registry


def test_the_religious_only_sources_are_not_in_the_app(tmp_path: Path) -> None:
    reg = build_registry(Config(data_dir=tmp_path))
    assert not {"islamhouse", "openhadith"} & set(reg.ids())
    reg.close()
