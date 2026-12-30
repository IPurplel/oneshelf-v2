"""Problem JSON errors (ARCHITECTURE 6, RFC 9457). Contract file."""

from __future__ import annotations

import logging
import math
import uuid
from collections.abc import Mapping
from http import HTTPStatus
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from oneshelf.sources.base import SourceError

log = logging.getLogger("oneshelf.errors")

PROBLEM_JSON = "application/problem+json"

# SourceError.code -> (HTTP status, API code); docs/plan/phase-1.md 3.2
SOURCE_ERROR_MAP: dict[str, tuple[int, str]] = {
    "disabled": (409, "SOURCE_DISABLED"),
    "robots_disallowed": (409, "ROBOTS_DISALLOWED"),
    "rate_limited": (429, "SOURCE_RATE_LIMITED"),
    "unavailable": (503, "SOURCE_UNAVAILABLE"),
    "not_found": (404, "NOT_FOUND"),
    "parse_error": (502, "SOURCE_FAILED"),
    "forbidden_host": (502, "SOURCE_FAILED"),
    "too_large": (502, "CONTENT_TOO_LARGE"),
    "catalog_building": (503, "CATALOG_BUILDING"),
    "capability": (409, "CAPABILITY_UNAVAILABLE"),
    "preempted": (
        503,
        "SOURCE_UNAVAILABLE",
    ),  # internal to the download engine; never expected to reach a route
}


class ApiError(Exception):
    def __init__(
        self,
        status: int,
        code: str,
        detail: str,
        *,
        headers: Mapping[str, str] | None = None,
        **extra: Any,
    ) -> None:
        super().__init__(f"{code}: {detail}")
        self.status = status
        self.code = code
        self.detail = detail
        self.headers = dict(headers or {})
        self.extra = extra


# ---- phase 3 (files): stable codes, plan 4.5 ----------------------------------------------------------
def storage_unavailable() -> ApiError:
    """INV-18: the content disk is not mounted; nothing was deleted."""
    return ApiError(503, "STORAGE_UNAVAILABLE", "storage unavailable")


def storage_full() -> ApiError:
    return ApiError(507, "STORAGE_FULL", "not enough free space")


def not_downloadable() -> ApiError:
    """E47 when every requested unit is skipped for source policy."""
    return ApiError(409, "NOT_DOWNLOADABLE", "these units cannot be downloaded")


def backup_running() -> ApiError:
    """E56 POST while a backup is already running."""
    return ApiError(409, "BACKUP_RUNNING", "a backup is already running")


def import_invalid(reason: str) -> ApiError:
    return ApiError(422, "IMPORT_INVALID", "the file cannot be imported", reason=reason)


def import_too_large() -> ApiError:
    return ApiError(413, "IMPORT_TOO_LARGE", "the file is too large")


def problem_response(
    status: int,
    code: str,
    detail: str,
    *,
    headers: Mapping[str, str] | None = None,
    **extra: Any,
) -> JSONResponse:
    try:
        title = HTTPStatus(status).phrase
    except ValueError:
        title = "Error"
    body: dict[str, Any] = {
        "type": "about:blank",
        "title": title,
        "status": status,
        "code": code,
        "detail": detail,
    }
    body.update({k: v for k, v in extra.items() if v is not None})
    out = dict(headers or {})
    retry = body.get("retry_after")
    if retry is not None and "Retry-After" not in out:
        out["Retry-After"] = str(max(0, math.ceil(float(retry))))
    return JSONResponse(body, status_code=status, headers=out, media_type=PROBLEM_JSON)


def problem_for(exc: Exception) -> JSONResponse:
    """The answer the handlers below give, for code that reports several outcomes in one response (E100, E101)."""
    if isinstance(exc, ApiError):
        return problem_response(exc.status, exc.code, exc.detail, headers=exc.headers, **exc.extra)
    if isinstance(exc, SourceError):
        status, code = SOURCE_ERROR_MAP.get(exc.code, (502, "SOURCE_FAILED"))
        detail = {"not_found": "not found", "disabled": "source disabled"}.get(
            exc.code, exc.code.replace("_", " ")
        )
        return problem_response(status, code, detail, retry_after=exc.retry_after, reason=exc.reason)
    correlation = uuid.uuid4().hex[:12]
    log.error("unhandled error %s", correlation, exc_info=exc)
    return problem_response(500, "INTERNAL", correlation)


def install_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(ApiError)
    async def _api(_: Request, exc: ApiError) -> JSONResponse:
        return problem_for(exc)

    @app.exception_handler(RequestValidationError)
    async def _validation(_: Request, exc: RequestValidationError) -> JSONResponse:
        errors = [{"loc": list(e.get("loc", ())), "msg": str(e.get("msg", "invalid"))} for e in exc.errors()]
        return problem_response(422, "VALIDATION_FAILED", "request validation failed", errors=errors)

    @app.exception_handler(SourceError)
    async def _source(_: Request, exc: SourceError) -> JSONResponse:
        return problem_for(exc)

    @app.exception_handler(StarletteHTTPException)
    async def _http(_: Request, exc: StarletteHTTPException) -> JSONResponse:
        # 404/405 (no such operation) read as "not found"; a malformed request is a validation failure; anything
        # else is an internal fault. Never the raw text of the exception.
        code = (
            "NOT_FOUND"
            if exc.status_code in (404, 405)
            else "VALIDATION_FAILED"
            if exc.status_code == 400
            else "INTERNAL"
        )
        detail = {"NOT_FOUND": "not found", "VALIDATION_FAILED": "bad request"}.get(code, "internal error")
        return problem_response(exc.status_code, code, detail, headers=getattr(exc, "headers", None))

    @app.exception_handler(Exception)
    async def _any(request: Request, exc: Exception) -> JSONResponse:
        correlation = uuid.uuid4().hex[:12]
        log.error("unhandled error %s on %s %s", correlation, request.method, request.url.path, exc_info=exc)
        return problem_response(500, "INTERNAL", correlation)
