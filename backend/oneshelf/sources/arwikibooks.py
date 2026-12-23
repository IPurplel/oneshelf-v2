"""ويكي الكتب · Arabic Wikibooks. مساهمو ويكي الكتب — CC BY-SA 4.0.

Stub registered by the phase-2f contracts (P2f-0); the owning package replaces this file.
"""

from __future__ import annotations

from oneshelf.settings import defaults
from oneshelf.sources import html as h
from oneshelf.sources.base import HostClass, SourceInfo
from oneshelf.sources.registry_core import StubAdapter


class ArWikibooksAdapter(StubAdapter):
    def __init__(self) -> None:
        self.host_classes: tuple[HostClass, ...] = h.build_host_classes(
            defaults.ARWIKIBOOKS_HOSTS, defaults.ARWIKIBOOKS_CLASSES
        )
        self.info = SourceInfo(
            id="arwikibooks",
            name="ويكي الكتب · Arabic Wikibooks",
            kinds=("book",),
            languages=("ar",),
            capabilities=frozenset({"search", "work", "catalog", "book_file"}),
            homepage_url="https://ar.wikibooks.org/",
            attribution="مساهمو ويكي الكتب — CC BY-SA 4.0",
            default_settings=defaults.SOURCE_DEFAULT_SETTINGS["arwikibooks"],
            rating_scheme=None,
            book_format="epub",
        )
