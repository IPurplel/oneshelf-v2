"""OpenITI (المكتبة التراثية المفتوحة): premodern Arabic texts, read as EPUB built on the server.

Stub registered by the phase-2b contracts (P2b-0); the owning package replaces this file.
"""

from __future__ import annotations

from oneshelf.settings import defaults
from oneshelf.sources import html as h
from oneshelf.sources.base import HostClass, SourceInfo
from oneshelf.sources.registry_core import StubAdapter


class OpenItiAdapter(StubAdapter):
    def __init__(self) -> None:
        self.host_classes: tuple[HostClass, ...] = h.build_host_classes(
            defaults.OPENITI_HOSTS, defaults.OPENITI_CLASSES
        )
        self.info = SourceInfo(
            id="openiti",
            name="OpenITI",
            kinds=("book",),
            languages=("ar",),
            capabilities=frozenset({"search", "work", "catalog", "book_file"}),
            homepage_url="https://openiti.org/",
            attribution="Open Islamicate Texts Initiative (OpenITI / KITAB)",
            default_settings=defaults.SOURCE_DEFAULT_SETTINGS["openiti"],
            rating_scheme=None,
            book_format="epub",
        )
