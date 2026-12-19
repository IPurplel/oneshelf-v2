import logging
import math

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import BaseModel, SecretStr

from oneshelf.core.errors import ApiError, install_error_handlers
from oneshelf.sources.base import SourceError, SourceErrorCode


class Body(BaseModel):
    name: str
    n: int
    pin: SecretStr


def make_client() -> TestClient:
    app = FastAPI()
    install_error_handlers(app)

    @app.get("/api/api-error")
    def api_error() -> None:
        raise ApiError(409, "PROGRESS_CONFLICT", "stale", current={"revision": 3})

    @app.get("/api/locked")
    def locked() -> None:
        raise ApiError(429, "PIN_LOCKED", "slow down", retry_after=12.3, profile_id="p1")

    @app.get("/api/src/{code}")
    def src(code: str, retry: float | None = None) -> None:
        raise SourceError(code, "internal detail host.example", retry_after=retry)  # type: ignore[arg-type]

    @app.post("/api/body")
    def body(b: Body) -> None:
        return None

    @app.get("/api/boom")
    def boom() -> None:
        raise RuntimeError("secret traceback text /home/user/x.py")

    return TestClient(app, raise_server_exceptions=False)


def test_api_error_problem_shape() -> None:
    r = make_client().get("/api/api-error")
    assert r.status_code == 409
    assert r.headers["content-type"].startswith("application/problem+json")
    body = r.json()
    assert body["type"] == "about:blank" and body["status"] == 409
    assert body["code"] == "PROGRESS_CONFLICT" and body["detail"] == "stale"
    assert body["title"] == "Conflict" and body["current"] == {"revision": 3}


def test_retry_after_in_body_and_header() -> None:
    r = make_client().get("/api/locked")
    assert r.status_code == 429
    assert r.json()["retry_after"] == pytest.approx(12.3)
    assert r.headers["retry-after"] == str(math.ceil(12.3))
    assert r.json()["profile_id"] == "p1"


@pytest.mark.parametrize(
    ("code", "status", "api_code"),
    [
        ("disabled", 409, "SOURCE_DISABLED"),
        ("robots_disallowed", 409, "ROBOTS_DISALLOWED"),
        ("rate_limited", 429, "SOURCE_RATE_LIMITED"),
        ("unavailable", 503, "SOURCE_UNAVAILABLE"),
        ("not_found", 404, "NOT_FOUND"),
        ("parse_error", 502, "SOURCE_FAILED"),
        ("forbidden_host", 502, "SOURCE_FAILED"),
        ("too_large", 502, "CONTENT_TOO_LARGE"),
        ("catalog_building", 503, "CATALOG_BUILDING"),
        ("capability", 409, "CAPABILITY_UNAVAILABLE"),
    ],
)
def test_every_source_error_code_maps(code: SourceErrorCode, status: int, api_code: str) -> None:
    r = make_client().get(f"/api/src/{code}")
    assert r.status_code == status
    assert r.json()["code"] == api_code
    assert "host.example" not in r.text  # upstream detail never leaks


def test_source_error_retry_after_propagates() -> None:
    r = make_client().get("/api/src/rate_limited", params={"retry": 7})
    assert r.json()["retry_after"] == 7 and r.headers["retry-after"] == "7"


def test_validation_lists_every_field_and_never_echoes_input() -> None:
    secret = "9138-secret-pin"
    r = make_client().post("/api/body", json={"n": "x", "pin": 5, "extra": secret, "name": secret + "!"})
    assert r.status_code == 422
    body = r.json()
    assert body["code"] == "VALIDATION_FAILED"
    locs = [tuple(e["loc"]) for e in body["errors"]]
    assert ("body", "n") in locs and ("body", "pin") in locs
    assert all(set(e) == {"loc", "msg"} for e in body["errors"])
    assert secret not in r.text


def test_unknown_api_route_is_not_found_problem() -> None:
    r = make_client().get("/api/nope")
    assert r.status_code == 404 and r.json()["code"] == "NOT_FOUND"
    assert r.headers["content-type"].startswith("application/problem+json")


def test_uncaught_exception_is_internal_without_traceback(caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level(logging.ERROR):
        r = make_client().get("/api/boom")
    assert r.status_code == 500 and r.json()["code"] == "INTERNAL"
    assert "traceback" not in r.text.lower() and "secret" not in r.text and "x.py" not in r.text
    correlation = r.json()["detail"]
    assert correlation and correlation in caplog.text  # id returned == id logged


def test_405_is_not_found_and_keeps_allow_header() -> None:
    r = make_client().post("/api/api-error")
    assert r.status_code == 405 and r.json()["code"] == "NOT_FOUND" and "allow" in r.headers


@pytest.mark.parametrize(
    ("status", "code"), [(400, "VALIDATION_FAILED"), (401, "INTERNAL"), (418, "INTERNAL")]
)
def test_other_http_exceptions_map_to_stable_codes(status: int, code: str) -> None:
    from starlette.exceptions import HTTPException

    app = FastAPI()
    install_error_handlers(app)

    @app.get("/api/x")
    def x() -> None:
        raise HTTPException(status, "raw server text")

    r = TestClient(app).get("/api/x")
    assert r.status_code == status and r.json()["code"] == code and "raw server text" not in r.text
