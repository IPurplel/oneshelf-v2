"""حكايات ض · DADD. DADD Initiative e.V. — CC BY-SA 4.0 / CC BY-NC-SA 4.0 per story.

Stub registered by the phase-2e contracts (P2e-0); the owning package replaces this file.
"""

from __future__ import annotations

from oneshelf.settings import defaults
from oneshelf.sources import html as h
from oneshelf.sources.base import HostClass, SourceInfo
from oneshelf.sources.registry_core import StubAdapter


class DaddAdapter(StubAdapter):
    def __init__(self) -> None:
        self.host_classes: tuple[HostClass, ...] = h.build_host_classes(
            defaults.DADD_HOSTS, defaults.DADD_CLASSES
        )
        self.info = SourceInfo(
            id="dadd",
            name="حكايات ض · DADD",
            kinds=("book",),
            languages=("ar", "en"),
            capabilities=frozenset({"search", "work", "catalog", "book_file"}),
            homepage_url="https://dadd-initiative.org/library/",
            attribution="DADD Initiative e.V. — CC BY-SA 4.0 / CC BY-NC-SA 4.0 per story",
            default_settings=defaults.SOURCE_DEFAULT_SETTINGS["dadd"],
            rating_scheme=None,
            book_format="pdf",
        )
