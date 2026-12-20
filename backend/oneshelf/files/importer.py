"""Local import: validate an uploaded CBZ/EPUB/PDF and commit it as a ``local`` unit (plan 6 P3-4).

E54 streams the upload to ``staging/{job}/upload.part``; the ``ImportWorker`` thread validates it (CBZ: structure,
every page through ``core.imagecheck``, one full decode; EPUB: ``books.validate_epub`` and the package document; PDF:
only through the sandboxed worker pool, P-11), creates the catalogue rows and commits the file through the
``ContentStore`` journal. A refused file leaves no file and no row (Review Focus 3). Uploaded files are untrusted:
members are read by name, nothing is extracted to a path taken from an archive.
"""

from __future__ import annotations

import contextlib
import hashlib
import logging
import re
import threading
import unicodedata
import zipfile
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path
from typing import Any

from defusedxml import ElementTree as SafeET  # type: ignore[import-untyped]  # no stubs; same as epub.py
from PIL import Image

from oneshelf.config import Config
from oneshelf.core import clock
from oneshelf.core.caches import Caches
from oneshelf.core.diskcache import sniff_media_type
from oneshelf.core.imagecheck import check_image
from oneshelf.db.connection import connect, transaction
from oneshelf.files import jobs_repo
from oneshelf.files.cbz import ComicInfo, inspect_cbz, read_member
from oneshelf.files.jobs_repo import JobRow
from oneshelf.files.local_index import LocalIndex
from oneshelf.files.paths import target_rel
from oneshelf.files.types import CbzInvalid, ContentStore, StagedFile, StorageFull, StorageUnavailable
from oneshelf.library import catalog_local, catalog_read
from oneshelf.library.catalog_local import LocalMeta
from oneshelf.reader import epub as epub_reader
from oneshelf.reader.books import BookInvalid, safe_member, validate_epub, validate_pdf
from oneshelf.reader.pdf_types import PdfError, PdfRenderer
from oneshelf.settings import defaults
from oneshelf.sources.base import Priority, SourceError
from oneshelf.sources.local import LOCAL_SOURCE_ID, LocalTitles

log = logging.getLogger("oneshelf.importer")

UPLOAD_NAME = "upload.part"
_RTL_LANGUAGES = frozenset({"ar", "fa", "he", "ur"})
_LANG = re.compile(r"^[a-z]{2,3}(-[a-z0-9]{2,8})*$")
_FONT_OBFUSCATION = ("http://www.idpf.org/2008/embedding", "http://ns.adobe.com/pdf/enc#RC")
MAGIC = {"cbz": b"PK\x03\x04", "epub": b"PK\x03\x04", "pdf": b"%PDF-"}
EXTENSIONS = frozenset(MAGIC)


class ImportRefused(Exception):
    """The file is not importable; ``reason`` is a stable token (logged; the job carries ``IMPORT_INVALID``)."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


def type_for_name(name: str) -> str | None:
    ext = name.rsplit(".", 1)[-1].lower() if "." in name else ""
    return ext if ext in EXTENSIONS else None


def magic_ok(fmt: str, head: bytes) -> bool:
    return head[: len(MAGIC[fmt])] == MAGIC[fmt]


def normalise_language(value: str | None) -> str:
    tag = (value or "").strip().lower().replace("_", "-")
    return tag if _LANG.match(tag) else "und"


def stem_of(name: str) -> str:
    """The file name without its extension, but only a supported one: "Vol 1.5 notes" keeps its ".5 notes"."""
    stem = name.rsplit(".", 1)[0] if type_for_name(name) is not None else name
    stem = "".join(c for c in unicodedata.normalize("NFC", stem) if unicodedata.category(c) != "Cc")
    return stem.strip()[: defaults.IMPORT_NAME_MAX_CHARS] or "?"


def _direction(embedded_rtl: bool | None, form: str | None, language: str) -> str:
    if embedded_rtl is not None:
        return "rtl" if embedded_rtl else "ltr"
    if form in ("ltr", "rtl", "vertical"):
        return form
    return "rtl" if language.split("-")[0] in _RTL_LANGUAGES else "ltr"


@dataclass
class Prepared:
    staged: StagedFile
    meta: LocalMeta
    cover: bytes | None


# ---- validation ------------------------------------------------------------------------------------------
def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def _cover_jpeg(data: bytes) -> bytes | None:
    """The image itself when it is small enough for the covers cache, else a re-encoded thumbnail."""
    if len(data) <= defaults.COVER_MAX_BYTES:
        return data
    try:
        with Image.open(BytesIO(data)) as img:
            img.load()
            rgb = img.convert("RGB")
            side = defaults.IMPORT_COVER_SIDE_PX
            rgb.thumbnail((side, side))
            out = BytesIO()
            rgb.save(out, "JPEG", quality=defaults.PDF_JPEG_QUALITY)
    except Exception:  # noqa: BLE001  (a cover is optional; Pillow raises many types)
        return None
    jpeg = out.getvalue()
    try:
        check_image(jpeg, max_bytes=defaults.COVER_MAX_BYTES)
    except SourceError:
        return None
    return jpeg


def _prepare_cbz(path: Path, name: str, form: dict[str, Any], *, want_cover: bool) -> Prepared:
    try:
        info = inspect_cbz(path)
        cover: bytes | None = None
        with zipfile.ZipFile(path) as z:
            for n, member in enumerate(info.page_names):
                data = read_member(z, member, max_bytes=defaults.PAGE_MAX_BYTES)
                try:
                    check_image(data, max_bytes=defaults.PAGE_MAX_BYTES)
                except SourceError as e:
                    raise ImportRefused("bad_page") from e
                if n == 0:  # one full decode: the first page, which is also the cover
                    try:
                        with Image.open(BytesIO(data)) as img:
                            img.load()
                    except Exception as e:  # noqa: BLE001
                        raise ImportRefused("bad_page") from e
                    cover = _cover_jpeg(data) if want_cover else None
    except CbzInvalid as e:
        raise ImportRefused(e.reason) from e
    except (zipfile.BadZipFile, OSError) as e:
        raise ImportRefused("bad_zip") from e
    ci = info.comic_info or ComicInfo()
    language = normalise_language(ci.language_iso or form.get("language"))
    direction = _direction(ci.manga_rtl, form.get("direction"), language)
    stem = stem_of(name)
    work_title = (ci.series or ci.title or stem)[: defaults.IMPORT_NAME_MAX_CHARS]
    meta = LocalMeta(
        title=work_title,
        creator=None,
        language=language,
        content_type="manga" if (ci.manga_rtl is True or form.get("direction") == "rtl") else "comic",
        direction=direction,
        unit_title=ci.title or (None if ci.number else stem),
        unit_number=ci.number,
        unit_volume=ci.volume,
        unit_type="chapter",
        page_count=len(info.page_names),
    )
    staged = StagedFile(
        path, "cbz", path.stat().st_size, _sha256(path), info.page_names, len(info.page_names)
    )
    return Prepared(staged, meta, cover)


def _opf(z: zipfile.ZipFile) -> tuple[Any, str]:
    container = SafeET.fromstring(z.read("META-INF/container.xml"))
    rootfile = container.find(".//{*}rootfile")
    opf_path = rootfile.get("full-path") if rootfile is not None else None
    if not opf_path or not safe_member(opf_path):
        raise BookInvalid("no package document")
    return SafeET.fromstring(z.read(opf_path)), opf_path


def _epub_cover(z: zipfile.ZipFile, opf: Any, opf_path: str) -> bytes | None:
    items = {i.get("id"): i for i in opf.iterfind(".//{*}manifest/{*}item")}
    chosen = next((i for i in items.values() if "cover-image" in (i.get("properties") or "").split()), None)
    if chosen is None:
        meta = next((m for m in opf.iterfind(".//{*}metadata/{*}meta") if m.get("name") == "cover"), None)
        chosen = items.get(meta.get("content")) if meta is not None else None
    href = chosen.get("href") if chosen is not None else None
    path = epub_reader._resolve(opf_path.rpartition("/")[0], href or "")  # noqa: SLF001  (same OPF href rules)
    if not path:
        return None
    try:
        with z.open(path) as f:
            data = f.read(defaults.PAGE_MAX_BYTES + 1)
        check_image(data, max_bytes=defaults.PAGE_MAX_BYTES)
    except (KeyError, SourceError, OSError, zipfile.BadZipFile):
        return None
    return _cover_jpeg(data)


def _prepare_epub(path: Path, name: str, form: dict[str, Any], *, want_cover: bool) -> Prepared:
    try:
        validate_epub(path)
        with zipfile.ZipFile(path) as z:
            if any(i.flag_bits & 0x1 for i in z.infolist()):
                raise ImportRefused("encrypted")
            if "META-INF/encryption.xml" in z.namelist():
                algorithms = {
                    e.get("Algorithm")
                    for e in SafeET.fromstring(z.read("META-INF/encryption.xml")).iterfind(
                        ".//{*}EncryptionMethod"
                    )
                }
                if not algorithms <= set(_FONT_OBFUSCATION):
                    raise ImportRefused("drm")
            book = epub_reader.parse_book(z)
            opf, opf_path = _opf(z)
            creator_el = opf.find(".//{*}metadata/{*}creator")
            creator = " ".join("".join(creator_el.itertext()).split()) if creator_el is not None else ""
            cover = _epub_cover(z, opf, opf_path) if want_cover else None
    except BookInvalid as e:
        raise ImportRefused("invalid_epub") from e
    except (zipfile.BadZipFile, KeyError, ValueError, OSError, SafeET.ParseError) as e:
        raise ImportRefused("invalid_epub") from e
    language = normalise_language(book["language"] or form.get("language"))
    direction = _direction(True if book["direction"] == "rtl" else None, form.get("direction"), language)
    title = (book["title"] or stem_of(name))[: defaults.IMPORT_NAME_MAX_CHARS]
    meta = LocalMeta(
        title=title,
        creator=creator or None,
        language=language,
        content_type="book",
        direction=direction,
        unit_title=title,
        unit_number=None,
        unit_volume=None,
        unit_type="one_shot",
        page_count=None,
    )
    return Prepared(StagedFile(path, "epub", path.stat().st_size, _sha256(path), (), None), meta, cover)


def _prepare_pdf(
    path: Path, name: str, form: dict[str, Any], renderer: PdfRenderer, *, want_cover: bool
) -> Prepared:
    try:
        validate_pdf(path)
    except BookInvalid as e:
        raise ImportRefused("invalid_pdf") from e
    cover: bytes | None = None
    try:
        info = renderer.info(
            path, priority=Priority.BACKGROUND
        )  # the sandboxed worker: encrypted, malformed and too long files are refused here
        if info.page_count < 1:
            raise ImportRefused("invalid_pdf")
        first = renderer.render(path, 0, width_px=defaults.PDF_RENDER_WIDTH, priority=Priority.BACKGROUND)
        check_image(first, max_bytes=defaults.PAGE_MAX_BYTES)
        cover = _cover_jpeg(first) if want_cover else None
    except PdfError as e:
        raise ImportRefused(e.code if e.code in ("encrypted", "too_many_pages") else "invalid_pdf") from e
    except SourceError as e:
        raise ImportRefused("invalid_pdf") from e
    language = normalise_language(form.get("language"))
    stem = stem_of(name)
    meta = LocalMeta(
        title=stem,
        creator=None,
        language=language,
        content_type="book",
        direction=_direction(None, form.get("direction"), language),
        unit_title=stem,
        unit_number=None,
        unit_volume=None,
        unit_type="one_shot",
        page_count=info.page_count,
    )
    return Prepared(
        StagedFile(path, "pdf", path.stat().st_size, _sha256(path), (), info.page_count), meta, cover
    )


def prepare(path: Path, job: JobRow, renderer: PdfRenderer, *, want_cover: bool) -> Prepared:
    """Validate the uploaded file against its declared type. Raises ``ImportRefused``."""
    meta = job.import_meta
    fmt = str(meta.get("type", ""))
    name = str(meta.get("name", ""))
    if fmt not in EXTENSIONS or type_for_name(name) != fmt:
        raise ImportRefused("type_mismatch")
    try:
        size = path.stat().st_size
        with path.open("rb") as f:
            head = f.read(8)
    except OSError as e:
        raise ImportRefused("missing_upload") from e
    if size != meta.get("size") or size > defaults.IMPORT_MAX_BYTES[fmt]:
        raise ImportRefused("incomplete_upload" if size != meta.get("size") else "too_large")
    if not magic_ok(fmt, head):
        raise ImportRefused("type_mismatch")
    if fmt == "cbz":
        return _prepare_cbz(path, name, meta, want_cover=want_cover)
    if fmt == "epub":
        return _prepare_epub(path, name, meta, want_cover=want_cover)
    return _prepare_pdf(path, name, meta, renderer, want_cover=want_cover)


# ---- one job ---------------------------------------------------------------------------------------------
def _finish(conn: Any, store: ContentStore, job: JobRow, error: str | None, reason: str = "") -> JobRow:
    store.discard_staging(job.id)
    if error is not None:
        log.info("import %s refused: %s %s", job.id, error, reason)
    return jobs_repo.transition(conn, job.id, "failed", error_code=error, error_reason=reason or None)


def run_import(
    conn: Any,
    job: JobRow,
    *,
    store: ContentStore,
    local_index: LocalIndex,
    titles: LocalTitles,
    caches: Caches,
    renderer: PdfRenderer,
) -> JobRow:
    """Validate and commit one queued import job. Never raises for a bad file: the job ends ``failed``."""
    fresh = jobs_repo.get(conn, job.id)
    if fresh is None or fresh.state == "cancelled":  # cancelled (E48) between the queue read and now
        store.discard_staging(job.id)
        return fresh or job
    if (
        job.unit_id and local_index.get(job.unit_id) is not None
    ):  # committed before a crash: nothing left to do
        store.discard_staging(job.id)
        return jobs_repo.transition(conn, job.id, "done")
    try:
        staging = store.staging_dir(job.id)
    except StorageUnavailable:
        return jobs_repo.transition(conn, job.id, "waiting", wait_reason="storage")
    job = jobs_repo.transition(conn, job.id, "running", unit_id=job.unit_id)
    work_id = job.import_meta.get("work_id") or None
    track = None
    if work_id is not None:
        track = catalog_local.local_track_for_work(conn, work_id)
        if track is None:
            return _finish(conn, store, job, "IMPORT_INVALID", "not_a_local_work")
    existing = catalog_read.get_unit(conn, job.unit_id) if job.unit_id else None
    want_cover = existing is None and (track is None or not track.cover_url)
    try:
        prepared = prepare(staging / UPLOAD_NAME, job, renderer, want_cover=want_cover)
    except ImportRefused as e:
        return _finish(conn, store, job, "IMPORT_INVALID", e.reason)
    except Exception:  # noqa: BLE001  (a crash on a hostile file must fail the job, not the worker)
        log.exception("import %s crashed while validating", job.id)
        return _finish(conn, store, job, "IMPORT_INVALID", "crashed")

    created = existing is None
    cover_id: str | None = None
    try:
        if existing is None:
            meta = prepared.meta
            if prepared.cover is not None:
                url = f"local:cover:{catalog_local.new_cover_token()}"
                cover_id = catalog_read.cover_id_for(LOCAL_SOURCE_ID, url)
                caches.covers.put_bytes(cover_id, prepared.cover, sniff_media_type(prepared.cover[:16]))
                meta = LocalMeta(**{**meta.__dict__, "cover_url": url})
            with transaction(conn):
                wid, tid, uid = catalog_local.create_local_unit(conn, meta, work_id)
                if meta.cover_url:
                    catalog_local.register_local_cover(conn, tid, meta.cover_url)
                jobs_repo.transition(conn, job.id, "running", unit_id=uid)
        else:
            uid, tid = existing.id, existing.track_id
            wid = str(catalog_read.get_track(conn, tid).work_id)  # type: ignore[union-attr]
        work = catalog_read.get_work(conn, wid)
        label = prepared.meta.unit_title or prepared.meta.unit_number or "-"
        rel = target_rel(
            LOCAL_SOURCE_ID,
            work.title if work else prepared.meta.title,
            wid,
            label,
            uid,
            prepared.staged.format,
        )
        store.commit(conn, prepared.staged, unit_id=uid, target_rel=rel, origin="import")
    except (StorageUnavailable, StorageFull) as e:
        if created:
            _undo(conn, job.id)
        if isinstance(e, StorageUnavailable):
            return jobs_repo.transition(conn, job.id, "waiting", wait_reason="storage")
        store.discard_staging(job.id)
        return jobs_repo.transition(conn, job.id, "failed", error_code="STORAGE_FULL")
    except Exception:  # noqa: BLE001
        log.exception("import %s failed to commit", job.id)
        if created:
            _undo(conn, job.id)  # skipped while the journal holds an op for the unit: recovery finishes it
        return _finish(conn, store, job, "INTERNAL", "commit_failed")
    store.discard_staging(job.id)
    key = catalog_local.track_source_key(conn, tid)
    if key is not None:
        titles.reload_work(conn, key)
    return jobs_repo.transition(conn, job.id, "done", unit_id=uid)


def _undo(conn: Any, job_id: str) -> None:
    """Remove the rows this job created (the file never reached the content disk)."""
    job = jobs_repo.get(conn, job_id)
    if job is None or not job.unit_id:
        return
    if jobs_repo.has_pending_op(conn, job.unit_id):
        return  # begin_add ran: the file may already be in place, and recovery must find the unit row (S2)
    with transaction(conn):
        conn.execute(
            "UPDATE file_jobs SET unit_id = NULL WHERE id = ?", (job_id,)
        )  # FK: before the unit goes
        catalog_local.remove_created(conn, job.unit_id)


def recover_interrupted(conn: Any, store: ContentStore) -> None:
    """Startup: an import job still ``running`` was cut off by a restart. A complete upload goes back to ``queued``
    (``run_import`` is idempotent after a commit); a half-received one can never finish (the client is gone), so it
    ends ``failed`` with ``IMPORT_INVALID`` and its staging folder goes. A job whose staging is unreachable (unmounted
    disk) waits for the disk."""
    for job in jobs_repo.list_running(conn, "import"):
        size = job.import_meta.get("size")
        try:
            upload = store.staging_dir(job.id) / UPLOAD_NAME
        except StorageUnavailable:
            jobs_repo.transition(conn, job.id, "waiting", wait_reason="storage", unit_id=job.unit_id)
            continue
        complete = upload.is_file() and upload.stat().st_size == size
        if complete or job.unit_id:
            jobs_repo.transition(conn, job.id, "queued")
        else:
            log.info("import %s was interrupted mid-upload", job.id)
            _finish(conn, store, job, "IMPORT_INVALID", "incomplete_upload")


# ---- the worker thread -----------------------------------------------------------------------------------
class ImportWorker:
    """One daemon thread that runs queued import jobs one at a time (BACKGROUND: it never shares a thread with the
    download workers). ``kick()`` wakes it after E54 queued a job; a job that waits (unmounted disk) is retried every
    ``ROOT_RECHECK_S``."""

    def __init__(
        self,
        config: Config,
        store: ContentStore,
        local_index: LocalIndex,
        local_titles: LocalTitles,
        caches: Caches,
        renderer: PdfRenderer,
    ) -> None:
        self._config = config
        self._store = store
        self._index = local_index
        self._titles = local_titles
        self._caches = caches
        self._renderer = renderer
        self._wake = threading.Event()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        if self._thread is not None:
            return
        conn = connect(self._config.db_path)
        try:
            recover_interrupted(conn, self._store)
        finally:
            conn.close()
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, name="import-worker", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._wake.set()
        if self._thread is not None:
            self._thread.join(timeout=defaults.ROOT_RECHECK_S)
            self._thread = None

    def kick(self) -> None:
        self._wake.set()

    def _loop(self) -> None:
        while not self._stop.is_set():
            self._wake.clear()
            try:
                self._drain()
            except Exception:  # noqa: BLE001
                log.exception("import worker pass failed")
            self._wake.wait(defaults.ROOT_RECHECK_S)

    def _drain(self) -> None:
        conn = connect(self._config.db_path)
        try:
            done: set[str] = set()
            while not self._stop.is_set():
                batch = [
                    j for j in jobs_repo.next_runnable(conn, "import", clock.now_iso()) if j.id not in done
                ]
                if not batch:
                    return
                job = batch[0]
                done.add(job.id)  # a waiting job is retried on the next pass, not in a hot loop
                run_import(
                    conn,
                    job,
                    store=self._store,
                    local_index=self._index,
                    titles=self._titles,
                    caches=self._caches,
                    renderer=self._renderer,
                )
        finally:
            with contextlib.suppress(Exception):
                conn.close()
