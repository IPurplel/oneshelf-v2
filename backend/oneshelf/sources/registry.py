"""build_registry: every source in ``SOURCE_ORDER`` (+ the fake source for tests and offline dev).

3asq and Noor Book take no config of their own: the registry builds each one's governed ``SourceHttp`` stack from
its ``host_classes`` (policy -> robots -> governor -> pool) and binds it. Noor Book's PDF host list comes from
``Config.noorbook_file_hosts`` (empty = units stay ``external``).
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Protocol

from oneshelf.config import Config
from oneshelf.files.local_index import LocalIndex
from oneshelf.settings import defaults
from oneshelf.sources.aco import AcoAdapter
from oneshelf.sources.archive import ArchiveAdapter
from oneshelf.sources.arwikiquote import ArWikiquoteAdapter
from oneshelf.sources.base import HostClass, SourceAdapter, SourceRegistry
from oneshelf.sources.blackjack import BlackJackAdapter
from oneshelf.sources.dieselsweeties import DieselSweetiesAdapter
from oneshelf.sources.enwikiquote import EnWikiquoteAdapter
from oneshelf.sources.enwikisource import EnWikisourceAdapter
from oneshelf.sources.fadedpage import FadedPageAdapter
from oneshelf.sources.fake import FakeAdapter
from oneshelf.sources.freenovels import FreeNovelsAdapter
from oneshelf.sources.governor import ungoverned_probes
from oneshelf.sources.grisebouille import GriseBouilleAdapter
from oneshelf.sources.gutenberg import GutenbergAdapter
from oneshelf.sources.http import HttpStack, build_http
from oneshelf.sources.local import LocalAdapter, LocalTitles
from oneshelf.sources.mangadex import MangaDexAdapter
from oneshelf.sources.mimieunice import MimiEuniceAdapter
from oneshelf.sources.nasa import NasaAdapter
from oneshelf.sources.noorbook import NoorBookAdapter
from oneshelf.sources.openiti import OpenItiAdapter
from oneshelf.sources.peppercarrot import PepperCarrotAdapter
from oneshelf.sources.pgau import PgauAdapter
from oneshelf.sources.positivenegatives import PositiveNegativesAdapter
from oneshelf.sources.registry_core import SimpleRegistry
from oneshelf.sources.revoy import RevoyAdapter
from oneshelf.sources.safahat import SafahatAdapter
from oneshelf.sources.sandraandwoo import SandraAndWooAdapter
from oneshelf.sources.scidev import ScidevAdapter
from oneshelf.sources.scp import ScpAdapter
from oneshelf.sources.standardebooks import StandardEbooksAdapter
from oneshelf.sources.tapas import TapasAdapter
from oneshelf.sources.threeasq import ThreeAsqAdapter
from oneshelf.sources.tomorrows import TomorrowsAdapter
from oneshelf.sources.untcomics import UntComicsAdapter
from oneshelf.sources.webtoon import WebtoonAdapter
from oneshelf.sources.wikisource import WikisourceAdapter
from oneshelf.sources.womenwriters import WomenWritersAdapter
from oneshelf.sources.xkcd import XkcdAdapter


class _Bindable(Protocol):
    """What the registry needs from a phase-2 adapter: its host classes and a place to bind the governed stack."""

    @property
    def host_classes(self) -> tuple[HostClass, ...]: ...

    def bind_stack(self, stack: HttpStack) -> None: ...


def assert_governed(source_id: str, hosts: tuple[str, ...], classes: tuple[HostClass, ...]) -> None:
    """Startup check (S2): every allowed host answers ``/robots.txt`` and ``/`` through at least one host class."""
    gaps = ungoverned_probes(hosts, classes)
    if gaps:
        raise ValueError(f"{source_id}: no host class governs {gaps}")


def _bound[A: _Bindable](adapter: A, source_id: str, config: Config, hosts: tuple[str, ...]) -> A:
    """Phase-2 adapters: the governed ``SourceHttp`` is built from the adapter's own ``host_classes``."""
    assert_governed(source_id, hosts, adapter.host_classes)
    adapter.bind_stack(build_http(source_id, config, hosts, adapter.host_classes))
    return adapter


def _scratch(config: Config, source_id: str) -> Path:
    """Where this source's index build writes, on the cache disk (``build_io``); the same after a restart."""
    return config.cache_dir / "build" / source_id


def build_registry(
    config: Config, *, local_index: LocalIndex | None = None, local_titles: LocalTitles | None = None
) -> SourceRegistry:
    """Every source in ``SOURCE_ORDER``. ``local`` (imported files, phase 3) needs no network: it shares the app's
    ``LocalIndex`` and ``LocalTitles`` (fresh empty ones when called without them, e.g. in tests)."""
    threeasq = ThreeAsqAdapter()
    threeasq.bind_stack(build_http("3asq", config, defaults.THREEASQ_HOSTS, threeasq.host_classes))
    noorbook = NoorBookAdapter(file_hosts=config.noorbook_file_hosts)
    noorbook.bind_stack(
        build_http(
            "noorbook", config, defaults.NOORBOOK_HOSTS + config.noorbook_file_hosts, noorbook.host_classes
        )
    )
    by_id: dict[str, SourceAdapter] = {
        "safahat": _bound(SafahatAdapter(), "safahat", config, defaults.SAFAHAT_HOSTS),
        "standardebooks": _bound(
            StandardEbooksAdapter(), "standardebooks", config, defaults.STANDARDEBOOKS_HOSTS
        ),
        "archive": _bound(ArchiveAdapter(), "archive", config, defaults.ARCHIVE_HOSTS),
        "openiti": _bound(
            OpenItiAdapter(data_dir=config.sources_dir, work_dir=_scratch(config, "openiti")),
            "openiti",
            config,
            defaults.OPENITI_HOSTS,
        ),
        "aco": _bound(AcoAdapter(), "aco", config, defaults.ACO_HOSTS),
        "peppercarrot": _bound(PepperCarrotAdapter(), "peppercarrot", config, defaults.PEPPERCARROT_HOSTS),
        "wikisource": _bound(
            WikisourceAdapter(data_dir=config.sources_dir, work_dir=_scratch(config, "wikisource")),
            "wikisource",
            config,
            defaults.WIKISOURCE_HOSTS,
        ),
        "fadedpage": _bound(
            FadedPageAdapter(data_dir=config.sources_dir, work_dir=_scratch(config, "fadedpage")),
            "fadedpage",
            config,
            defaults.FADEDPAGE_HOSTS,
        ),
        "revoy": _bound(RevoyAdapter(), "revoy", config, defaults.REVOY_HOSTS),
        "xkcd": _bound(XkcdAdapter(), "xkcd", config, defaults.XKCD_HOSTS),
        "sandraandwoo": _bound(SandraAndWooAdapter(), "sandraandwoo", config, defaults.SANDRAANDWOO_HOSTS),
        "dieselsweeties": _bound(
            DieselSweetiesAdapter(), "dieselsweeties", config, defaults.DIESELSWEETIES_HOSTS
        ),
        "nasa": _bound(NasaAdapter(), "nasa", config, defaults.NASA_HOSTS),
        "scidev": _bound(ScidevAdapter(data_dir=config.sources_dir), "scidev", config, defaults.SCIDEV_HOSTS),
        "tomorrows": _bound(
            TomorrowsAdapter(data_dir=config.sources_dir, work_dir=_scratch(config, "tomorrows")),
            "tomorrows",
            config,
            defaults.TOMORROWS_HOSTS,
        ),
        "enwikisource": _bound(
            EnWikisourceAdapter(data_dir=config.sources_dir, work_dir=_scratch(config, "enwikisource")),
            "enwikisource",
            config,
            defaults.ENWIKISOURCE_HOSTS,
        ),
        "arwikiquote": _bound(
            ArWikiquoteAdapter(data_dir=config.sources_dir, work_dir=_scratch(config, "arwikiquote")),
            "arwikiquote",
            config,
            defaults.ARWIKIQUOTE_HOSTS,
        ),
        "enwikiquote": _bound(
            EnWikiquoteAdapter(data_dir=config.sources_dir, work_dir=_scratch(config, "enwikiquote")),
            "enwikiquote",
            config,
            defaults.ENWIKIQUOTE_HOSTS,
        ),
        "grisebouille": _bound(GriseBouilleAdapter(), "grisebouille", config, defaults.GRISEBOUILLE_HOSTS),
        "mimieunice": _bound(MimiEuniceAdapter(), "mimieunice", config, defaults.MIMIEUNICE_HOSTS),
        "blackjack": _bound(BlackJackAdapter(), "blackjack", config, defaults.BLACKJACK_HOSTS),
        "webtoon": _bound(WebtoonAdapter(), "webtoon", config, defaults.WEBTOON_HOSTS),
        "tapas": _bound(TapasAdapter(), "tapas", config, defaults.TAPAS_HOSTS),
        "scp": _bound(
            ScpAdapter(data_dir=config.sources_dir, work_dir=_scratch(config, "scp")),
            "scp",
            config,
            defaults.SCP_HOSTS,
        ),
        "womenwriters": _bound(
            WomenWritersAdapter(data_dir=config.sources_dir, work_dir=_scratch(config, "womenwriters")),
            "womenwriters",
            config,
            defaults.WOMENWRITERS_HOSTS,
        ),
        "pgau": _bound(
            PgauAdapter(data_dir=config.sources_dir, work_dir=_scratch(config, "pgau")),
            "pgau",
            config,
            defaults.PGAU_HOSTS,
        ),
        "positivenegatives": _bound(
            PositiveNegativesAdapter(), "positivenegatives", config, defaults.POSITIVENEGATIVES_HOSTS
        ),
        "freenovels": _bound(FreeNovelsAdapter(), "freenovels", config, defaults.FREENOVELS_HOSTS),
        "untcomics": _bound(UntComicsAdapter(), "untcomics", config, defaults.UNTCOMICS_HOSTS),
        "mangadex": MangaDexAdapter(config, report_images=True),  # docs: report volunteer-node image loads
        "3asq": threeasq,
        "noorbook": noorbook,
        "gutenberg": GutenbergAdapter(config),
        "local": LocalAdapter(local_index or LocalIndex(), local_titles or LocalTitles()),
    }
    adapters = [by_id[i] for i in defaults.SOURCE_ORDER]
    if config.fake_sources:
        adapters.append(FakeAdapter())
    return SimpleRegistry(adapters)


log = logging.getLogger(__name__)


def resume_interrupted_builds(registry: SourceRegistry) -> list[str]:
    """Startup: let each enabled source continue a catalogue harvest that a restart cut off (a big
    list on a small request budget stayed half built until someone searched). Sources that
    never started a harvest make no requests. Returns the ids that resumed; a failure is logged, never raised."""
    resumed: list[str] = []
    for source_id in registry.ids():
        if not registry.is_enabled(source_id):
            continue
        hook = getattr(registry.get(source_id), "resume_interrupted_build", None)
        if hook is None:
            continue
        try:
            if hook():
                resumed.append(source_id)
        except Exception as e:  # noqa: BLE001  (one source's damaged index must not stop the server)
            log.warning("could not resume the %s catalogue build: %s", source_id, e)
    if resumed:
        log.info("resumed catalogue builds: %s", ", ".join(resumed))
    return resumed
