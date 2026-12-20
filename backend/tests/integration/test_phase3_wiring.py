"""P3-0 wiring: the app boots on the stubs, the local source is registered, routers exist, SourceInfo.downloads."""

from __future__ import annotations

from fastapi import APIRouter
from fastapi.testclient import TestClient

from oneshelf.api import backups, downloads, imports, storage
from oneshelf.api.deps import get_conn  # noqa: F401  (deps module imports cleanly with the new providers)
from oneshelf.config import Config
from oneshelf.files import household_repo
from oneshelf.files.local_index import LocalIndex
from oneshelf.sources.base import SourceError
from oneshelf.sources.local import LocalAdapter, LocalTitles
from oneshelf.sources.registry import build_registry


def test_the_app_boots_with_the_stubs_and_exposes_the_local_index(client: TestClient) -> None:
    assert client.get("/api/ready").status_code == 200
    app = client.app
    assert isinstance(app.state.local_index, LocalIndex)  # type: ignore[attr-defined]
    assert isinstance(app.state.local_titles, LocalTitles)  # type: ignore[attr-defined]
    assert app.state.local_index.count(["nothing"]) == 0  # type: ignore[attr-defined]


def test_the_new_routers_exist() -> None:
    for module in (downloads, storage, imports, backups):
        assert isinstance(module.router, APIRouter)


def test_the_real_registry_registers_the_local_source_last(config: Config) -> None:
    reg = build_registry(config)
    try:
        assert reg.ids()[-1] == "local"
        info = reg.info("local")
        assert info.name == "ملفاتي · My files"
        assert info.kinds == ("manga", "comic", "book")
        assert info.capabilities == {"search", "work", "catalog"}
        assert info.rating_scheme is None and reg.get("local").host_classes == ()
        assert reg.get("local").status() == ("ok", None)
    finally:
        reg.close()


def test_local_adapter_stub_has_no_network_capability() -> None:
    a = LocalAdapter(LocalIndex(), LocalTitles())
    assert a.search("x", 1, languages=["en"]).items == ()
    import pytest

    for call in (lambda: a.page_descriptor("k", ticket=None), lambda: a.book_file("k")):  # type: ignore[arg-type]
        with pytest.raises(SourceError) as e:
            call()
        assert e.value.code == "capability"


def test_source_info_reports_the_download_policy(client: TestClient, conn, owner, as_profile) -> None:  # type: ignore[no-untyped-def]
    as_profile(client, owner, pin_verified_at="2026-01-01T00:00:00.000Z")
    fake = next(s for s in client.get("/api/sources").json()["items"] if s["id"] == "fake")
    assert fake["downloads"] == "allowed"
    household_repo.put_files_settings(conn, household_repo.FilesSettings(source_downloads={"fake": False}))
    fake = next(s for s in client.get("/api/sources").json()["items"] if s["id"] == "fake")
    assert fake["downloads"] == "off"


def test_download_policy_values() -> None:
    s = household_repo.FilesSettings(source_downloads={"webtoon": True})
    assert household_repo.download_policy(s, "webtoon") == "never"
    assert household_repo.download_policy(s, "tapas") == "never"
    assert household_repo.download_policy(s, "noorbook") == "off"
    assert household_repo.download_policy(s, "mangadex") == "allowed"
