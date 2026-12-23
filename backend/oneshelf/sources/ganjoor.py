"""گنجور · Ganjoor. Ganjoor — CC BY-NC-SA 4.0.

Stub registered by the phase-2f contracts (P2f-0); the owning package replaces this file.
"""

from __future__ import annotations

from oneshelf.settings import defaults
from oneshelf.sources import html as h
from oneshelf.sources.base import HostClass, SourceInfo
from oneshelf.sources.registry_core import StubAdapter


class GanjoorAdapter(StubAdapter):
    def __init__(self) -> None:
        self.host_classes: tuple[HostClass, ...] = h.build_host_classes(
            defaults.GANJOOR_HOSTS, defaults.GANJOOR_CLASSES
        )
        self.info = SourceInfo(
            id="ganjoor",
            name="گنجور · Ganjoor",
            kinds=("book",),
            languages=("fa",),
            capabilities=frozenset({"search", "work", "catalog", "book_file"}),
            homepage_url="https://ganjoor.net/",
            attribution="Ganjoor — CC BY-NC-SA 4.0",
            default_settings=defaults.SOURCE_DEFAULT_SETTINGS["ganjoor"],
            rating_scheme=None,
            book_format="epub",
        )
