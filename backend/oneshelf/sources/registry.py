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
from oneshelf.sources.aozora import AozoraAdapter
from oneshelf.sources.archive import ArchiveAdapter
from oneshelf.sources.arwikibooks import ArWikibooksAdapter
from oneshelf.sources.arwikiquote import ArWikiquoteAdapter
from oneshelf.sources.arwikiversity import ArWikiversityAdapter
from oneshelf.sources.arxiv import ArxivAdapter
from oneshelf.sources.base import HostClass, SourceAdapter, SourceRegistry
from oneshelf.sources.blackjack import BlackJackAdapter
from oneshelf.sources.dadd import DaddAdapter
from oneshelf.sources.dewikisource import DeWikisourceAdapter
from oneshelf.sources.ebookslibres import EbooksLibresAdapter
from oneshelf.sources.enwikibooks import EnWikibooksAdapter
from oneshelf.sources.enwikiquote import EnWikiquoteAdapter
from oneshelf.sources.enwikisource import EnWikisourceAdapter
from oneshelf.sources.enwikiversity import EnWikiversityAdapter
from oneshelf.sources.eswikisource import EsWikisourceAdapter
from oneshelf.sources.factbook import FactbookAdapter
from oneshelf.sources.fadedpage import FadedPageAdapter
from oneshelf.sources.fake import FakeAdapter
from oneshelf.sources.fawikisource import FaWikisourceAdapter
from oneshelf.sources.ganjoor import GanjoorAdapter
from oneshelf.sources.governor import ungoverned_probes
from oneshelf.sources.greentea import GreenTeaAdapter
from oneshelf.sources.grisebouille import GriseBouilleAdapter
from oneshelf.sources.gutenberg import GutenbergAdapter
from oneshelf.sources.http import HttpStack, build_http
from oneshelf.sources.itwikisource import ItWikisourceAdapter
from oneshelf.sources.letsread import LetsReadAdapter
from oneshelf.sources.local import LocalAdapter, LocalTitles
from oneshelf.sources.mangadex import MangaDexAdapter
from oneshelf.sources.mimieunice import MimiEuniceAdapter
from oneshelf.sources.mitocw import MitOcwAdapter
from oneshelf.sources.nasa import NasaAdapter
from oneshelf.sources.noorbook import NoorBookAdapter
from oneshelf.sources.oapen import OapenAdapter
from oneshelf.sources.openiti import OpenItiAdapter
from oneshelf.sources.openstax import OpenStaxAdapter
from oneshelf.sources.peppercarrot import PepperCarrotAdapter
from oneshelf.sources.positivenegatives import PositiveNegativesAdapter
from oneshelf.sources.registry_core import SimpleRegistry
from oneshelf.sources.safahat import SafahatAdapter
from oneshelf.sources.sandraandwoo import SandraAndWooAdapter
from oneshelf.sources.siyavula import SiyavulaAdapter
from oneshelf.sources.standardebooks import StandardEbooksAdapter
from oneshelf.sources.storybooks import StorybooksAdapter
from oneshelf.sources.tapas import TapasAdapter
from oneshelf.sources.threeasq import ThreeAsqAdapter
from oneshelf.sources.tomorrows import TomorrowsAdapter
from oneshelf.sources.trwikisource import TrWikisourceAdapter
from oneshelf.sources.urwikisource import UrWikisourceAdapter
from oneshelf.sources.webtoon import WebtoonAdapter
from oneshelf.sources.wikisource import WikisourceAdapter
from oneshelf.sources.wolnelektury import WolneLekturyAdapter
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
        "arxiv": _bound(ArxivAdapter(), "arxiv", config, defaults.ARXIV_HOSTS),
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
        "oapen": _bound(OapenAdapter(data_dir=config.sources_dir), "oapen", config, defaults.OAPEN_HOSTS),
        "fadedpage": _bound(
            FadedPageAdapter(data_dir=config.sources_dir, work_dir=_scratch(config, "fadedpage")),
            "fadedpage",
            config,
            defaults.FADEDPAGE_HOSTS,
        ),
        "xkcd": _bound(XkcdAdapter(), "xkcd", config, defaults.XKCD_HOSTS),
        "sandraandwoo": _bound(SandraAndWooAdapter(), "sandraandwoo", config, defaults.SANDRAANDWOO_HOSTS),
        "openstax": _bound(OpenStaxAdapter(), "openstax", config, defaults.OPENSTAX_HOSTS),
        "factbook": _bound(
            FactbookAdapter(data_dir=config.sources_dir, work_dir=_scratch(config, "factbook")),
            "factbook",
            config,
            defaults.FACTBOOK_HOSTS,
        ),
        "nasa": _bound(NasaAdapter(), "nasa", config, defaults.NASA_HOSTS),
        "mitocw": _bound(MitOcwAdapter(), "mitocw", config, defaults.MITOCW_HOSTS),
        "tomorrows": _bound(
            TomorrowsAdapter(data_dir=config.sources_dir, work_dir=_scratch(config, "tomorrows")),
            "tomorrows",
            config,
            defaults.TOMORROWS_HOSTS,
        ),
        "dadd": _bound(DaddAdapter(), "dadd", config, defaults.DADD_HOSTS),
        "enwikisource": _bound(
            EnWikisourceAdapter(data_dir=config.sources_dir, work_dir=_scratch(config, "enwikisource")),
            "enwikisource",
            config,
            defaults.ENWIKISOURCE_HOSTS,
        ),
        "arwikibooks": _bound(
            ArWikibooksAdapter(data_dir=config.sources_dir, work_dir=_scratch(config, "arwikibooks")),
            "arwikibooks",
            config,
            defaults.ARWIKIBOOKS_HOSTS,
        ),
        "enwikibooks": _bound(
            EnWikibooksAdapter(data_dir=config.sources_dir, work_dir=_scratch(config, "enwikibooks")),
            "enwikibooks",
            config,
            defaults.ENWIKIBOOKS_HOSTS,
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
        "arwikiversity": _bound(
            ArWikiversityAdapter(data_dir=config.sources_dir, work_dir=_scratch(config, "arwikiversity")),
            "arwikiversity",
            config,
            defaults.ARWIKIVERSITY_HOSTS,
        ),
        "enwikiversity": _bound(
            EnWikiversityAdapter(data_dir=config.sources_dir, work_dir=_scratch(config, "enwikiversity")),
            "enwikiversity",
            config,
            defaults.ENWIKIVERSITY_HOSTS,
        ),
        "eswikisource": _bound(
            EsWikisourceAdapter(data_dir=config.sources_dir, work_dir=_scratch(config, "eswikisource")),
            "eswikisource",
            config,
            defaults.ESWIKISOURCE_HOSTS,
        ),
        "dewikisource": _bound(
            DeWikisourceAdapter(data_dir=config.sources_dir, work_dir=_scratch(config, "dewikisource")),
            "dewikisource",
            config,
            defaults.DEWIKISOURCE_HOSTS,
        ),
        "itwikisource": _bound(
            ItWikisourceAdapter(data_dir=config.sources_dir, work_dir=_scratch(config, "itwikisource")),
            "itwikisource",
            config,
            defaults.ITWIKISOURCE_HOSTS,
        ),
        "fawikisource": _bound(
            FaWikisourceAdapter(data_dir=config.sources_dir, work_dir=_scratch(config, "fawikisource")),
            "fawikisource",
            config,
            defaults.FAWIKISOURCE_HOSTS,
        ),
        "trwikisource": _bound(
            TrWikisourceAdapter(data_dir=config.sources_dir, work_dir=_scratch(config, "trwikisource")),
            "trwikisource",
            config,
            defaults.TRWIKISOURCE_HOSTS,
        ),
        "urwikisource": _bound(
            UrWikisourceAdapter(data_dir=config.sources_dir, work_dir=_scratch(config, "urwikisource")),
            "urwikisource",
            config,
            defaults.URWIKISOURCE_HOSTS,
        ),
        "storybooks": _bound(StorybooksAdapter(), "storybooks", config, defaults.STORYBOOKS_HOSTS),
        "letsread": _bound(LetsReadAdapter(), "letsread", config, defaults.LETSREAD_HOSTS),
        "aozora": _bound(
            AozoraAdapter(data_dir=config.sources_dir, work_dir=_scratch(config, "aozora")),
            "aozora",
            config,
            defaults.AOZORA_HOSTS,
        ),
        "ebookslibres": _bound(
            EbooksLibresAdapter(data_dir=config.sources_dir),
            "ebookslibres",
            config,
            defaults.EBOOKSLIBRES_HOSTS,
        ),
        "wolnelektury": _bound(
            WolneLekturyAdapter(data_dir=config.sources_dir, work_dir=_scratch(config, "wolnelektury")),
            "wolnelektury",
            config,
            defaults.WOLNELEKTURY_HOSTS,
        ),
        "ganjoor": _bound(GanjoorAdapter(), "ganjoor", config, defaults.GANJOOR_HOSTS),
        "grisebouille": _bound(GriseBouilleAdapter(), "grisebouille", config, defaults.GRISEBOUILLE_HOSTS),
        "siyavula": _bound(SiyavulaAdapter(), "siyavula", config, defaults.SIYAVULA_HOSTS),
        "mimieunice": _bound(MimiEuniceAdapter(), "mimieunice", config, defaults.MIMIEUNICE_HOSTS),
        "blackjack": _bound(BlackJackAdapter(), "blackjack", config, defaults.BLACKJACK_HOSTS),
        "webtoon": _bound(WebtoonAdapter(), "webtoon", config, defaults.WEBTOON_HOSTS),
        "tapas": _bound(TapasAdapter(), "tapas", config, defaults.TAPAS_HOSTS),
        "greentea": _bound(GreenTeaAdapter(), "greentea", config, defaults.GREENTEA_HOSTS),
        "womenwriters": _bound(
            WomenWritersAdapter(data_dir=config.sources_dir, work_dir=_scratch(config, "womenwriters")),
            "womenwriters",
            config,
            defaults.WOMENWRITERS_HOSTS,
        ),
        "positivenegatives": _bound(
            PositiveNegativesAdapter(), "positivenegatives", config, defaults.POSITIVENEGATIVES_HOSTS
        ),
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
    """Startup: let each enabled source continue a catalogue harvest that a restart cut off (OAPEN's is
    ~60 000 records at its daily budget, so an idle index stayed half built until someone searched). Sources that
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
