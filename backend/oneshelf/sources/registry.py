"""build_registry: every phase-1 source in ``SOURCE_ORDER`` (+ the fake source for tests and offline dev).

3asq and Noor Book take no config of their own: the registry builds each one's governed ``SourceHttp`` stack from
its ``host_classes`` (policy -> robots -> governor -> pool) and binds it. Noor Book's PDF host list comes from
``Config.noorbook_file_hosts`` (empty = units stay ``external``).
"""

from __future__ import annotations

from oneshelf.config import Config
from oneshelf.settings import defaults
from oneshelf.sources.base import SourceAdapter, SourceRegistry
from oneshelf.sources.fake import FakeAdapter
from oneshelf.sources.gutenberg import GutenbergAdapter
from oneshelf.sources.http import build_http
from oneshelf.sources.mangadex import MangaDexAdapter
from oneshelf.sources.noorbook import NoorBookAdapter
from oneshelf.sources.registry_core import SimpleRegistry
from oneshelf.sources.threeasq import ThreeAsqAdapter


def build_registry(config: Config) -> SourceRegistry:
    threeasq = ThreeAsqAdapter()
    threeasq.bind_stack(build_http("3asq", config, defaults.THREEASQ_HOSTS, threeasq.host_classes))
    noorbook = NoorBookAdapter(file_hosts=config.noorbook_file_hosts)
    noorbook.bind_stack(
        build_http(
            "noorbook", config, defaults.NOORBOOK_HOSTS + config.noorbook_file_hosts, noorbook.host_classes
        )
    )
    by_id: dict[str, SourceAdapter] = {
        "mangadex": MangaDexAdapter(config),
        "3asq": threeasq,
        "noorbook": noorbook,
        "gutenberg": GutenbergAdapter(config),
    }
    adapters = [by_id[i] for i in defaults.SOURCE_ORDER]
    if config.fake_sources:
        adapters.append(FakeAdapter())
    return SimpleRegistry(adapters)
