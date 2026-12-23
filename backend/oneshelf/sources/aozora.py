"""青空文庫 · Aozora Bunko. 青空文庫 — public-domain works, freely redistributable.

Stub registered by the phase-2f contracts (P2f-0); the owning package replaces this file.
"""

from __future__ import annotations

from oneshelf.settings import defaults
from oneshelf.sources import html as h
from oneshelf.sources.base import HostClass, SourceInfo
from oneshelf.sources.registry_core import StubAdapter


class AozoraAdapter(StubAdapter):
    def __init__(self) -> None:
        self.host_classes: tuple[HostClass, ...] = h.build_host_classes(
            defaults.AOZORA_HOSTS, defaults.AOZORA_CLASSES
        )
        self.info = SourceInfo(
            id="aozora",
            name="青空文庫 · Aozora Bunko",
            kinds=("book",),
            languages=("ja",),
            capabilities=frozenset({"search", "work", "catalog", "book_file"}),
            homepage_url="https://www.aozora.gr.jp/",
            attribution="青空文庫 — public-domain works, freely redistributable",
            default_settings=defaults.SOURCE_DEFAULT_SETTINGS["aozora"],
            rating_scheme=None,
            book_format="epub",
        )
