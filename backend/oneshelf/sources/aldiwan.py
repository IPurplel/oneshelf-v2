"""Al Diwan (الديوان): classical Arabic poetry (pre-Islamic to Ottoman eras only); each poem read as EPUB built on the server.

Stub registered by the phase-2c contracts (P2c-0); the owning package replaces this file.
"""

from __future__ import annotations

from oneshelf.settings import defaults
from oneshelf.sources import html as h
from oneshelf.sources.base import HostClass, SourceInfo
from oneshelf.sources.registry_core import StubAdapter


class AldiwanAdapter(StubAdapter):
    def __init__(self) -> None:
        self.host_classes: tuple[HostClass, ...] = h.build_host_classes(
            defaults.ALDIWAN_HOSTS, defaults.ALDIWAN_CLASSES
        )
        self.info = SourceInfo(
            id="aldiwan",
            name="الديوان",
            kinds=("book",),
            languages=("ar",),
            capabilities=frozenset({"search", "work", "catalog", "book_file"}),
            homepage_url="https://www.aldiwan.net/",
            attribution="الديوان — الشعر العربي القديم (ملكية عامة)",
            default_settings=defaults.SOURCE_DEFAULT_SETTINGS["aldiwan"],
            rating_scheme=None,
            book_format="epub",
        )
