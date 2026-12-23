"""Grise Bouille. Gee, Grise Bouille — CC BY-SA 4.0.

Stub registered by the phase-2f contracts (P2f-0); the owning package replaces this file.
"""

from __future__ import annotations

from oneshelf.settings import defaults
from oneshelf.sources import html as h
from oneshelf.sources.base import HostClass, SourceInfo
from oneshelf.sources.registry_core import StubAdapter


class GriseBouilleAdapter(StubAdapter):
    def __init__(self) -> None:
        self.host_classes: tuple[HostClass, ...] = h.build_host_classes(
            defaults.GRISEBOUILLE_HOSTS, defaults.GRISEBOUILLE_CLASSES
        )
        self.info = SourceInfo(
            id="grisebouille",
            name="Grise Bouille",
            kinds=("comic",),
            languages=("fr", "en"),
            capabilities=frozenset({"search", "work", "catalog", "pages"}),
            homepage_url="https://grisebouille.net/",
            attribution="Gee, Grise Bouille — CC BY-SA 4.0",
            default_settings=defaults.SOURCE_DEFAULT_SETTINGS["grisebouille"],
            rating_scheme=None,
        )
