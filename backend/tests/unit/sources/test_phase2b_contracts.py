"""Phase-2b contracts (docs/plan/phase-2b.md P2b-0): three new Arabic-first book sources."""

from __future__ import annotations

from pathlib import Path

from oneshelf.config import Config
from oneshelf.settings import defaults
from oneshelf.sources.governor import check_caps, ungoverned_probes
from oneshelf.sources.registry import build_registry
from oneshelf.sources.registry_core import StubAdapter

NEW = ("aco", "openiti", "archive")


def test_registry_registers_the_three_phase2b_sources(tmp_path: Path) -> None:
    reg = build_registry(Config(data_dir=tmp_path))
    for sid in NEW:
        assert sid in reg.ids()
        assert not isinstance(reg.get(sid), StubAdapter), sid  # every package shipped a real adapter
        info = reg.info(sid)
        assert info.id == sid
        assert info.kinds == ("book",)
        assert {"search", "work", "catalog", "book_file"} <= info.capabilities
        assert "pages" not in info.capabilities
        assert info.rating_scheme is None
        assert "ar" in (info.languages or ())
    assert reg.info("archive").book_format == "pdf"
    assert reg.info("aco").book_format == "pdf"
    assert reg.info("openiti").book_format == "epub"
    reg.close()


def test_every_host_is_governed_and_within_caps(tmp_path: Path) -> None:
    reg = build_registry(Config(data_dir=tmp_path))
    hosts = {
        "archive": defaults.ARCHIVE_HOSTS,
        "openiti": defaults.OPENITI_HOSTS,
        "aco": defaults.ACO_HOSTS,
    }
    for sid in NEW:
        classes = reg.get(sid).host_classes
        assert ungoverned_probes(hosts[sid], classes) == []
        check_caps(sid, classes)
    names = {sid: {c.name for c in reg.get(sid).host_classes} for sid in NEW}
    assert names == {
        "archive": {"api", "covers", "download", "files"},
        "openiti": {"raw"},
        "aco": {"site", "files"},
    }
    reg.close()


def test_archive_licence_filter_is_declared() -> None:
    assert defaults.ARCHIVE_LICENSE_PATTERNS == ("creativecommons.org", "publicdomain")
    assert "inlibrary" in defaults.ARCHIVE_EXCLUDED_COLLECTIONS
    assert defaults.ARCHIVE_LANGUAGES == {"ar": "ara", "en": "eng"}
    assert defaults.SOURCE_DEFAULT_SETTINGS["archive"] == {}
    assert defaults.SOURCE_DEFAULT_SETTINGS["openiti"] == {}
    assert defaults.SOURCE_DEFAULT_SETTINGS["aco"] == {}
