"""ويكي مصدر · Arabic Wikisource. Arabic Wikisource contributors — CC BY-SA 4.0.

Stub registered by the phase-2d contracts (P2d-0); the owning package replaces this file.
"""

from __future__ import annotations

from pathlib import Path

from oneshelf.settings import defaults
from oneshelf.sources import html as h
from oneshelf.sources.base import HostClass, SourceInfo
from oneshelf.sources.registry_core import StubAdapter


class WikisourceAdapter(StubAdapter):
    def __init__(self, *, data_dir: Path | None = None) -> None:
        self._data_dir = data_dir
        self.host_classes: tuple[HostClass, ...] = h.build_host_classes(
            defaults.WIKISOURCE_HOSTS, defaults.WIKISOURCE_CLASSES
        )
        self.info = SourceInfo(
            id="wikisource",
            name="ويكي مصدر · Arabic Wikisource",
            kinds=("book",),
            languages=("ar",),
            capabilities=frozenset({"search", "work", "catalog", "book_file"}),
            homepage_url="https://ar.wikisource.org/",
            attribution="Arabic Wikisource contributors — CC BY-SA 4.0",
            default_settings=defaults.SOURCE_DEFAULT_SETTINGS["wikisource"],
            rating_scheme=None,
            book_format="epub",
        )
