"""Phase-2 contract surface: registry, stubs, `latest`, access levels on the fake adapter, schemas."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path
from typing import get_args

import pytest

from oneshelf.api import schemas
from oneshelf.config import Config
from oneshelf.settings import defaults
from oneshelf.sources import base
from oneshelf.sources.base import Ticket
from oneshelf.sources.fake import FakeAdapter
from oneshelf.sources.registry import build_registry
from oneshelf.sources.registry_core import StubAdapter

NEW = ("safahat", "standardebooks", "arxiv", "webtoon", "tapas")


def test_source_order_has_the_remote_sources_then_local() -> None:
    assert defaults.SOURCE_ORDER == (
        "mangadex", "3asq", "noorbook", "safahat", "aco", "openiti", "wikisource", "arwikibooks", "arwikiquote", "archive", "peppercarrot", "dadd", "storybooks", "gutenberg", "standardebooks", "fadedpage", "enwikisource", "enwikibooks", "enwikiquote", "oapen", "openstax", "factbook", "nasa", "letsread", "xkcd", "grisebouille", "aozora", "ebookslibres", "wolnelektury", "ganjoor", "eswikisource", "dewikisource", "itwikisource", "fawikisource", "trwikisource", "urwikisource", "arxiv", "webtoon", "tapas", "local",
        "mangadex", "3asq", "noorbook", "safahat", "aco", "openiti", "wikisource", "arwikibooks", "arwikiquote", "archive", "peppercarrot", "dadd", "storybooks", "gutenberg", "standardebooks", "fadedpage", "enwikisource", "enwikibooks", "enwikiquote", "oapen", "openstax", "factbook", "letsread", "xkcd", "grisebouille", "aozora", "ebookslibres", "wolnelektury", "ganjoor", "eswikisource", "dewikisource", "itwikisource", "fawikisource", "trwikisource", "urwikisource", "siyavula", "arxiv", "webtoon", "tapas", "local",
        "mangadex", "3asq", "noorbook", "safahat", "aco", "openiti", "wikisource", "arwikibooks", "arwikiquote", "archive", "peppercarrot", "dadd", "storybooks", "gutenberg", "standardebooks", "fadedpage", "enwikisource", "enwikibooks", "enwikiquote", "oapen", "openstax", "factbook", "letsread", "xkcd", "grisebouille", "mimieunice", "aozora", "ebookslibres", "wolnelektury", "ganjoor", "eswikisource", "dewikisource", "itwikisource", "fawikisource", "trwikisource", "urwikisource", "arxiv", "webtoon", "tapas", "local",
        "mangadex", "3asq", "noorbook", "safahat", "aco", "openiti", "wikisource", "arwikibooks", "arwikiquote", "archive", "peppercarrot", "dadd", "storybooks", "gutenberg", "standardebooks", "fadedpage", "enwikisource", "enwikibooks", "enwikiquote", "oapen", "openstax", "factbook", "letsread", "xkcd", "grisebouille", "aozora", "ebookslibres", "wolnelektury", "ganjoor", "eswikisource", "dewikisource", "itwikisource", "fawikisource", "trwikisource", "urwikisource", "arxiv", "webtoon", "tapas", "sandraandwoo", "local",
        "mangadex", "3asq", "noorbook", "safahat", "aco", "openiti", "wikisource", "arwikibooks", "arwikiquote", "archive", "peppercarrot", "dadd", "storybooks", "gutenberg", "standardebooks", "fadedpage", "enwikisource", "enwikibooks", "enwikiquote", "oapen", "openstax", "factbook", "letsread", "xkcd", "grisebouille", "blackjack", "aozora", "ebookslibres", "wolnelektury", "ganjoor", "eswikisource", "dewikisource", "itwikisource", "fawikisource", "trwikisource", "urwikisource", "arxiv", "webtoon", "tapas", "local",
        "mangadex", "3asq", "noorbook", "safahat", "aco", "openiti", "wikisource", "arwikibooks", "arwikiquote", "archive", "peppercarrot", "dadd", "storybooks", "gutenberg", "standardebooks", "fadedpage", "enwikisource", "enwikibooks", "enwikiquote", "oapen", "openstax", "factbook", "letsread", "xkcd", "grisebouille", "aozora", "ebookslibres", "wolnelektury", "ganjoor", "eswikisource", "dewikisource", "itwikisource", "fawikisource", "trwikisource", "urwikisource", "arxiv", "webtoon", "tapas", "greentea", "local",
        "mangadex", "3asq", "noorbook", "safahat", "aco", "openiti", "wikisource", "arwikibooks", "arwikiquote", "arwikiversity", "archive", "peppercarrot", "dadd", "storybooks", "gutenberg", "standardebooks", "fadedpage", "enwikisource", "enwikibooks", "enwikiquote", "enwikiversity", "oapen", "openstax", "factbook", "letsread", "xkcd", "grisebouille", "aozora", "ebookslibres", "wolnelektury", "ganjoor", "eswikisource", "dewikisource", "itwikisource", "fawikisource", "trwikisource", "urwikisource", "arxiv", "webtoon", "tapas", "local",
        "mangadex", "3asq", "noorbook", "safahat", "aco", "openiti", "wikisource", "arwikibooks", "arwikiquote", "archive", "peppercarrot", "dadd", "storybooks", "gutenberg", "standardebooks", "fadedpage", "enwikisource", "enwikibooks", "enwikiquote", "oapen", "openstax", "factbook", "mitocw", "letsread", "xkcd", "grisebouille", "aozora", "ebookslibres", "wolnelektury", "ganjoor", "eswikisource", "dewikisource", "itwikisource", "fawikisource", "trwikisource", "urwikisource", "arxiv", "webtoon", "tapas", "local",
        "mangadex", "3asq", "noorbook", "safahat", "aco", "openiti", "wikisource", "arwikibooks", "arwikiquote", "archive", "peppercarrot", "dadd", "storybooks", "gutenberg", "standardebooks", "fadedpage", "enwikisource", "enwikibooks", "enwikiquote", "oapen", "openstax", "factbook", "letsread", "xkcd", "grisebouille", "aozora", "ebookslibres", "wolnelektury", "ganjoor", "eswikisource", "dewikisource", "itwikisource", "fawikisource", "trwikisource", "urwikisource", "arxiv", "webtoon", "tapas", "positivenegatives", "local",
        "mangadex", "3asq", "noorbook", "safahat", "aco", "openiti", "wikisource", "arwikibooks", "arwikiquote", "archive", "peppercarrot", "dadd", "storybooks", "gutenberg", "standardebooks", "fadedpage", "enwikisource", "enwikibooks", "enwikiquote", "oapen", "openstax", "factbook", "letsread", "tomorrows", "xkcd", "grisebouille", "aozora", "ebookslibres", "wolnelektury", "ganjoor", "eswikisource", "dewikisource", "itwikisource", "fawikisource", "trwikisource", "urwikisource", "arxiv", "webtoon", "tapas", "local",
    )  # fmt: skip


def test_registry_registers_the_five_phase2_sources_as_real_adapters(tmp_path: Path) -> None:
    reg = build_registry(Config(data_dir=tmp_path))
    assert reg.ids() == list(defaults.SOURCE_ORDER)
    for sid in NEW:
        adapter = reg.get(sid)
        assert not isinstance(adapter, StubAdapter), sid  # none is a placeholder any more
        assert adapter.status() == ("ok", None), sid  # bound, no transport error yet
        assert adapter.info.id == sid
        assert adapter.info.capabilities, sid
        assert {c.name for c in adapter.host_classes}, sid
    reg.close()


def test_stub_infos(tmp_path: Path) -> None:
    reg = build_registry(Config(data_dir=tmp_path))
    assert reg.info("webtoon").access_levels == ("link", "catalog")  # `read` is not built (O-11/O-12)
    assert reg.info("tapas").access_levels == ("link", "catalog")
    for sid in ("safahat", "arxiv", "standardebooks", "mangadex", "3asq"):
        assert reg.info(sid).access_levels == ()
    assert reg.info("safahat").book_format == "epub" and reg.info("arxiv").book_format == "pdf"
    assert reg.info("standardebooks").book_format == "epub"
    assert "search" not in reg.info("webtoon").capabilities
    assert "search" not in reg.info("tapas").capabilities
    assert "book_file" not in reg.info("safahat").capabilities  # SAFAHAT_BOOK_FILES_ENABLED is False
    assert reg.info("safahat").name == "صفحات · Safahat (هنداوي)"
    assert reg.info("webtoon").default_settings == {"access": "link"}
    reg.close()


def test_host_classes_come_from_defaults(tmp_path: Path) -> None:
    reg = build_registry(Config(data_dir=tmp_path))
    names = {sid: {c.name for c in reg.get(sid).host_classes} for sid in NEW}
    assert names["webtoon"] == {"site", "api", "m-site", "images"}
    assert names["tapas"] == {"site", "images"}
    assert names["safahat"] == {"site", "covers", "files", "files-other"}
    assert names["arxiv"] == {"api", "site"}
    assert names["standardebooks"] == {"site", "images", "source"}
    reg.close()


def test_latest_is_a_capability_everywhere() -> None:
    assert "latest" in get_args(base.Capability)
    assert "latest" in get_args(schemas.Capability)


def test_fake_latest_is_newest_first_two_per_page() -> None:
    fake = FakeAdapter()
    first = fake.latest(1)
    assert [i.source_key for i in first.items] == ["fake-pdf", "fake-long"] and first.next_page == 2
    last = fake.latest(3)
    assert last.next_page is None
    assert ("latest", "", None, base.Priority.INTERACTIVE) in fake.calls


def test_fake_latest_honours_ticket_priority() -> None:
    fake = FakeAdapter()
    fake.latest(1, ticket=Ticket(base.Priority.BACKGROUND))
    assert fake.calls[-1][3] == base.Priority.BACKGROUND


def test_fake_access_levels_flow_through_configure() -> None:
    fake = FakeAdapter(access_levels=True)
    assert fake.info.access_levels == ("link", "catalog", "read")
    assert fake.info.default_settings == {"access": "read"}
    assert [u.availability for u in fake.list_units("fake-manga", "en").units] == [
        "available", "available", "available", "external", "available",
    ]  # fmt: skip
    fake.configure({"access": "catalog"})
    assert {u.availability for u in fake.list_units("fake-manga", "en").units} == {"external"}
    assert "pages" not in fake.info.capabilities
    with pytest.raises(ValueError):
        fake.configure({"access": "nope"})
    with pytest.raises(ValueError):
        FakeAdapter().configure({"access": "read"})  # plain fake still takes no settings


def test_schema_models() -> None:
    info = schemas.SourceInfo(
        id="x", name="X", kinds=["comic"], languages=None, capabilities=["latest"], homepage_url="https://x",
        attribution="X", enabled=True, status="ok", rated=False, settings={},
    )  # fmt: skip
    assert info.access_levels == []
    prefs = schemas.TrackPreferences(track_id="t", preferred_groups=["A"], groups=["A", "B"])
    assert prefs.model_dump()["groups"] == ["A", "B"]


def test_track_preferences_write_validation() -> None:
    w = schemas.TrackPreferencesWrite(preferred_groups=[" A ", "B", "A", "ب"])
    assert w.preferred_groups == ["A", "B", "ب"]  # trimmed, deduplicated, order kept
    with pytest.raises(ValueError):
        schemas.TrackPreferencesWrite(preferred_groups=["a"] * 1 + [str(i) for i in range(6)])  # 7 > max 5
    with pytest.raises(ValueError):
        schemas.TrackPreferencesWrite(preferred_groups=["  "])
    with pytest.raises(ValueError):
        schemas.TrackPreferencesWrite(preferred_groups=["x" * (defaults.TRACK_PREF_GROUP_MAX_CHARS + 1)])
    with pytest.raises(ValueError):
        schemas.TrackPreferencesWrite(preferred_groups=[], extra="no")  # type: ignore[call-arg]


def test_hidden_sources_model() -> None:
    assert schemas.HiddenSources(source_ids=["webtoon", "webtoon", "tapas"]).source_ids == [
        "webtoon",
        "tapas",
    ]
    with pytest.raises(ValueError):
        schemas.HiddenSources(source_ids=[""])


def test_replace_info_keeps_access_levels_default() -> None:
    info = FakeAdapter().info
    assert replace(info, access_levels=("read",)).access_levels == ("read",)


def test_stub_access_setting_is_validated_and_changes_capabilities(tmp_path: Path) -> None:
    reg = build_registry(Config(data_dir=tmp_path))
    a = reg.get("webtoon")
    a.configure({"access": "read"})  # accepted, but behaves as catalog while `read` is not built
    assert "pages" not in reg.info("webtoon").capabilities
    assert reg.info("webtoon").progressive_catalog is True
    a.configure({"access": "link"})
    assert "pages" not in reg.info("webtoon").capabilities
    with pytest.raises(ValueError):
        a.configure({"access": "all"})
    with pytest.raises(ValueError):
        a.configure({"other": 1})
    with pytest.raises(ValueError):
        reg.get("arxiv").configure({"access": "read"})
    reg.close()


# ---- S2: every allowed host + path is governed by at least one class ---------------------------------
PHASE2_TABLES = {
    "safahat": (defaults.SAFAHAT_HOSTS, defaults.SAFAHAT_CLASSES),
    "standardebooks": (defaults.STANDARDEBOOKS_HOSTS, defaults.STANDARDEBOOKS_CLASSES),
    "arxiv": (defaults.ARXIV_HOSTS, defaults.ARXIV_CLASSES),
    "webtoon": (defaults.WEBTOON_HOSTS, defaults.WEBTOON_CLASSES),
    "tapas": (defaults.TAPAS_HOSTS, defaults.TAPAS_CLASSES),
}


@pytest.mark.parametrize("sid", sorted(PHASE2_TABLES))
def test_every_phase2_host_and_path_maps_to_a_class(sid: str) -> None:
    from oneshelf.sources.governor import ungoverned_probes
    from oneshelf.sources.html import build_host_classes

    hosts, table = PHASE2_TABLES[sid]
    assert ungoverned_probes(hosts, build_host_classes(hosts, table)) == []


def test_ungoverned_probes_reports_a_gap() -> None:
    from oneshelf.sources.governor import ungoverned_probes
    from oneshelf.sources.html import build_host_classes

    classes = build_host_classes(("a.test",), {"api": {"path_prefix": "/api/"}})
    assert ungoverned_probes(("a.test",), classes) == [("a.test", "/robots.txt"), ("a.test", "/")]


def test_registry_refuses_a_gap_at_startup(tmp_path: Path) -> None:
    from oneshelf.sources.registry import assert_governed

    with pytest.raises(ValueError, match="no host class"):
        assert_governed(
            "x", ("a.test",), (base.HostClass(name="api", hosts=("a.test",), path_prefix="/api/"),)
        )
