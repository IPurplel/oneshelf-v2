"""WEBTOON (comics) at an owner-set access level (O-11; link / catalog / read). STUB (phase-2 package P2-0).

Correct ``info``, access handling and host classes; every call refuses with ``disabled``; status is
``unavailable``. The owning package replaces this file. Search is robots-disallowed and never offered.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from oneshelf.settings import defaults
from oneshelf.sources import html as h
from oneshelf.sources.access import AccessLevel, capabilities_for, parse_access
from oneshelf.sources.base import HostClass, SourceInfo
from oneshelf.sources.registry_core import StubAdapter

ORIGIN = "https://www.webtoons.com"
_DEFAULT: AccessLevel = "link"


def host_classes_from_defaults() -> tuple[HostClass, ...]:
    return h.build_host_classes(defaults.WEBTOON_HOSTS, defaults.WEBTOON_CLASSES)


def _info(level: AccessLevel) -> SourceInfo:
    return SourceInfo(
        id="webtoon",
        name="WEBTOON",
        kinds=("comic",),
        languages=defaults.WEBTOON_LANGS,
        capabilities=capabilities_for(level, has_search=False),
        homepage_url=f"{ORIGIN}/",
        attribution="WEBTOON",
        default_settings=defaults.SOURCE_DEFAULT_SETTINGS["webtoon"],
        rating_scheme=None,
        progressive_catalog=level != "link",
        access_levels=("link", "catalog", "read"),
    )


class WebtoonAdapter(StubAdapter):
    def __init__(self) -> None:
        self.host_classes = host_classes_from_defaults()
        self.info = _info(_DEFAULT)

    def configure(self, settings: Mapping[str, Any]) -> None:
        extra = sorted(set(settings) - {"access"})
        if extra:
            raise ValueError(f"unknown settings: {extra}")
        self.info = _info(parse_access(settings, _DEFAULT))
