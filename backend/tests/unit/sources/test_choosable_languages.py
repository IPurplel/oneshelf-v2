"""A source in a language nobody can choose under Settings, Reading is never searched (Polish and Urdu, 2026-12-23)."""

from __future__ import annotations

import re
from pathlib import Path

from oneshelf.config import Config
from oneshelf.settings import defaults
from oneshelf.sources.registry import build_registry

LIST = Path(__file__).resolve().parents[4] / "frontend/src/features/settings/languages.ts"


def _choosable() -> set[str]:
    return set(re.findall(r"'([a-z-]+)'", LIST.read_text(encoding="utf-8").split("LANGUAGES = [", 1)[1]))


def test_every_source_has_a_language_that_can_be_chosen(tmp_path: Path) -> None:
    reg = build_registry(Config(data_dir=tmp_path))
    choosable = _choosable()
    unreachable = {
        sid: reg.info(sid).languages
        for sid in reg.ids()
        if reg.info(sid).languages and not choosable & set(reg.info(sid).languages)
    }
    assert unreachable == {}


def test_all_of_them_can_be_chosen_at_once() -> None:
    assert len(_choosable()) <= defaults.PROFILE_CONTENT_LANGUAGES_MAX
