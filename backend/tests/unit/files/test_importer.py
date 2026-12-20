"""P3-4: ``run_import`` over the FakeContentStore. Hostile files leave no file and no rows (Review Focus 3)."""

from __future__ import annotations

import importlib
import sqlite3
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from oneshelf.config import Config
from oneshelf.core.caches import Caches, build_caches
from oneshelf.files import importer, jobs_repo
from oneshelf.files.cbz import ComicInfo
from oneshelf.files.jobs_repo import JobRow
from oneshelf.files.local_index import LocalIndex
from oneshelf.library import catalog_read
from oneshelf.reader.pdf import PoolPdfRenderer
from oneshelf.reader.pdf_types import FakePdfRenderer, PdfRenderer
from oneshelf.sources.local import LocalTitles
from tests.fakes.content_store import FakeContentStore

build: Any = importlib.import_module("tests.fixtures.import.build")  # "import" is a keyword: no plain import


class Env:
    def __init__(self, db: sqlite3.Connection, tmp: Path, renderer: PdfRenderer) -> None:
        self.db = db
        self.index = LocalIndex()
        self.store = FakeContentStore(tmp / "content", self.index)
        self.titles = LocalTitles()
        self.caches: Caches = build_caches(Config(data_dir=tmp / "data"))
        self.renderer = renderer

    def upload(self, data: bytes, name: str, **meta: Any) -> JobRow:
        fmt = meta.pop("type", name.rsplit(".", 1)[-1])
        job = jobs_repo.insert_import(self.db, None, {"name": name, "type": fmt, "size": len(data), **meta})
        (self.store.staging_dir(job.id) / "upload.part").write_bytes(data)
        return job

    def run(self, job: JobRow) -> JobRow:
        return importer.run_import(
            self.db,
            job,
            store=self.store,
            local_index=self.index,
            titles=self.titles,
            caches=self.caches,
            renderer=self.renderer,
        )

    def counts(self) -> dict[str, int]:
        return {
            t: self.db.execute(f"SELECT count(*) FROM {t}").fetchone()[0]  # noqa: S608
            for t in ("works", "tracks", "units", "local_files")
        }


@pytest.fixture(scope="module")
def real_renderer() -> Iterator[PoolPdfRenderer]:
    r = PoolPdfRenderer(workers=1)
    yield r
    r.close()


@pytest.fixture
def env(db: sqlite3.Connection, tmp_path: Path) -> Env:
    return Env(db, tmp_path, FakePdfRenderer())


@pytest.fixture
def pdf_env(db: sqlite3.Connection, tmp_path: Path, real_renderer: PoolPdfRenderer) -> Env:
    return Env(db, tmp_path, real_renderer)


def test_cbz_with_comic_info_creates_work_track_unit_and_file(env: Env) -> None:
    info = ComicInfo(title="Ch 1", series="الكتاب الأول", number="1", language_iso="ar", manga_rtl=True)
    job = env.run(env.upload(build.cbz(3, info=info), "vol1.cbz"))
    assert job.state == "done" and job.unit_id
    entry = env.index.get(job.unit_id)
    assert entry is not None and entry.format == "cbz" and entry.page_count == 3
    assert entry.origin == "import" and entry.rel_path.startswith("library/local/")
    unit = catalog_read.get_unit(env.db, job.unit_id)
    track = catalog_read.get_track(env.db, unit.track_id)  # type: ignore[union-attr]
    work = catalog_read.get_work(env.db, track.work_id)  # type: ignore[union-attr]
    assert work.title == "الكتاب الأول" and work.content_type == "manga"  # type: ignore[union-attr]
    assert track.source_id == "local" and track.source_key.startswith("local:")  # type: ignore[union-attr]
    assert track.reading_direction == "rtl" and track.language == "ar"  # type: ignore[union-attr]
    assert unit.number == "1" and unit.title == "Ch 1" and unit.page_count == 3  # type: ignore[union-attr]
    assert env.store.staging_dir(job.id).joinpath("upload.part").exists() is False  # moved by commit
    assert env.titles.search("الكتاب", languages=()) != ()


def test_cover_is_registered_in_the_covers_cache(env: Env) -> None:
    job = env.run(env.upload(build.cbz(2), "a.cbz"))
    unit = catalog_read.get_unit(env.db, job.unit_id)  # type: ignore[arg-type]
    track = catalog_read.get_track(env.db, unit.track_id)  # type: ignore[union-attr]
    assert track.cover_url  # type: ignore[union-attr]
    from oneshelf.library.catalog_write import register_cover

    cid = register_cover(env.db, "local", track.cover_url)  # type: ignore[union-attr]
    hit = env.caches.covers.get(cid)
    assert hit is not None and hit.media_type == "image/jpeg"


def test_direction_falls_back_to_language_then_form(env: Env) -> None:
    def direction(job: JobRow) -> str:
        u = catalog_read.get_unit(env.db, job.unit_id)  # type: ignore[arg-type]
        return catalog_read.get_track(env.db, u.track_id).reading_direction  # type: ignore[union-attr]

    assert direction(env.run(env.upload(build.cbz(1), "a.cbz", language="ar"))) == "rtl"
    assert direction(env.run(env.upload(build.cbz(1), "b.cbz", language="en"))) == "ltr"
    assert direction(env.run(env.upload(build.cbz(1), "c.cbz", direction="vertical"))) == "vertical"
    info = ComicInfo(manga_rtl=False)
    assert direction(env.run(env.upload(build.cbz(1, info=info), "d.cbz", direction="rtl"))) == "ltr"


def test_epub_uses_opf_title_creator_and_arabic_direction(env: Env) -> None:
    data = build.epub(title="رحلة ابن بطوطة", language="ar", creator="ابن بطوطة")
    job = env.run(env.upload(data, "book.epub"))
    assert job.state == "done"
    entry = env.index.get(job.unit_id)  # type: ignore[arg-type]
    assert entry is not None and entry.format == "epub" and entry.page_count is None
    unit = catalog_read.get_unit(env.db, job.unit_id)  # type: ignore[arg-type]
    track = catalog_read.get_track(env.db, unit.track_id)  # type: ignore[union-attr]
    work = catalog_read.get_work(env.db, track.work_id)  # type: ignore[union-attr]
    assert work.title == "رحلة ابن بطوطة" and work.creator == "ابن بطوطة" and work.content_type == "book"  # type: ignore[union-attr]
    assert track.reading_direction == "rtl" and unit.unit_type == "one_shot"  # type: ignore[union-attr]


def test_pdf_page_count_comes_from_the_worker(pdf_env: Env) -> None:
    job = pdf_env.run(pdf_env.upload(build.pdf("text.pdf"), "paper.pdf"))
    assert job.state == "done"
    entry = pdf_env.index.get(job.unit_id)  # type: ignore[arg-type]
    assert entry is not None and entry.format == "pdf" and (entry.page_count or 0) >= 1
    unit = catalog_read.get_unit(pdf_env.db, job.unit_id)  # type: ignore[arg-type]
    assert unit.page_count == entry.page_count  # type: ignore[union-attr]


def test_name_stem_is_the_title_when_nothing_is_embedded(env: Env) -> None:
    job = env.run(env.upload(build.cbz(1), "My Great Comic.cbz"))
    unit = catalog_read.get_unit(env.db, job.unit_id)  # type: ignore[arg-type]
    track = catalog_read.get_track(env.db, unit.track_id)  # type: ignore[union-attr]
    assert catalog_read.get_work(env.db, track.work_id).title == "My Great Comic"  # type: ignore[union-attr]


def test_appending_to_a_chosen_local_work_orders_units(env: Env) -> None:
    first = env.run(env.upload(build.cbz(1, info=ComicInfo(series="S", number="10")), "a.cbz"))
    u1 = catalog_read.get_unit(env.db, first.unit_id)  # type: ignore[arg-type]
    track = catalog_read.get_track(env.db, u1.track_id)  # type: ignore[union-attr]
    second = env.run(
        env.upload(build.cbz(1, info=ComicInfo(series="Other", number="2")), "b.cbz", work_id=track.work_id)  # type: ignore[union-attr]
    )
    u2 = catalog_read.get_unit(env.db, second.unit_id)  # type: ignore[arg-type]
    assert u2.track_id == u1.track_id  # type: ignore[union-attr]
    assert u2.source_order == u1.source_order + 1  # type: ignore[union-attr]  # number 2 after 10: order is append
    assert env.counts()["works"] == 1
    listing = env.titles.get_work(track.source_key)  # type: ignore[union-attr]
    assert listing.title == "S"
    assert [u.number for u in env.titles.units(track.source_key)] == ["10", "2"]  # type: ignore[union-attr]


def test_a_work_id_that_is_not_local_fails_the_job(env: Env, unit_ids: list[str]) -> None:
    other = catalog_read.get_unit(env.db, unit_ids[0])
    track = catalog_read.get_track(env.db, other.track_id)  # type: ignore[union-attr]
    before = env.counts()
    job = env.run(env.upload(build.cbz(1), "a.cbz", work_id=track.work_id))  # type: ignore[union-attr]
    assert job.state == "failed" and job.error_code == "IMPORT_INVALID"
    assert env.counts() == before


@pytest.mark.parametrize("case", [k for k, (fmt, _) in build.HOSTILE.items() if fmt != "pdf"])
def test_hostile_import_leaves_no_file_and_no_rows(env: Env, case: str) -> None:
    fmt, make = build.HOSTILE[case]
    _assert_refused(env, fmt, make())


@pytest.mark.parametrize("case", [k for k, (fmt, _) in build.HOSTILE.items() if fmt == "pdf"])
def test_hostile_pdf_leaves_no_file_and_no_rows(pdf_env: Env, case: str) -> None:
    fmt, make = build.HOSTILE[case]
    _assert_refused(pdf_env, fmt, make())


def _assert_refused(env: Env, fmt: str, data: bytes) -> None:
    before = env.counts()
    job = env.run(env.upload(data, f"x.{fmt}"))
    assert job.state == "failed" and job.error_code == "IMPORT_INVALID"
    assert job.unit_id is None
    assert env.counts() == before
    assert env.store.commits == []
    assert not (env.store.root / "library").exists()
    assert not (env.store.root / ".oneshelf/staging" / job.id).exists()  # staging discarded
    assert len(env.index) == 0


def test_magic_and_declared_type_must_agree(env: Env) -> None:
    job = env.run(env.upload(build.cbz(1), "x.pdf"))
    assert job.state == "failed" and job.error_code == "IMPORT_INVALID"
    assert env.counts()["units"] == 0


def test_an_incomplete_upload_is_refused(env: Env) -> None:
    data = build.cbz(2)
    job = jobs_repo.insert_import(env.db, None, {"name": "x.cbz", "type": "cbz", "size": len(data) + 10})
    (env.store.staging_dir(job.id) / "upload.part").write_bytes(data)
    assert env.run(job).state == "failed"


def test_a_failing_commit_removes_the_rows_it_created(env: Env) -> None:
    env.store.fail_commit_with = OSError("disk gone")
    before = env.counts()
    job = env.run(env.upload(build.cbz(1), "a.cbz"))
    assert job.state == "failed"
    assert env.counts() == before
    assert len(env.index) == 0


def test_an_unmounted_content_disk_makes_the_job_wait_not_fail(env: Env) -> None:
    job = env.upload(build.cbz(1), "a.cbz")
    env.store.set_state("unavailable")
    out = env.run(job)
    assert out.state == "waiting" and out.wait_reason == "storage"
    assert env.counts()["units"] == 0


def test_rerunning_a_committed_job_is_idempotent(env: Env) -> None:
    job = env.run(env.upload(build.cbz(1), "a.cbz"))
    again = jobs_repo.transition(env.db, job.id, "queued")  # a crash re-queued it after the commit
    out = env.run(again)
    assert out.state == "done" and env.counts()["units"] == 1 and env.store.commits == [job.unit_id]


# ---- fix round B ---------------------------------------------------------------------------------------------
@pytest.mark.parametrize(
    ("case", "reason"),
    [("no_images", "no_images"), ("traversal", "unsafe_name"), ("not_an_epub", "invalid_epub")],
)
def test_a_refused_import_stores_its_reason_token(env: Env, case: str, reason: str) -> None:
    fmt, make = build.HOSTILE[case]
    job = env.run(env.upload(make(), f"x.{fmt}"))
    assert job.state == "failed" and job.error_code == "IMPORT_INVALID"
    assert job.error_reason == reason
    assert jobs_repo.get(env.db, job.id).error_reason == reason  # type: ignore[union-attr]


def test_a_commit_that_left_a_journal_op_never_removes_the_unit_row(env: Env) -> None:
    """S2 (importer side): once ``begin_add`` ran, recovery owns the unit; ``_undo`` would orphan the op."""
    real = env.store.commit

    def commit_then_fail(conn: Any, staged: Any, *, unit_id: str, target_rel: str, origin: Any) -> Any:
        conn.execute(
            "INSERT INTO file_ops(id, op, unit_id, rel_path, staged_path, entry_json, created_at)"
            " VALUES ('op1', 'add', ?, ?, 's', '{}', 't')",
            (unit_id, target_rel),
        )
        raise OSError("fsync_dir EIO after the op row")

    env.store.commit = commit_then_fail  # type: ignore[method-assign]
    job = env.run(env.upload(build.cbz(1), "a.cbz"))
    env.store.commit = real  # type: ignore[method-assign]
    assert job.state == "failed"
    assert env.counts()["units"] == 1  # still there: recovery will finish the add


def test_the_name_stem_drops_only_a_known_extension() -> None:
    assert importer.stem_of("هجوم العمالقة 3.cbz") == "هجوم العمالقة 3"
    assert importer.stem_of("Vol 1.5 notes") == "Vol 1.5 notes"
    assert importer.stem_of("My Book") == "My Book"
