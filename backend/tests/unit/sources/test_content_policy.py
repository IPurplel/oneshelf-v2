"""Owner rules (2026-12-24, docs/source-ledger.md "What belongs"): no Quran sites and no sites that are wholly or mostly
religious, no children's story sites, no educational, academic or reference sites, and only sites that have Arabic or
English. Those that were live before the rules were taken out of the app."""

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
        pytest.param(
            {
                "openstax",
                "siyavula",
                "mitocw",
                "greentea",
                "oapen",
                "arxiv",
                "factbook",
                "arwikibooks",
                "enwikibooks",
                "arwikiversity",
                "enwikiversity",
            },
            id="educational, academic and reference",
        ),  # fmt: skip
        pytest.param(
            {
                "aozora",
                "wolnelektury",
                "ganjoor",
                "ebookslibres",
                "eswikisource",
                "dewikisource",
                "itwikisource",
                "fawikisource",
                "trwikisource",
                "urwikisource",
            },
            id="neither Arabic nor English",
        ),  # fmt: skip
        pytest.param({"womenwriters"}, id="answers our client with a block page"),
    ],
)
def test_the_sources_the_owner_ruled_out_are_not_in_the_app(removed: set[str], tmp_path: Path) -> None:
    reg = build_registry(Config(data_dir=tmp_path))
    assert not removed & set(reg.ids())
    reg.close()


def test_every_source_has_arabic_or_english(tmp_path: Path) -> None:
    reg = build_registry(Config(data_dir=tmp_path))
    others = [i for i in reg.ids() if (langs := reg.info(i).languages) and not {"ar", "en"} & set(langs)]
    reg.close()
    assert others == []
