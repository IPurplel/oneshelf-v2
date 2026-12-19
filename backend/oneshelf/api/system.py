"""E1 GET /api/health, E2 GET /api/ready (open)."""

from __future__ import annotations

import os
import sqlite3
from typing import cast

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse

from oneshelf import __version__
from oneshelf.api.deps import get_config, get_conn
from oneshelf.api.schemas import Health, Ready
from oneshelf.config import Config
from oneshelf.db.connection import LazyConnection
from oneshelf.db.migrate import schema_version

router = APIRouter()


@router.get("/health", response_model=Health)
def health(conn: LazyConnection = Depends(get_conn)) -> Health:
    return Health(version=__version__, schema_version=schema_version(cast(sqlite3.Connection, conn)))


@router.get("/ready", response_model=Ready, responses={503: {"model": Ready}})
def ready(request: Request, config: Config = Depends(get_config)) -> JSONResponse:
    """Readiness: migrations applied and the data directory writable (the cache scan/warm-up never gate it)."""
    if not getattr(request.app.state, "ready", False):
        return JSONResponse(Ready(ready=False, reason="starting").model_dump(), status_code=503)
    if not os.access(config.data_dir, os.W_OK):
        return JSONResponse(
            Ready(ready=False, reason="data directory is not writable").model_dump(), status_code=503
        )
    return JSONResponse(Ready(ready=True).model_dump(exclude_none=True))
