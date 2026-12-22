"""Faded Page. Faded Page (Distributed Proofreaders Canada) — public domain in Canada.

Stub registered by the phase-2d contracts (P2d-0); the owning package replaces this file.
"""

from __future__ import annotations

from pathlib import Path

from oneshelf.settings import defaults
from oneshelf.sources import html as h
from oneshelf.sources.base import HostClass, SourceInfo
from oneshelf.sources.registry_core import StubAdapter


class FadedPageAdapter(StubAdapter):
    def __init__(self, *, data_dir: Path | None = None) -> None:
        self._data_dir = data_dir
        self.host_classes: tuple[HostClass, ...] = h.build_host_classes(
            defaults.FADEDPAGE_HOSTS, defaults.FADEDPAGE_CLASSES
        )
        self.info = SourceInfo(
            id="fadedpage",
            name="Faded Page",
            kinds=("book",),
            languages=("en",),
            capabilities=frozenset({"search", "work", "catalog", "book_file"}),
            homepage_url="https://www.fadedpage.com/",
            attribution="Faded Page (Distributed Proofreaders Canada) — public domain in Canada",
            default_settings=defaults.SOURCE_DEFAULT_SETTINGS["fadedpage"],
            rating_scheme=None,
            book_format="epub",
        )
