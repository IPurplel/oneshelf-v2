"""Phase-3 shared contracts (P3-0): defaults, config, error codes, schemas, classify_unit, stubs."""

from __future__ import annotations

from pathlib import Path
from typing import get_args

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from oneshelf.api import schemas
from oneshelf.config import Config
from oneshelf.core import errors
from oneshelf.core.errors import install_error_handlers
from oneshelf.settings import defaults
from oneshelf.sources.base import Priority, SourceError, SourceErrorCode, Ticket

KiB, MiB, GiB = defaults.KiB, defaults.MiB, defaults.GiB


def test_phase3_defaults_match_the_plan() -> None:
    d = defaults
    assert (d.ROOT_MARKER_NAME, d.ROOT_RECHECK_S) == (".oneshelf-root", 60)
    assert (d.CONTENT_LIBRARY_DIR, d.CONTENT_STAGING_DIR, d.BACKUP_DEFAULT_SUBDIR) == (
        "library",
        ".oneshelf/staging",
        ".oneshelf/backups",
    )
    assert 20 * GiB == d.CONTENT_MIN_FREE_BYTES_DEFAULT and d.PATH_COMPONENT_MAX_BYTES == 120
    assert (d.DOWNLOAD_WORKERS, d.DOWNLOAD_MAX_RUNNING_PER_SOURCE, d.DOWNLOAD_REQUEST_MAX_UNITS) == (
        2,
        1,
        500,
    )
    assert (d.DOWNLOAD_RETRY_BASE_S, d.DOWNLOAD_RETRY_MAX_S, d.DOWNLOAD_MAX_ATTEMPTS) == (60, 6 * 3600, 8)
    assert (30, 256 * KiB) == (d.DOWNLOAD_PREEMPT_BACKOFF_S, d.DOWNLOAD_CHUNK_BYTES)
    assert d.DOWNLOAD_JOB_RETENTION_S == 7 * 86400
    assert d.DOWNLOADS_NEVER == ("webtoon", "tapas")
    assert d.SOURCE_DOWNLOADS_DEFAULT == {
        "mangadex": True,
        "gutenberg": True,
        "3asq": True,
        "noorbook": False,
        "safahat": True,
        "arxiv": True,
        "standardebooks": True,
        "archive": True,
        "openiti": True,
        "aco": True,
        "peppercarrot": True,
        "openstax": True,
        "siyavula": True,
        "factbook": True,
        "nasa": True,
        "mitocw": True,
        "tomorrows": True,
        "dadd": True,
        "enwikisource": True,
        "arwikibooks": True,
        "arwikiquote": True,
        "enwikibooks": True,
        "enwikiquote": True,
        "arwikiversity": True,
        "enwikiversity": True,
        "storybooks": True,
        "letsread": True,
        "aozora": True,
        "ebookslibres": True,
        "wolnelektury": True,
        "ganjoor": True,
        "blackjack": True,
        "eswikisource": True,
        "dewikisource": True,
        "itwikisource": True,
        "fawikisource": True,
        "trwikisource": True,
        "urwikisource": True,
        "grisebouille": True,
        "mimieunice": True,
        "wikisource": True,
        "oapen": True,
        "fadedpage": True,
        "xkcd": True,
        "sandraandwoo": True,
        "dieselsweeties": True,
        "positivenegatives": True,
        "local": False,
        "fake": True,
        "greentea": True,
    }
    assert d.AUTO_DOWNLOAD_MAX_NEXT == 3
    assert (2 * GiB, 2000, 4000, 100) == (
        d.CBZ_MAX_BYTES,
        d.CBZ_MAX_PAGES,
        d.CBZ_MAX_ENTRIES,
        d.CBZ_MAX_RATIO,
    )
    assert d.IMPORT_MAX_BYTES == {"cbz": d.CBZ_MAX_BYTES, "epub": d.BOOK_MAX_BYTES, "pdf": d.PDF_MAX_BYTES}
    assert d.IMPORT_NAME_MAX_CHARS == 200 and d.LOCAL_OPEN_HANDLES == 8
    assert (d.BACKUP_TIME_DEFAULT, d.BACKUP_KEEP_DAILY_DEFAULT, d.BACKUP_KEEP_WEEKLY_DEFAULT) == (
        "04:30",
        7,
        4,
    )
    assert (d.BACKUP_STEP_PAGES, d.BACKUP_STEP_SLEEP_S, d.BACKUP_CATCH_UP_DELAY_S) == (1024, 0.02, 600)
    assert (d.TARGET_LOCAL_RAM_OPEN_MS, d.TARGET_LOCAL_DISK_OPEN_MS, d.TARGET_LOCAL_EPUB_FIRST_OPEN_MS) == (
        150,
        400,
        1000,
    )
    assert (d.TARGET_PREEMPT_MS, d.TARGET_BACKUP_WRITE_STALL_MS, d.TARGET_LOCAL_INDEX_LOAD_MS) == (
        500,
        250,
        150,
    )


def test_every_download_default_names_a_known_source_and_the_never_list_is_not_defaulted() -> None:
    assert set(defaults.SOURCE_DOWNLOADS_DEFAULT) <= {*defaults.SOURCE_ORDER, "fake"}
    assert not set(defaults.DOWNLOADS_NEVER) & set(defaults.SOURCE_DOWNLOADS_DEFAULT)


def test_local_is_a_registered_source_last() -> None:
    assert defaults.SOURCE_ORDER[-1] == "local"


def test_config_content_and_backup_dirs(tmp_path: Path) -> None:
    c = Config(data_dir=tmp_path / "d")
    assert c.content_dir == tmp_path / "d" / "content"
    assert c.backup_dir == tmp_path / "d" / "content" / ".oneshelf" / "backups"
    env = {
        "ONESHELF_DATA_DIR": str(tmp_path / "d"),
        "ONESHELF_CONTENT_DIR": str(tmp_path / "c"),
    }
    c2 = Config.from_env(env)
    assert c2.content_dir == tmp_path / "c" and c2.backup_dir == tmp_path / "c" / ".oneshelf" / "backups"
    c3 = Config.from_env({**env, "ONESHELF_BACKUP_DIR": str(tmp_path / "b")})
    assert c3.backup_dir == tmp_path / "b"


def _client(raiser: object) -> TestClient:
    app = FastAPI()
    install_error_handlers(app)

    @app.get("/x")
    def route() -> None:
        raise raiser  # type: ignore[misc]

    return TestClient(app, raise_server_exceptions=False)


@pytest.mark.parametrize(
    ("exc", "status", "code"),
    [
        (errors.storage_unavailable(), 503, "STORAGE_UNAVAILABLE"),
        (errors.storage_full(), 507, "STORAGE_FULL"),
        (errors.not_downloadable(), 409, "NOT_DOWNLOADABLE"),
        (errors.import_invalid("no_images"), 422, "IMPORT_INVALID"),
        (errors.import_too_large(), 413, "IMPORT_TOO_LARGE"),
        (errors.backup_running(), 409, "BACKUP_RUNNING"),
    ],
)
def test_new_error_codes_are_problem_json(exc: Exception, status: int, code: str) -> None:
    r = _client(exc).get("/x")
    assert r.status_code == status and r.json()["code"] == code
    assert r.headers["content-type"].startswith("application/problem+json")


def test_import_invalid_carries_its_reason() -> None:
    assert _client(errors.import_invalid("encrypted")).get("/x").json()["reason"] == "encrypted"


def test_error_codes_are_in_the_schema_literal() -> None:
    codes = set(get_args(schemas.ErrorCode))
    assert {
        "STORAGE_UNAVAILABLE",
        "STORAGE_FULL",
        "NOT_DOWNLOADABLE",
        "IMPORT_INVALID",
        "IMPORT_TOO_LARGE",
    } <= codes
    assert "reason" in schemas.Problem.model_fields


def test_the_preempted_source_error_is_mapped_but_never_leaves_as_its_own_code() -> None:
    assert "preempted" in get_args(SourceErrorCode)
    status, code = errors.SOURCE_ERROR_MAP["preempted"]
    assert status == 503 and code == "SOURCE_UNAVAILABLE"
    assert SourceError("preempted").code == "preempted"


def test_additive_schema_fields_have_safe_defaults() -> None:
    u = schemas.Unit.model_fields
    assert u["local"].default == "none"
    assert schemas.Track.model_fields["local_units"].default == 0
    assert schemas.ReaderContext.model_fields["local"].default is False
    assert schemas.SourceInfo.model_fields["downloads"].default == "off"
    assert schemas.AutoDownloadSettings(next_units=3).next_units == 3
    with pytest.raises(ValueError):
        schemas.AutoDownloadSettings(next_units=4)
    assert schemas.ProfileSettings.model_fields["auto_download"] is not None


def test_ticket_preemptible_is_background_only() -> None:
    assert Ticket(Priority.BACKGROUND, preemptible=True).preemptible is True
    with pytest.raises(AssertionError):
        Ticket(Priority.NEAR, preemptible=True)
