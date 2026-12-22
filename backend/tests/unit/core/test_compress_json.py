"""CompressJson (api/middleware.py): whole JSON bodies only; pictures and streams pass through untouched."""

from __future__ import annotations

from collections.abc import Iterator

from fastapi import FastAPI
from fastapi.responses import JSONResponse, Response, StreamingResponse
from fastapi.testclient import TestClient

from oneshelf.api.middleware import CompressJson

BIG = {"items": ["chapter"] * 2000}


def client() -> TestClient:
    app = FastAPI()
    app.add_middleware(CompressJson)

    @app.get("/big")
    def big() -> Response:
        return JSONResponse(BIG)

    @app.get("/small")
    def small() -> Response:
        return JSONResponse({"ok": True})

    @app.get("/picture")
    def picture() -> Response:
        return Response(b"\xff\xd8" * 5000, media_type="image/jpeg")

    @app.get("/lines")
    def lines() -> Response:
        def go() -> Iterator[str]:
            yield from ["x" * 5000, "y"]

        return StreamingResponse(go(), media_type="application/x-ndjson")

    return TestClient(app)


def test_big_json_is_compressed_when_the_browser_takes_it() -> None:
    r = client().get("/big", headers={"accept-encoding": "gzip, deflate"})
    assert r.headers["content-encoding"] == "gzip" and r.json() == BIG
    assert int(r.headers["content-length"]) < 1000 and r.headers["vary"] == "accept-encoding"
    plain = client().get("/big", headers={"accept-encoding": "identity"})
    assert "content-encoding" not in plain.headers and plain.json() == BIG


def test_everything_else_is_untouched() -> None:
    c = client()
    for path in ("/small", "/picture", "/lines"):
        r = c.get(path, headers={"accept-encoding": "gzip"})
        assert r.status_code == 200 and "content-encoding" not in r.headers and r.content
