from __future__ import annotations

from pathlib import Path

from oneshelf.config import Config
from oneshelf.settings import defaults
from oneshelf.sources.registry import build_registry
from oneshelf.sources.search_cache import SearchCache, search_key


def test_build_registry_order_and_fake(tmp_path: Path) -> None:
    reg = build_registry(Config(data_dir=tmp_path))
    assert reg.ids() == list(defaults.SOURCE_ORDER)
    assert reg.info("mangadex").rating_scheme == "mangadex" and reg.info("gutenberg").rating_scheme is None
    with_fake = build_registry(Config(data_dir=tmp_path, fake_sources=True))
    assert with_fake.ids() == [*defaults.SOURCE_ORDER, "fake"]
    reg.close()


def test_arabic_sources_are_bound_to_a_governed_http_stack(tmp_path: Path) -> None:
    reg = build_registry(Config(data_dir=tmp_path))
    try:
        assert reg.get("3asq").status() == ("ok", None)
        assert reg.get("noorbook").status() == ("ok", None)
        hosts = {x for a in ("3asq", "noorbook") for c in reg.get(a).host_classes for x in c.hosts}
        assert "www.noor-book.com" in hosts
    finally:
        reg.close()


def test_noorbook_files_class_exists_only_with_file_hosts(tmp_path: Path) -> None:
    plain = build_registry(Config(data_dir=tmp_path))
    try:
        assert "book_file" not in plain.info("noorbook").capabilities
        assert not any(c.name == "files" for c in plain.get("noorbook").host_classes)
    finally:
        plain.close()
    with_files = build_registry(Config(data_dir=tmp_path, noorbook_file_hosts=("files.example.org",)))
    try:
        assert "book_file" in with_files.info("noorbook").capabilities
        assert any(
            c.name == "files" and "files.example.org" in c.hosts
            for c in with_files.get("noorbook").host_classes
        )
    finally:
        with_files.close()


def test_noorbook_file_hosts_env(tmp_path: Path) -> None:
    cfg = Config.from_env(
        {"ONESHELF_DATA_DIR": str(tmp_path), "ONESHELF_NOORBOOK_FILE_HOSTS": "a.example, B.example"}
    )
    assert cfg.noorbook_file_hosts == ("a.example", "b.example")


def test_ttl_and_lru() -> None:
    t = [0.0]
    c = SearchCache(ttl_s=10, max_entries=2, clock=lambda: t[0])
    k1, k2, k3 = (search_key("s", q, 1, [], None) for q in "abc")
    c.put(k1, 1)
    assert c.get(k1) == 1
    t[0] = 11
    assert c.get(k1) is None
    c.put(k1, 1)
    c.put(k2, 2)
    c.put(k3, 3)
    assert c.get(k1) is None and c.get(k2) == 2 and len(c) == 2


def test_key_normalisation_and_filter_dimension() -> None:
    a = search_key("s", "  Dungeon ", 1, ["en", "AR"], ["safe", "suggestive"])
    assert a == search_key("s", "dungeon", 1, ["ar", "en"], ["suggestive", "safe"])
    assert a != search_key("s", "dungeon", 1, ["ar", "en"], ["safe"])
    assert a != search_key("s", "dungeon", 2, ["ar", "en"], ["safe", "suggestive"])


def test_clear_source() -> None:
    c = SearchCache()
    c.put(search_key("a", "x", 1, [], None), 1)
    c.put(search_key("b", "x", 1, [], None), 2)
    c.clear_source("a")
    assert c.get(search_key("a", "x", 1, [], None)) is None
    assert c.get(search_key("b", "x", 1, [], None)) == 2
