"""build_registry (P0 stub: fake source only; P2a adds MangaDex, Gutenberg, 3asq, Noor Book in SOURCE_ORDER)."""

from __future__ import annotations

from oneshelf.config import Config
from oneshelf.sources.base import SourceRegistry
from oneshelf.sources.fake import FakeAdapter
from oneshelf.sources.registry_core import SimpleRegistry


def build_registry(config: Config) -> SourceRegistry:
    return SimpleRegistry([FakeAdapter()] if config.fake_sources else [])
