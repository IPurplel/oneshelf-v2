"""Pepper&Carrot (بيبر وكاروت): open webcomic by David Revoy, CC BY 4.0, Arabic translation; page images.

Stub registered by the phase-2c contracts (P2c-0); the owning package replaces this file.
"""

from __future__ import annotations

from oneshelf.settings import defaults
from oneshelf.sources import html as h
from oneshelf.sources.base import HostClass, SourceInfo
from oneshelf.sources.registry_core import StubAdapter


class PepperCarrotAdapter(StubAdapter):
    def __init__(self) -> None:
        self.host_classes: tuple[HostClass, ...] = h.build_host_classes(
            defaults.PEPPERCARROT_HOSTS, defaults.PEPPERCARROT_CLASSES
        )
        self.info = SourceInfo(
            id="peppercarrot",
            name="Pepper&Carrot",
            kinds=("comic",),
            languages=("ar", "en"),
            capabilities=frozenset({"search", "work", "catalog", "pages"}),
            homepage_url="https://www.peppercarrot.com/",
            attribution="Pepper&Carrot by David Revoy — CC BY 4.0",
            default_settings=defaults.SOURCE_DEFAULT_SETTINGS["peppercarrot"],
            rating_scheme=None,
            book_format=None,
        )
