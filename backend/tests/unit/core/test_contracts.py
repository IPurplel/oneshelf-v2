"""P0 contract logic that has no other home: catalog_read helpers, schemas + converters, settings_repo, config."""

import json
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from oneshelf.api import schemas
from oneshelf.config import Config
from oneshelf.library import catalog_read as cr
from oneshelf.profiles import settings_repo
from oneshelf.settings import defaults
from oneshelf.sources.registry import build_registry
from tests import factories

# ---- catalog_read ---------------------------------------------------------------------------


def test_rating_allowed_rules() -> None:
    allowed = frozenset({"safe", "suggestive"})
    assert cr.rating_allowed("safe", allowed)
    assert not cr.rating_allowed("erotica", allowed)
    assert cr.rating_allowed(None, allowed)  # unrated is always allowed (INV-5)
    assert cr.rating_allowed("pornographic", None)  # source not filtered


def test_rating_sql_filters_real_rows(conn: Any) -> None:
    safe = factories.make_work(conn, content_rating="safe")
    sug = factories.make_work(conn, content_rating="suggestive")
    ero = factories.make_work(conn, content_rating="erotica")
    unrated = factories.make_work(conn, content_rating=None)
    sql, params = cr.rating_sql(frozenset({"safe", "suggestive"}))
    got = {r["id"] for r in conn.execute(f"SELECT w.id FROM works w WHERE {sql}", params)}  # noqa: S608
    assert got == {safe.id, sug.id, unrated.id} and ero.id not in got
    assert cr.rating_sql(None) == ("1=1", [])
    sql0, p0 = cr.rating_sql(frozenset())
    assert {r["id"] for r in conn.execute(f"SELECT w.id FROM works w WHERE {sql0}", p0)} == {unrated.id}  # noqa: S608
    sql_a, pa = cr.rating_sql(frozenset({"erotica"}), alias="x")
    assert sql_a.startswith("(x.content_rating") and pa == ["erotica"]


@pytest.mark.parametrize(
    ("direction", "ctype", "want"),
    [
        ("auto", "manga", "rtl"),
        ("auto", "manhwa", "vertical"),
        ("auto", "manhua", "vertical"),
        ("auto", "book", "ltr"),
        ("auto", "comic", "ltr"),
        ("auto", "unknown", "ltr"),
        ("ltr", "manga", "ltr"),
        ("rtl", "book", "rtl"),
        ("vertical", "manga", "vertical"),
    ],
)
def test_effective_direction(direction: str, ctype: str, want: str) -> None:
    assert cr.effective_direction(direction, ctype) == want


def test_cover_id_is_stable_32_hex() -> None:
    a = cr.cover_id_for("mangadex", "https://x/y.jpg")
    assert a == cr.cover_id_for("mangadex", "https://x/y.jpg") and len(a) == 32
    assert a != cr.cover_id_for("3asq", "https://x/y.jpg")
    int(a, 16)


def test_catalog_readers_roundtrip(conn: Any) -> None:
    work = factories.make_work(conn, title="W", content_type="manhwa")
    track = factories.make_track(conn, work.id, cover_url="https://x/c.png", reading_direction="auto")
    units = factories.make_units(conn, track.id, 3, groups=("G",))
    assert cr.get_work(conn, work.id) == work and cr.get_work(conn, "nope") is None
    assert [t.id for t in cr.list_tracks(conn, work.id)] == [track.id]
    assert cr.get_track(conn, track.id) == track and cr.get_unit(conn, units[0].id) == units[0]
    assert [u.id for u in cr.list_units(conn, track.id)] == [u.id for u in units]
    assert cr.count_units(conn, track.id) == 3 and units[0].groups == ("G",)
    t = schemas.track_schema(track, work.content_type, 3)
    assert t.reading_direction == "vertical" and t.cover_id == cr.cover_id_for("fake", "https://x/c.png")
    assert t.catalog.unit_count == 3 and not t.catalog.refreshing and not t.catalog.complete
    u = schemas.unit_schema(units[1])
    assert u.order == 1.0 and u.missing is False and u.groups == ["G"] and u.number == "2"
    w = schemas.work_summary(work, "cov")
    assert w.cover_id == "cov" and w.content_type == "manhwa"


def test_unit_schema_missing_flag(conn: Any) -> None:
    work = factories.make_work(conn)
    track = factories.make_track(conn, work.id)
    unit = factories.make_units(conn, track.id, 1)[0]
    conn.execute("UPDATE units SET missing_since='2026-01-01T00:00:00.000Z' WHERE id=?", (unit.id,))
    assert schemas.unit_schema(cr.get_unit(conn, unit.id)).missing is True  # type: ignore[arg-type]


# ---- schemas --------------------------------------------------------------------------------


def test_content_filter_normalises_and_validates() -> None:
    assert schemas.ContentFilter(mangadex=["suggestive", "safe", "safe"]).mangadex == ["safe", "suggestive"]
    assert schemas.ContentFilter(mangadex=["pornographic", "erotica"]).mangadex == ["erotica", "pornographic"]
    for bad in ([], ["adult"]):
        with pytest.raises(ValidationError):
            schemas.ContentFilter(mangadex=bad)  # type: ignore[arg-type]
    with pytest.raises(ValidationError):
        schemas.ContentFilter.model_validate({"mangadex": ["safe"], "other": ["x"]})


def test_pin_fields_are_secret_normalised_and_never_echoed() -> None:
    pin = factories.random_pin(6)
    arabic = pin.translate(str.maketrans("0123456789", "٠١٢٣٤٥٦٧٨٩"))
    req = schemas.SetupRequest(name="Me", avatar="M", color="forest", pin=arabic)  # type: ignore[arg-type]
    assert req.pin.get_secret_value() == pin
    assert pin not in repr(req) and pin not in req.model_dump_json()
    with pytest.raises(ValidationError) as e:
        schemas.PinChange(current_pin="12", new_pin="987654")  # type: ignore[arg-type]
    assert "12" not in str(e.value.errors()[0]["msg"])
    with pytest.raises(ValidationError):
        schemas.SetupRequest(name="Me", avatar="M", color="forest")  # type: ignore[call-arg]


def test_profile_models_enforce_enums_and_lengths() -> None:
    with pytest.raises(ValidationError):
        schemas.ProfileCreate(name="x", avatar="a", color="red")  # type: ignore[arg-type]
    with pytest.raises(ValidationError):
        schemas.ProfileCreate(name="", avatar="a", color="sky")
    with pytest.raises(ValidationError):
        schemas.SessionSelect(profile_id="p", client_label="x" * 41)
    assert schemas.ProfileUpdate().model_dump(exclude_unset=True) == {}


def test_locator_union_and_bounds() -> None:
    ok = schemas.ProgressWrite.model_validate(
        {
            "base_revision": 0,
            "locator": {"type": "pages", "page_index": 2, "page_count": 3},
            "fraction": 0.5,
            "client_id": "c",
        }
    )
    assert ok.locator.type == "pages"
    epub = {"type": "epub", "spine_index": 1, "progression": 0.4, "spine_count": 3}
    assert (
        schemas.ProgressWrite.model_validate(
            {"base_revision": 1, "locator": epub, "fraction": 0.2, "client_id": "c"}
        ).locator.type
        == "epub"
    )
    for bad_loc in (
        {"type": "pages", "page_index": 3, "page_count": 3},
        {"type": "pages", "page_index": -1, "page_count": 3},
        {"type": "epub", "spine_index": 0, "progression": 1.5, "spine_count": 2},
        {"type": "video"},
    ):
        with pytest.raises(ValidationError):
            schemas.ProgressWrite.model_validate(
                {"base_revision": 0, "locator": bad_loc, "fraction": 0.1, "client_id": "c"}
            )
    with pytest.raises(ValidationError):
        schemas.ProgressWrite.model_validate(
            {"base_revision": 0, "locator": epub, "fraction": 1.1, "client_id": "c"}
        )


def test_problem_model_accepts_progress_conflict_body() -> None:
    p = schemas.Problem.model_validate(
        {
            "type": "about:blank",
            "title": "Conflict",
            "status": 409,
            "code": "PROGRESS_CONFLICT",
            "detail": "stale",
            "current": {"unit_id": "u", "work_id": "w", "state": "partial", "revision": 2, "locator": None},
        }
    )
    assert p.current is not None and p.current.revision == 2


def test_profile_schema_never_exposes_pin_material(conn: Any) -> None:
    owner = factories.make_profile(conn, is_owner=True)
    dumped = schemas.profile_schema(owner).model_dump()
    assert dumped["has_pin"] is True and not any("hash" in k or k == "pin" for k in dumped)


# ---- settings_repo ---------------------------------------------------------------------------


def test_content_filter_default_stored_and_scheme_none(conn: Any) -> None:
    p = factories.make_profile(conn)
    assert settings_repo.get_content_filter(conn, p.id).mangadex == ["safe", "suggestive"]
    assert settings_repo.allowed_ratings(conn, p.id, "mangadex") == frozenset({"safe", "suggestive"})
    assert settings_repo.allowed_ratings(conn, p.id, None) is None  # unrated source: no filtering
    conn.execute(
        "INSERT INTO profile_settings(profile_id,key,value_json,updated_at) VALUES (?,?,?,?)",
        (p.id, "content_filter", json.dumps({"mangadex": ["erotica", "safe"]}), "2026-01-01T00:00:00.000Z"),
    )
    assert settings_repo.get_content_filter(conn, p.id).mangadex == ["safe", "erotica"]
    assert settings_repo.allowed_ratings(conn, p.id, "mangadex") == frozenset({"safe", "erotica"})
    other = factories.make_profile(conn)
    assert settings_repo.allowed_ratings(conn, other.id, "mangadex") == frozenset({"safe", "suggestive"})


def test_corrupt_stored_filter_falls_back_to_default(conn: Any) -> None:
    p = factories.make_profile(conn)
    conn.execute(
        "INSERT INTO profile_settings(profile_id,key,value_json,updated_at) VALUES (?,?,?,?)",
        (p.id, "content_filter", '{"mangadex": []}', "2026-01-01T00:00:00.000Z"),
    )
    assert settings_repo.get_content_filter(conn, p.id).mangadex == ["safe", "suggestive"]


# ---- config and registry ----------------------------------------------------------------------


def test_config_from_env(tmp_path: Path) -> None:
    cfg = Config.from_env(
        {
            "ONESHELF_DATA_DIR": str(tmp_path / "d"),
            "ONESHELF_CACHE_DIR": str(tmp_path / "hdd2"),
            "ONESHELF_RAM_CACHE_MIB": "512",
            "ONESHELF_PORT": "9000",
            "ONESHELF_TRUSTED_NETWORKS": "10.0.0.0/8, 192.168.0.0/16",
            "ONESHELF_ALLOWED_HOSTS": "Shelf.lan",
            "ONESHELF_FAKE_SOURCES": "1",
            "ONESHELF_PDF_RENDER_WORKERS": "3",
            "ONESHELF_HTTP_TRUST_ENV": "true",
        }
    )
    assert cfg.db_path == tmp_path / "d" / "oneshelf.db" and cfg.cache_dir == tmp_path / "hdd2"
    assert cfg.snapshots_dir == tmp_path / "d" / "snapshots" and cfg.sources_dir == tmp_path / "d" / "sources"
    assert cfg.ram_cache_bytes == 512 * 2**20 and cfg.port == 9000 and cfg.fake_sources and cfg.http_trust_env
    assert [str(n) for n in cfg.trusted_networks] == ["10.0.0.0/8", "192.168.0.0/16"]
    assert cfg.allowed_hosts == ("shelf.lan",) and cfg.pdf_render_workers == 3


def test_config_defaults_and_ram_cache_zero() -> None:
    cfg = Config.from_env({})
    assert cfg.ram_cache_bytes == defaults.RAM_CACHE_MAX_BYTES and cfg.port == 8420 and not cfg.fake_sources
    assert Config.from_env({"ONESHELF_RAM_CACHE_MIB": "0"}).ram_cache_bytes == 0


def test_config_has_no_pin_setting() -> None:
    assert not [f for f in Config.__dataclass_fields__ if "pin" in f.lower()]
    assert Config.from_env({"ONESHELF_PIN": "1234", "ONESHELF_OWNER_PIN": "1234"}) == Config.from_env({})


def test_build_registry_stub(config: Config) -> None:
    # P2a replaced the P0 stub: every phase-1 source in SOURCE_ORDER, the fake one only on request
    assert build_registry(config).ids() == ["mangadex", "3asq", "noorbook", "gutenberg"]
    from dataclasses import replace

    reg = build_registry(replace(config, fake_sources=True))
    assert reg.ids() == ["mangadex", "3asq", "noorbook", "gutenberg", "fake"]


def test_unbound_arabic_adapters_report_unavailable_and_refuse() -> None:
    # P2b replaced the P0 stubs; an adapter with no HTTP client bound still reports unavailable and refuses.
    from oneshelf.sources.base import SourceError
    from oneshelf.sources.noorbook import NoorBookAdapter
    from oneshelf.sources.threeasq import ThreeAsqAdapter

    for cls in (ThreeAsqAdapter, NoorBookAdapter):
        a = cls()
        assert a.status() == ("unavailable", "no HTTP client bound")
        with pytest.raises(SourceError) as e:
            a.get_work("x")
        assert e.value.code in ("unavailable", "not_found")
