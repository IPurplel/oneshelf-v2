"""build_registry: every phase-1 source in ``SOURCE_ORDER`` (+ the fake source for tests and offline dev).

3asq and Noor Book come from P0's stubs until P2b replaces those modules; their constructors take no arguments.
"""

from __future__ import annotations

from oneshelf.config import Config
from oneshelf.settings import defaults
from oneshelf.sources.base import SourceAdapter, SourceRegistry
from oneshelf.sources.fake import FakeAdapter
from oneshelf.sources.gutenberg import GutenbergAdapter
from oneshelf.sources.mangadex import MangaDexAdapter
from oneshelf.sources.noorbook import NoorBookAdapter
from oneshelf.sources.registry_core import SimpleRegistry
from oneshelf.sources.threeasq import ThreeAsqAdapter


def build_registry(config: Config) -> SourceRegistry:
    by_id: dict[str, SourceAdapter] = {
        "mangadex": MangaDexAdapter(config),
        "3asq": ThreeAsqAdapter(),
        "noorbook": NoorBookAdapter(),
        "gutenberg": GutenbergAdapter(config),
    }
    adapters = [by_id[i] for i in defaults.SOURCE_ORDER]
    if config.fake_sources:
        adapters.append(FakeAdapter())
    return SimpleRegistry(adapters)
