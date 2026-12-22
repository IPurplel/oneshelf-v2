import gzip
from pathlib import Path

from fastapi.testclient import TestClient

from oneshelf import __version__
from oneshelf.app import create_app
from oneshelf.config import Config
from oneshelf.db import migrate as migrate_mod
from oneshelf.reader.pdf import PoolPdfRenderer
from oneshelf.reader.pdf_types import FakePdfRenderer, PdfError
from oneshelf.sources.registry_core import SimpleRegistry

MIGRATIONS = Path(migrate_mod.__file__).parent / "migrations"


def test_health(client: TestClient) -> None:
    r = client.get("/api/health")
    assert r.status_code == 200
    # the newest migration on disk, so each phase's migration needs no edit here
    latest = max(int(f.name[:4]) for f in MIGRATIONS.glob("[0-9][0-9][0-9][0-9]_*.sql"))
    assert r.json() == {"status": "ok", "version": __version__, "schema_version": latest}


def test_ready_true_after_startup(client: TestClient) -> None:
    r = client.get("/api/ready")
    assert r.status_code == 200 and r.json() == {"ready": True}


def test_ready_false_before_startup(config: Config) -> None:
    app = create_app(config, registry=SimpleRegistry([]))
    r = TestClient(app, base_url="http://127.0.0.1", client=("127.0.0.1", 1)).get("/api/ready")  # no lifespan
    assert r.status_code == 503 and r.json() == {"ready": False, "reason": "starting"}


def test_unknown_api_route_is_problem_json(client: TestClient) -> None:
    r = client.get("/api/nope")
    assert r.status_code == 404 and r.json()["code"] == "NOT_FOUND"
    assert r.headers["content-type"].startswith("application/problem+json")
    assert client.post("/api/nope").json()["code"] == "NOT_FOUND"


def test_startup_creates_directories_and_sources_rows(client: TestClient, config: Config, conn) -> None:  # type: ignore[no-untyped-def]
    assert config.db_path.is_file() and config.snapshots_dir.is_dir() and config.sources_dir.is_dir()
    assert [r["id"] for r in conn.execute("SELECT id FROM sources")] == ["fake"]


def spa_app(tmp_path: Path, config: Config) -> TestClient:
    web = tmp_path / "web"
    (web / "assets").mkdir(parents=True)
    (web / "index.html").write_text("<!doctype html><title>OneShelf</title>")
    (web / "assets" / "app.js").write_text("console.log(1)")
    (tmp_path / "secret.txt").write_text("secret")
    cfg = Config(data_dir=config.data_dir, web_dir=web, ram_cache_bytes=2**20)
    return TestClient(
        create_app(cfg, registry=SimpleRegistry([])), base_url="http://127.0.0.1", client=("127.0.0.1", 1)
    )


def test_spa_fallback_serves_index_for_client_routes_but_not_for_api(tmp_path: Path, config: Config) -> None:
    with spa_app(tmp_path, config) as c:
        r = c.get("/shelf")
        assert (
            r.status_code == 200
            and "<title>OneShelf</title>" in r.text
            and r.headers["content-type"].startswith("text/html")
        )
        assert c.get("/works/abc").text == r.text
        api = c.get("/api/nope")
        assert api.status_code == 404 and api.json()["code"] == "NOT_FOUND"
        assert c.get("/api/health").json()["status"] == "ok"
        asset = c.get("/assets/app.js")
        assert asset.status_code == 200 and "immutable" in asset.headers["cache-control"]


def test_spa_responses_cannot_be_framed_or_sniffed(tmp_path: Path, config: Config) -> None:
    with spa_app(tmp_path, config) as c:
        for path in ("/shelf", "/assets/app.js"):
            h = c.get(path).headers
            assert h["x-content-type-options"] == "nosniff"
            assert h["content-security-policy"] == "frame-ancestors 'self'"
            assert h["x-frame-options"] == "SAMEORIGIN"


def test_spa_assets_go_out_as_the_gz_the_build_wrote(tmp_path: Path, config: Config) -> None:
    with spa_app(tmp_path, config) as c:
        source = b"console.log('packed')" * 100
        (tmp_path / "web" / "assets" / "main.js").write_bytes(source)
        (tmp_path / "web" / "assets" / "main.js.gz").write_bytes(gzip.compress(source))
        packed = c.get("/assets/main.js", headers={"accept-encoding": "gzip"})
        assert packed.headers["content-encoding"] == "gzip" and packed.content == source
        assert int(packed.headers["content-length"]) < len(source)
        assert (
            "javascript" in packed.headers["content-type"] and "immutable" in packed.headers["cache-control"]
        )
        plain = c.get("/assets/main.js", headers={"accept-encoding": "identity"})
        assert "content-encoding" not in plain.headers and plain.content == source
        assert packed.headers["vary"] == plain.headers["vary"] == "Accept-Encoding"
        (tmp_path / "web" / "assets" / "main.js").unlink()  # the second answer needs no disk
        assert c.get("/assets/main.js").content == source


def test_spa_does_not_escape_the_web_dir(tmp_path: Path, config: Config) -> None:
    with spa_app(tmp_path, config) as c:
        for probe in ("/..%2fsecret.txt", "/%2e%2e/secret.txt", "/assets/../../secret.txt"):
            assert "secret" not in c.get(probe).text


def test_pdf_renderer_is_wired_by_default(client: TestClient) -> None:
    assert isinstance(client.app.state.pdf_renderer, PoolPdfRenderer)  # type: ignore[attr-defined]
    assert client.app.state.fetcher.pdf_renderer is client.app.state.pdf_renderer  # type: ignore[attr-defined]


def test_injected_pdf_renderer_is_used_and_closed(config: Config) -> None:
    fake = FakePdfRenderer()
    app = create_app(config, registry=SimpleRegistry([]), pdf_renderer=fake)
    with TestClient(app, base_url="http://127.0.0.1", client=("127.0.0.1", 1)):
        assert app.state.pdf_renderer is fake
        assert app.state.fetcher.pdf_renderer is fake
        assert not fake.closed
    assert fake.closed


def test_get_pdf_renderer_dependency(client: TestClient) -> None:
    from starlette.requests import Request

    from oneshelf.api.deps import get_pdf_renderer

    req = Request({"type": "http", "app": client.app, "headers": []})
    assert get_pdf_renderer(req) is client.app.state.pdf_renderer  # type: ignore[attr-defined]


def test_pool_pdf_renderer_refuses_a_missing_file() -> None:
    import pytest

    r = PoolPdfRenderer(workers=1)
    with pytest.raises(PdfError, match="invalid"):
        r.info(Path("x.pdf"))
    r.close()
