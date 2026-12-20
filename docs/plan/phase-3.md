# Phase 3 — Implementation plan (files: storage, downloads, import, backup)

> **For agentic workers:** every package follows CLAUDE.md "How agents work here" (skills invoked explicitly with
> the Skill tool, reference library via `REFERENCE_INDEX.md` + grep). Implement package by package with
> `superpowers:subagent-driven-development` (one Sonnet worker per package, lead review per PR) or
> `superpowers:executing-plans`. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** the household keeps what it reads. Chapters and books that OneShelf can already open are downloaded
into permanent files on the 1 TB disk (CBZ for page sources, the original EPUB/PDF for books), local CBZ/EPUB/PDF
files can be imported, the readers open local files first (also with the network unplugged), the owner deletes
files independently of shelf and progress, and the database is backed up every night.

**Architecture:** one new backend module `oneshelf/files/` (storage roots, commit journal, content store, local
index, download engine, importer, backup), owned like `library` and `reader` (ARCHITECTURE §3 boundary rules).
Downloads run in in-process threads at `BACKGROUND` priority through the **same adapters and the same
`SourceHttp`** (egress → robots → governor → pool), so every budget, robots rule and Crawl-delay applies and the
reader's reserved slots stay reserved. Permanent files are written to a staging folder on the content disk and
become visible only through a crash-safe journal (fsync, rename, one commit). The reader looks up local files in
an in-memory index (no database touch on the hot path, P-7) before its caches and the network.

**Tech stack:** as phase 2. **No new dependency** (zip via stdlib `zipfile`, ComicInfo/OPF via `defusedxml`,
backup via stdlib `sqlite3.Connection.backup`, upload as a raw streamed request body, so no `python-multipart`).

**Spec:** `docs/ROADMAP.md` "Phase 3 — Files", `docs/ARCHITECTURE.md` (§5.2, §7.2, §8, §8.4, §10 phase-3
invariants, §12), `CLAUDE.md`, `docs/DESIGN.md` (frontend), this plan. `docs/plan/phase-1.md` stays the reference
for every contract this plan does not change.

Revision 1, 2026-12-19 (lead). Owner decisions in §2 carry a recommended default; work proceeds on the default.

---

## 0. How the work runs

```
P3-0 lead: contracts, stubs, shared pure modules (sequential) ── merged into branch phase-3
        │
        ├── P3-1 storage roots, commit journal, content store, delete files ──┐
        ├── P3-2 download engine (queue, CBZ, resume, retry, auto-download) ──┤  parallel; one branch +
        ├── P3-3 readers prefer local files (CBZ pages, local EPUB/PDF) ───────┤  worktree each; P3-2/3/4
        ├── P3-4 local import (CBZ/EPUB/PDF) + the `local` source ─────────────┤  test against
        ├── P3-5 nightly backup, file settings, phase-2 LATER fixes ───────────┤  FakeContentStore until
        ├── P3-6 frontend: downloads screen, work-page download/delete ────────┤  P3-1 is merged
        └── P3-7 frontend: settings (storage, backup, import, policy), polish ─┘
                         │ all merged
                         ▼
        P3-8 integration, home-server checks, bench, README, ledgers, exit (sequential)
```

- **Base branch `phase-3`** (cut from `main` @ 2149bbb, phases 1–2 merged). Package branches `p3-<n>-<slug>`
  start from `phase-3` after P3-0 is merged and PR into `phase-3`.
- Workers: Sonnet (medium). Lead: Opus (high) — owns contracts, reviews every PR against this plan, ARCHITECTURE
  and CLAUDE.md, takes §2 decisions to the owner.
- **Skills (mandatory, say so in the PR):** `superpowers:test-driven-development` before any implementation code;
  `superpowers:systematic-debugging` on any failure; `superpowers:verification-before-completion` before saying
  done (paste the CLAUDE.md command output); `superpowers:requesting-code-review` when the package is complete.
- **References:** each package names its starting IDs; all were grepped in `/home/user/refs` on 2026-12-19. No
  library has an ID for CBZ layout, ComicInfo.xml or a file commit journal; do not invent one.
- **Merge order:** P3-0 → P3-1 → P3-2, P3-3, P3-4, P3-5 (any order) → P3-6, P3-7 → P3-8. File ownership (§3)
  keeps packages apart; nobody touches `uv.lock` / `package-lock.json` (no new dependency).
- **Contract files are read-only for P3-1…P3-7**: the CLAUDE.md list, plus `files/{types,local_index,cbz,paths,
  household_repo,jobs_repo}.py`, `tests/fakes/content_store.py`, `db/migrations/0004_files.sql`, `frontend/src/app/routes.tsx`.
  Wrong contract → stop and report to the lead.
- Definition of done per package: acceptance tests exist and pass; CLAUDE.md commands pass for the side touched
  (output pasted); no file outside the package's ownership changed; new UI strings in `en` and `ar`; PR has
  **References** and **Skills** sections; frontend PRs carry the DESIGN.md §14 screenshots.

### 0.1 Global constraints (every package)

- **Only what the reader can already open is downloadable**: the unit classifies as `pages` or `epub`
  (`reader.service.classify_unit`, §4.6) for the requesting profile — content filter and hidden sources applied,
  `availability` not `external`/`unavailable`, never a locked episode. WEBTOON and Tapas are **never**
  downloadable (their terms forbid offline readers/archives; ledgers `webtoon.md`, `tapas.md`); Noor Book is
  off unless the owner turns it on (v1 rights `reader_cache_only`, O-16). Link/catalog-only units are `external`
  and therefore never downloadable.
- Every download request goes through the source's adapter and `SourceHttp` at `Priority.BACKGROUND`
  (preemptible ticket, §4.4). No new transport, no new client, no raised budget, robots and Crawl-delay obeyed;
  a robots-disallowed or `forbidden_host` answer fails the job permanently.
- **No database write on any read path** (P-7). Downloads write the database only on job state changes (queued,
  running, waiting, done, failed, cancelled), never per page; progress lives in memory.
- Permanent files appear only through the journal (§4.3): INV-16 (an incomplete download never appears complete),
  INV-17 (a crash during commit recovers idempotently), INV-18 (an unmounted disk is *unavailable*, never
  deleted). INV-10: deleting files never touches shelf or progress, and removing from shelf never deletes files.
  INV-8: auto-download is off by default.
- Imported and downloaded files are **untrusted**: CBZ through `files/cbz.py` limits, EPUB through
  `books.validate_epub` + the sanitizer, PDF only through the sandboxed worker pool (P-11). Members are read by
  name from the archive; nothing is ever extracted to a path taken from the archive.
- Owner-only (`require_owner`): delete files, storage status/adopt, file and backup settings, imports (O-18),
  backups. Members see and cancel only their own jobs (P-1); every list served to a profile honours its content
  filter and hidden sources (P-9).
- Defaults only in `settings/defaults.py`; SQL only in `*repo*.py` / `catalog_*.py`, parameterized.
- Arabic-first UI per DESIGN.md; numbers and sizes in `<bdi>` with Western digits; no new component outside
  DESIGN.md §13 (the progress line, buttons, dialog, sheet, switch, segmented control cover every screen here).

### 0.2 Review focus (failure modes no happy-path test covers; each has a test in its owner package)

1. **The content disk is not mounted** at startup or disappears while running (the mount point is an empty
   folder): local units must show *unavailable*, readers fall back to cache/source, nothing is deleted, no
   journal op is treated as done, downloads wait → P3-1 `test_unmounted_content_root_is_unavailable_not_deleted`,
   P3-3 `test_local_unit_falls_back_when_root_unavailable`.
2. **The process is killed mid-download and mid-commit**: after restart no half file is listed, the job resumes
   from the pages it already has, every journal op ends in exactly one state → P3-1
   `test_crash_at_each_commit_point_recovers_idempotently[*]`, P3-2 `test_kill_mid_download_resumes_without_half_files`.
3. **A hostile CBZ** (zip bomb, `../` or absolute member names, symlink entries, nested archives, 5 000 entries,
   SVG/HTML posing as a page, an encrypted entry, zero images) → refused with `IMPORT_INVALID` and nothing stored
   → P3-0 `test_inspect_cbz_refuses[*]`, P3-4 `test_hostile_import_leaves_no_file_and_no_rows`.
4. **The unit stops being readable after it was queued** (owner lowers an access level, the source turns a unit
   `external`, the owner hides the source for the requester, the source is disabled) → the job fails or waits
   without any fetch → P3-2 `test_unit_turning_unreadable_fails_job_without_fetch`.
5. **A long book download holds the only slot of a concurrency-1 host** (Noor Book files, Safahat files, arXiv)
   while the user opens another book there → the download yields at the next chunk, the reader's request starts,
   the download resumes with `Range` → P3-0 `test_preemptible_download_yields_and_resumes`, P3-2
   `test_book_job_preempted_by_view_resumes`.

---

## 1. What exists and what is new

- **Exists (phase 1–2):** the `books` cache (EPUB/PDF files, evictable), the `pages` cache, the reader's
  single-flight `ReaderFetcher.book()` download, `books.validate_epub/validate_pdf`, the PDF worker pool,
  `SourceHttp.download` (size-capped stream with progress), migration snapshots in `data/snapshots/`, the
  three-disk layout in ARCHITECTURE §8.4 with `/content` reserved for this phase.
- **New:** storage roots with markers, the commit journal, `local_files`, the job queue (`file_jobs`), the local
  index, CBZ writer/reader, preemptible resumable book downloads in `SourceHttp`, the `local` source for imports,
  nightly online backups with retention, owner file settings, and the UI for all of it.

Disk layout (recommended; ARCHITECTURE §8.4, README §2): `/data` (DB) on 500 GB disk A, `/cache` on 500 GB disk
B, `/content` (downloads and imports, staging inside it) on the 1 TB disk, `/backup` defaulting to
`/content/.oneshelf/backups` (O-19: a different disk from the database).

---

## 2. Owner decisions (recommended default = what ships until the owner answers)

| # | Question for the owner (plain terms) | Recommended default |
|---|---|---|
| **O-16** | Which sources may be **downloaded permanently**? | **MangaDex, Gutenberg, 3asq, Safahat (only when its book files are enabled), arXiv (its terms allow storing papers for personal use), Standard Ebooks (CC0): yes. Noor Book: no** (v1 rights `reader_cache_only`; owner may switch it on). **WEBTOON, Tapas: never** (terms; not a setting). Per-source switch in Settings → Sources, owner only |
| **O-17** | Who may **queue downloads**? | **Every profile**, for what it can already open; members see and cancel only their own jobs; only the owner deletes files |
| **O-18** | Who may **import files** (upload CBZ/EPUB/PDF to the server)? | **Owner only** (the files are untrusted and land on the server's disk); imports appear under the source "ملفاتي · My files", which the owner can hide per profile (O-8) |
| **O-19** | **Nightly backup**: where, when, how many? | `/backup` (default `/content/.oneshelf/backups`, i.e. the 1 TB disk, not the database disk), **04:30 server local time** (`TZ` in `.env`), keep **7 daily + 4 weekly**; the database only (caches and files are not in it; sessions are removed from the copy) |
| **O-20** | **Auto-download while reading** (INV-8: off by default) — who turns it on, and how far? | Each profile for itself in Settings → Reading: off / next 1 / 2 / 3 chapters; default **off**; it never applies to sources O-16 excludes. Plus a household floor: downloads pause when the content disk has < **20 GiB** free |

Not decisions (recorded here so nobody re-asks): files are deleted immediately after a confirmation dialog (no
trash; downloads can be fetched again, and the dialog for an imported file says it cannot); book downloads resume
with HTTP `Range` only when the server sends a strong `ETag` or `Last-Modified`, otherwise they restart; an
"inbox" folder scanned for imports and read-only external libraries (FEAT-OFFLINE-011) are not planned.

Home-server verification (P3-8, results in the ledgers / README): **V-7** the three-disk mounts and markers on
the real server; **V-8** `bench_open.py --local`, `--during-download`, `--during-backup` numbers (§5); **V-9** a
real `podman kill` mid-download and a renamed `/content` mount (exit criteria 2–3); plus phase-2 LATER 9/10
(WEBTOON cover `Referer`, Tapas `X-Requested-With`) and phase-1 LATER 1 (MangaDex@Home robots per node) in the
same session.

---

## 3. File ownership

| Package | Owns |
|---|---|
| P3-0 (lead) | `backend/oneshelf/settings/defaults.py`; `config.py`; `db/migrations/0004_files.sql`; `api/schemas.py`; `core/errors.py`; `core/diskcache.py` (`promote=False`); `sources/{base,http,governor}.py` (preemptible ticket, `better_waiting`, resumable download); `sources/registry.py` (registers `local`); `sources/local.py` **stub**; `reader/service.py` (extract `classify_unit` only); `progress/service.py` (one hook line); `profiles/service.py` (`auto_download` setting key only); `app.py` (wiring + routers); `files/__init__.py`; `files/{types,local_index,cbz,paths,household_repo,jobs_repo}.py` (implemented); `files/content_repo.py` (`list_local_files` only, then P3-1's); stubs `files/{storage,journal,content,downloads,eligibility,auto_download,importer,backup,scheduler}.py`; empty routers `api/{downloads,storage,imports,backups}.py`; `tests/fakes/{content_store,source_http}.py`; `tests/unit/files/test_{local_index,cbz,paths,household_repo,jobs_repo}.py`; `tests/unit/sources/test_http_resume.py`; `tests/unit/sources/test_governor_better_waiting.py`; `tests/unit/db/test_migration_0004.py`; `tests/unit/test_profile_scoping.py` (classification of the new tables); `frontend/src/api/{types,keys}.ts` (+ `keys.test.ts`); `frontend/src/app/routes.tsx` (`/downloads`); `frontend/src/features/downloads/DownloadsScreen.tsx` **stub**; `frontend/src/i18n/strings/{downloads,storage}.ts` (skeletons) + `index.ts`; `docs/ARCHITECTURE.md`; `docs/DESIGN.md` §7 (two layout entries); `docs/source-ledger.md` and the "Downloads" line in every ledger |
| P3-1 | `files/{storage,journal,content,content_repo}.py`; `api/storage.py`; `cli.py` (`adopt-root` only); `deploy/{compose.yaml,.env.example}`; `tests/unit/files/test_{storage,journal,content}.py`; `tests/integration/test_storage_api.py`; `tests/integration/test_delete_files_api.py` |
| P3-2 | `files/{downloads,eligibility,auto_download}.py`; `api/downloads.py`; `tests/unit/files/test_{eligibility,downloads,auto_download}.py`; `tests/integration/test_downloads_api.py`; `tests/integration/test_download_speed.py` |
| P3-3 | `reader/{local.py (new),service.py,fetcher.py,epub.py,prefetch.py,warm.py}`; `api/reader.py`; `api/works.py` (`Unit.local`, `Track.local_units` only); `tests/unit/reader/test_local_{pages,classify}.py`; `tests/integration/reader/test_local_open.py`; `tests/integration/reader/test_local_speed.py` |
| P3-4 | `files/importer.py`; `sources/local.py`; `library/catalog_local.py` (new); `api/imports.py`; `tests/fixtures/import/**`; `tests/unit/files/test_importer.py`; `tests/unit/sources/test_local_source.py`; `tests/integration/test_imports_api.py` |
| P3-5 | `files/{backup,scheduler}.py`; `api/backups.py`; `cli.py` (`verify-backup`, `restore-backup`); LATER fixes in `sources/{tapas,safahat,standardebooks}.py`, `library/{latest,catalog}.py`, `api/sources.py`; `tests/unit/files/test_{backup,scheduler}.py`; `tests/integration/test_backups_api.py`; `tests/integration/test_backup_restore.py`; the LATER items' tests (§7) |
| P3-6 | `frontend/src/features/downloads/**`; `src/features/work/**`; `src/i18n/strings/{downloads,work}.ts`; `docs/design-review/phase-3/{downloads,work}-*` |
| P3-7 | `src/features/settings/**`; `src/api/upload.ts` (new: XHR upload with progress); `src/i18n/strings/{storage,settings,search,home}.ts`; `src/features/search/SearchScreen.tsx` and `src/features/home/LatestRow.tsx` (LATER 7/8 only); `docs/design-review/phase-3/{settings,search,home}-*` |
| P3-8 | `backend/scripts/bench_open.py`; `tests/integration/test_phase3_exit.py`; `README.md`; `docs/ROADMAP.md` (phase-3 exit); ledgers §7 numbers; integration fixes anywhere, each named in the PR |

`cli.py` is shared by P3-1 and P3-5: each adds one sub-command in its own function; P3-5 rebases on P3-1.

---

## 4. Contracts (P3-0, lead, before any other package)

### 4.1 `settings/defaults.py` (additions; every figure a cap or a default the owner can change in E55)

```
# storage roots (ARCHITECTURE 8.4 / 8.7)
ROOT_MARKER_NAME = ".oneshelf-root"                 # JSON {root_id, kind, install_id, created_at}
ROOT_RECHECK_S = 60                                 # background re-stat of every marker
CONTENT_LIBRARY_DIR = "library"; CONTENT_STAGING_DIR = ".oneshelf/staging"; BACKUP_DEFAULT_SUBDIR = ".oneshelf/backups"
CONTENT_MIN_FREE_BYTES_DEFAULT = 20 * GiB           # O-20 floor; E55 changes it
PATH_COMPONENT_MAX_BYTES = 120
# downloads (O-16, O-17)
DOWNLOAD_WORKERS = 2; DOWNLOAD_MAX_RUNNING_PER_SOURCE = 1
DOWNLOAD_REQUEST_MAX_UNITS = 500
DOWNLOAD_RETRY_BASE_S = 60; DOWNLOAD_RETRY_MAX_S = 6 * 3600; DOWNLOAD_MAX_ATTEMPTS = 8   # full jitter
DOWNLOAD_PREEMPT_BACKOFF_S = 30                     # a preempted job waits this long, no attempt consumed
DOWNLOAD_CHUNK_BYTES = 256 * KiB                    # preemption is checked between chunks
DOWNLOAD_JOB_RETENTION_S = 7 * 86400                # done/cancelled jobs pruned after this (API-ASYNC-007)
DOWNLOADS_NEVER = ("webtoon", "tapas")              # not an owner setting (terms)
SOURCE_DOWNLOADS_DEFAULT = {"mangadex": True, "gutenberg": True, "3asq": True, "noorbook": False,
    "safahat": True, "arxiv": True, "standardebooks": True, "local": False, "fake": True}
AUTO_DOWNLOAD_MAX_NEXT = 3                          # O-20; profile setting auto_download.next_units 0..3, default 0
# CBZ (written by downloads, read by the reader and the importer)
CBZ_MAX_BYTES = 2 * GiB; CBZ_MAX_PAGES = 2000; CBZ_MAX_ENTRIES = 4000; CBZ_MAX_RATIO = 100
# imports (O-18)
IMPORT_MAX_BYTES = {"cbz": CBZ_MAX_BYTES, "epub": BOOK_MAX_BYTES, "pdf": PDF_MAX_BYTES}
IMPORT_NAME_MAX_CHARS = 200
# reader, local files
LOCAL_OPEN_HANDLES = 8                              # LRU of open CBZ zip handles
# backup (O-19)
BACKUP_TIME_DEFAULT = "04:30"; BACKUP_KEEP_DAILY_DEFAULT = 7; BACKUP_KEEP_WEEKLY_DEFAULT = 4
BACKUP_STEP_PAGES = 1024; BACKUP_STEP_SLEEP_S = 0.02      # sqlite3 backup(pages=, sleep=) on the HDD
BACKUP_CATCH_UP_DELAY_S = 600                       # a missed nightly run starts this long after startup
# speed targets (§5)
TARGET_LOCAL_RAM_OPEN_MS = 150; TARGET_LOCAL_DISK_OPEN_MS = 400; TARGET_LOCAL_EPUB_FIRST_OPEN_MS = 1000
TARGET_PREEMPT_MS = 500; TARGET_BACKUP_WRITE_STALL_MS = 250; TARGET_LOCAL_INDEX_LOAD_MS = 150
```

`config.py`: `content_dir` (`ONESHELF_CONTENT_DIR`, default `{data_dir}/content`), `backup_dir`
(`ONESHELF_BACKUP_DIR`, default `{content_dir}/.oneshelf/backups`). No setting widens a policy in §0.1.

### 4.2 Migration `0004_files.sql`

```sql
CREATE TABLE storage_roots (
    kind       TEXT PRIMARY KEY CHECK (kind IN ('data','cache','content','backup')),
    root_id    TEXT NOT NULL,                       -- the UUID written in that root's marker file
    adopted_at TEXT NOT NULL
) STRICT;
CREATE TABLE local_files (
    unit_id    TEXT PRIMARY KEY REFERENCES units(id),
    rel_path   TEXT NOT NULL UNIQUE,                -- relative to the content root; never absolute
    format     TEXT NOT NULL CHECK (format IN ('cbz','epub','pdf')),
    size_bytes INTEGER NOT NULL CHECK (size_bytes > 0),
    sha256     TEXT NOT NULL CHECK (length(sha256) = 64),
    page_count INTEGER CHECK (page_count IS NULL OR page_count > 0),
    meta_json  TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(meta_json)),   -- cbz: {"pages": [member names]}
    origin     TEXT NOT NULL CHECK (origin IN ('download','import')),
    created_at TEXT NOT NULL
) STRICT;
CREATE TABLE file_ops (                             -- the commit journal (ARCHITECTURE 8.7)
    id          TEXT PRIMARY KEY,
    op          TEXT NOT NULL CHECK (op IN ('add','delete')),
    unit_id     TEXT NOT NULL,
    rel_path    TEXT NOT NULL,
    staged_path TEXT,                               -- relative to the content root; 'add' only
    entry_json  TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(entry_json)),   -- the local_files row to write
    created_at  TEXT NOT NULL
) STRICT;
CREATE TABLE file_jobs (
    id              TEXT PRIMARY KEY,
    kind            TEXT NOT NULL CHECK (kind IN ('download','import')),
    unit_id         TEXT REFERENCES units(id),      -- import: set when committed
    requested_by    TEXT REFERENCES profiles(id) ON DELETE SET NULL,
    state           TEXT NOT NULL CHECK (state IN ('queued','running','waiting','done','failed','cancelled')),
    wait_reason     TEXT CHECK (wait_reason IS NULL OR wait_reason IN
                      ('backoff','preempted','storage','space','paused','source_disabled')),
    attempts        INTEGER NOT NULL DEFAULT 0,
    next_attempt_at TEXT,
    error_code      TEXT,
    import_json     TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(import_json)),   -- name, type, direction, language, work_id
    created_at      TEXT NOT NULL,
    updated_at      TEXT NOT NULL
) STRICT;
CREATE UNIQUE INDEX file_jobs_one_active ON file_jobs(unit_id)
    WHERE kind = 'download' AND state IN ('queued','running','waiting');
CREATE INDEX file_jobs_state ON file_jobs(state, created_at);
CREATE INDEX file_jobs_requester ON file_jobs(requested_by, created_at);
CREATE TABLE household_settings (                   -- owner-written household settings (E55)
    key        TEXT PRIMARY KEY,
    value_json TEXT NOT NULL CHECK (json_valid(value_json)),
    updated_at TEXT NOT NULL
) STRICT;
```

`file_jobs` is shared, not per-profile: its member queries filter `requested_by = ?` (P-1) and
`test_profile_scoping.py` lists it as "shared with requester attribution". Profile setting `auto_download`
(`{"next_units": 0..3}`) lives in `profile_settings` (no migration).

### 4.3 `files/` contracts

`files/types.py` (dataclasses, no I/O):
- `RootKind = Literal["data","cache","content","backup"]`; `RootState = Literal["ok","unavailable","unadopted"]`;
  `RootStatus(kind, path: Path, state, root_id: str | None, free_bytes: int | None, total_bytes: int | None)`.
- `LocalFormat = Literal["cbz","epub","pdf"]`; `LocalFile(unit_id, rel_path, format, size_bytes, sha256,
  page_names: tuple[str, ...], page_count: int | None, origin, created_at)` with `version` = `sha256[:12]`.
- `StagedFile(path: Path, format, size_bytes, sha256, page_names, page_count)`.
- `JobState`, `WaitReason` (as the SQL checks); exceptions `StorageUnavailable`, `StorageFull`, `CbzInvalid(reason)`.

`ContentStore` protocol (`files/content.py`, implemented by P3-1; `tests/fakes/content_store.py`
`FakeContentStore` implements it in memory over a temp dir for P3-2/P3-3/P3-4):
```python
class ContentStore(Protocol):
    def status(self) -> RootStatus: ...
    def staging_dir(self, job_id: str) -> Path: ...          # {content}/.oneshelf/staging/{job_id}/, created; StorageUnavailable
    def discard_staging(self, job_id: str) -> None: ...
    def ensure_space(self, need_bytes: int) -> None: ...     # StorageFull below the floor (E55 content_min_free)
    def commit(self, conn: Connection, staged: StagedFile, *, unit_id: str, target_rel: str,
               origin: Literal["download","import"]) -> LocalFile: ...   # journal 'add'; then LocalIndex.put
    def delete(self, conn: Connection, unit_id: str) -> bool: ...        # journal 'delete'; LocalIndex.remove first
    def path_of(self, entry: LocalFile) -> Path: ...         # absolute; no I/O
    def recover(self, conn: Connection) -> RecoveryReport: ...           # startup; idempotent
```

**Journal (P3-1).** *Add:* (1) staged file complete, `fsync(file)`, `fsync(staging dir)`; (2) insert
`file_ops('add', staged_path, rel_path, entry_json)`, commit; (3) `mkdir -p` the target folder, `os.replace(staged,
target)`, `fsync(target dir)`; (4) one transaction: insert `local_files`, delete the op; (5) `LocalIndex.put`.
*Delete:* (1) `LocalIndex.remove`, insert `file_ops('delete')`, commit; (2) unlink, `fsync(dir)`; (3) one
transaction: delete `local_files` row and the op. *Recovery* (startup, before serving, only when the content root
is `ok`; otherwise every op stays pending): pending add — target exists with the journal's size → step 4; staged
exists → steps 3–4; neither → drop the op and requeue its job. Pending delete → unlink if present, step 3. Then
staging folders with no active job are removed; files under `library/` with no row are **reported, never
deleted** (`RecoveryReport.strays`).

**Roots (P3-1).** Each root has a marker `{root_id, kind, install_id}`; `storage_roots` remembers the ids.
`ok` = marker present and matches; `unavailable` = the database knows the root but the marker is missing or
different (an unmounted disk shows an empty mount point) — never written to, local files of that root unavailable,
pending ops untouched; `unadopted` = no record yet and the folder is empty → the marker is written at first use
(content, backup) or at startup (data, cache). Replacing a disk is E51 `adopt` (owner). **Data-root guard:** if the
database is new (no profile) but the content root's marker carries an `install_id`, startup refuses to create a
fresh library (`/api/ready` false, log names the cause) until `python -m oneshelf.cli adopt-root data` — so a
missing `/data` mount never silently becomes an empty install. A cache root that is `unavailable` turns the disk
tier off (RAM only) with a warning in E50.

`files/local_index.py` (implemented in P3-0): `LocalIndex.load(conn) -> LocalIndex` (one `SELECT` via
`content_repo.list_local_files`); `get(unit_id) -> LocalFile | None` (dict read, no lock on the read path);
`usable(unit_id) -> LocalFile | None` (`None` unless the content root state is `ok`); `put`, `remove`,
`set_root_state(state)`, `count(unit_ids: Iterable[str]) -> int`. Readers use `usable`.

`files/cbz.py` (implemented in P3-0; downloads write, reader and importer read):
- `write_cbz(dest: Path, pages: Sequence[Path], *, info: ComicInfo | None) -> StagedFile` — `ZIP_STORED`,
  members `0001.jpg` … (extension from the sniffed type), `ComicInfo.xml` first when given, sha256 while writing,
  `fsync`.
- `inspect_cbz(path: Path) -> CbzInfo(page_names, comic_info)` — raises `CbzInvalid` on: bad magic; more than
  `CBZ_MAX_ENTRIES` entries or `CBZ_MAX_PAGES` images; unsafe names (`books.safe_member`); symlink entries
  (Unix mode bits); encrypted entries; nested `.zip/.cbz/.rar/.7z`; any entry ratio over `CBZ_MAX_RATIO` or
  total over `CBZ_MAX_BYTES`; zero images. Pages = entries whose name ends in `.jpg/.jpeg/.png/.webp/.gif`
  (anything else ignored, except `ComicInfo.xml`), in natural order (`page2` before `page10`), folders flattened in
  path order.
- `read_member(z: zipfile.ZipFile, name: str, *, max_bytes: int) -> bytes`; `parse_comic_info(data: bytes) ->
  ComicInfo(title, series, number, volume, language_iso, web, manga_rtl: bool | None)` via `defusedxml`;
  `comic_info_xml(info) -> bytes`.

`files/paths.py`: `safe_component(text: str, max_bytes: int = PATH_COMPONENT_MAX_BYTES) -> str` (NFC, drops
`/ \ NUL` and control characters, trims dots/spaces, cuts on a UTF-8 boundary, never empty, never `.`/`..`);
`target_rel(source_id, work_title, work_id, unit_label, unit_id, ext) -> str` =
`library/{source_id}/{safe(work_title)} [{work_id[:8]}]/{safe(unit_label)} [{unit_id[:8]}].{ext}`.

`files/household_repo.py`: `get_files_settings(conn) -> FilesSettings` (defaults merged), `put_files_settings(conn,
s) -> None`; `FilesSettings(backup_enabled=True, backup_time="04:30", keep_daily=7, keep_weekly=4,
downloads_paused=False, content_min_free_gib=20, source_downloads: dict[str, bool] = {})` (overrides of
`SOURCE_DOWNLOADS_DEFAULT`; `DOWNLOADS_NEVER` ignores any override). `source_download_allowed(settings, source_id)
-> bool`.

`files/jobs_repo.py` (implemented in P3-0; used by the download engine, the import worker and E46–E49/E54):
`insert_download(conn, unit_id, requested_by) -> JobRow | None` (None when the partial unique index already holds
an active job), `insert_import(conn, requested_by, import_meta) -> JobRow`, `get(conn, job_id) -> JobRow | None`,
`transition(conn, job_id, state, *, wait_reason=None, error_code=None, next_attempt_at=None, attempts=None,
unit_id=None) -> JobRow` (one commit), `next_runnable(conn, kind, now) -> list[JobRow]`, `list_for(conn,
profile_id | None, scope) -> list[JobRow]` (`None` = all, owner), `requeue_running(conn) -> int` (startup),
`prune_finished(conn, older_than) -> int`.

### 4.4 Source stack changes (`sources/base.py`, `http.py`, `governor.py`, `core/diskcache.py`)

- `Ticket(priority, *, preemptible: bool = False)`; only `BACKGROUND` tickets may be preemptible (assert).
- `Governor.better_waiting(url: httpx.URL, ticket: Ticket) -> bool`: true when a waiter with a lower priority
  value is blocked on a bucket this URL charges.
- `SourceHttp.download(...)`, unchanged signature: with a preemptible ticket it (a) between chunks of
  `DOWNLOAD_CHUNK_BYTES` asks `better_waiting` and, if true, stops, keeps the partial file plus a sidecar
  `{dest}.validator` (strong `ETag` or `Last-Modified` of the first response) and raises
  `SourceError("preempted")`; (b) when `dest` and its sidecar exist, sends `Range: bytes={size}-` and `If-Range`;
  `206` with a matching `Content-Range` appends, `200` restarts from 0, no validator → restart. Adapters are
  untouched (all six `fetch_book` pass their ticket through; a P3-0 test asserts it on `FakeSourceHttp`).
  `SourceError` code `preempted` never reaches the API.
- `DiskCache.get(key, *, promote: bool = True)` — the download engine reads cached pages and books with
  `promote=False` so a downloaded series does not flush the RAM tier.

### 4.5 HTTP contract (`api/schemas.py`, mirrored in `types.ts`)

Additive fields: `Unit.local: "none" | "ready" | "unavailable"` (from `LocalIndex`); `Track.local_units: int`;
`ReaderContext.local: bool`; `SourceInfo.downloads: "allowed" | "off" | "never"`; `MeSettings.auto_download:
{next_units: 0..3}`.

| # | Method & path | Who | Body → answer |
|---|---|---|---|
| E46 | `GET /api/files/jobs?scope=active\|finished` | profile | → `FileJobList {jobs: FileJob[], paused: bool}`; members: own jobs; owner: all; titles filtered (P-9; a job whose work is hidden for the viewer is omitted) |
| E47 | `POST /api/files/downloads` | profile (O-17) | `DownloadRequest {unit_ids?: Id[1..500], track_id?: Id, scope?: "all"\|"unread"}` (exactly one of `unit_ids`/`track_id`) → `DownloadResult {created: FileJob[], skipped: {unit_id, reason: "already_local"\|"queued"\|"not_readable"\|"source_policy"}[]}` |
| E48 | `POST /api/files/jobs/{id}/cancel` | requester or owner | → `FileJob`; another member's job → 404 |
| E49 | `POST /api/files/jobs/{id}/retry` | requester or owner | → `FileJob` (only `failed`/`cancelled`; else 409 `VALIDATION_FAILED`) |
| E50 | `GET /api/storage` | owner | → `StorageStatus {roots: StorageRoot[], content_files: int, content_bytes: int, strays: int}`; `StorageRoot {kind, state, free_bytes, total_bytes}` |
| E51 | `POST /api/storage/{kind}/adopt` | owner | → `StorageRoot`; only from `unavailable`/`unadopted` with an empty folder, else 409 |
| E52 | `DELETE /api/files/units/{unit_id}` | owner | → 204; not local → 404; root unavailable → 503 `STORAGE_UNAVAILABLE` (INV-18) |
| E53 | `DELETE /api/files/works/{work_id}` | owner | → `DeleteFilesResult {deleted: int}` (each file its own journal op) |
| E54 | `PUT /api/files/imports?name=&type=&direction=&language=&work_id=` | owner (O-18) | raw body, `Content-Length` required → `202 FileJob` (kind `import`); over the cap → 413 `IMPORT_TOO_LARGE` |
| E55 | `GET/PUT /api/settings/files` | owner | `FilesSettings` (§4.3; `backup_time` `HH:MM`, `keep_daily` 1–60, `keep_weekly` 0–52, `content_min_free_gib` 1–10 000) |
| E56 | `GET /api/backups` · `POST /api/backups` | owner | → `BackupList {items: BackupItem[], running: bool, last_error_code, next_run_at, location_state}`; POST → 202 (409 when one is running) |

`FileJob {id, kind, state, wait_reason, unit_id, work_id, work_title, unit_label, source_id, pages_done,
pages_total, received_bytes, total_bytes, attempts, next_attempt_at, error_code, created_at, updated_at, mine}`.
`BackupItem {name, created_at, size_bytes, schema_version, verified}`. New error codes (`core/errors.py`):
`STORAGE_UNAVAILABLE` (503), `STORAGE_FULL` (507), `NOT_DOWNLOADABLE` (409, E47 when every unit is skipped for
policy), `IMPORT_INVALID` (422, with `reason`), `IMPORT_TOO_LARGE` (413).

### 4.6 Wiring and stubs

- `reader.service.classify_unit(registry, caches, local_index, unit, track, work) -> tuple[Kind, PageSource |
  None]` — the existing `_classify`, made public and network-free (a source without `book_format` classifies
  `epub|pages` as "book", format resolved at job time); P3-3 adds the local-first branch.
- `app.py` lifespan: roots → `ContentStore.recover` → `LocalIndex.load` → download engine, import worker, backup
  scheduler (each `try/except NotImplementedError` like `warm_on_start`, so stubs keep the app booting);
  shutdown stops the engine, the import worker and the scheduler before the fetcher. Routers `downloads, storage, imports, backups` included.
- `progress/service.write` calls `files.auto_download.notify_progress(profile_id, unit_id)` after the commit (a
  no-op stub until P3-2); never blocks or fails the PUT.
- Registry registers `local` (`sources/local.py` stub: `info` = id `local`, name `ملفاتي · My files`, kinds
  `manga, comic, book`, capabilities `search, work, catalog`, no host classes, status `ok`).
- Frontend: `types.ts` (all of §4.5), `keys.ts` (`keys.files.jobs(scope)`, `keys.storage`, `keys.filesSettings`,
  `keys.backups`; E47/E48/E49 invalidate `files.jobs` and `tracks.units` of the affected tracks; E52/E53 also
  `work(workId)`), route `/downloads` (inside the shell, `RequireProfile`), stub screen, string skeletons.

### 4.7 P3-0 acceptance tests

- `test_migration_0004.py`: applies on a phase-2 database (snapshot taken first); the partial unique index refuses
  a second active download of one unit and allows one after `done`; deleting a profile sets `requested_by` NULL.
- `test_local_index.py`: `load` over 20 000 rows ≤ `TARGET_LOCAL_INDEX_LOAD_MS` warm (S-14); `usable` is `None`
  when the root state is not `ok`; `put/remove` visible to readers in other threads.
- `test_cbz.py::test_inspect_cbz_refuses[...]` — one case per refusal in §4.3 (Review Focus 3, fixtures generated
  in the test); `test_write_then_inspect_round_trip` (natural order, ComicInfo first, sha256 matches the file);
  `test_read_member_caps_size`.
- `test_paths.py`: Arabic titles kept; `../x`, `a/b`, NUL, 300-byte titles, `.` and empty → safe; never escapes
  `library/`.
- `test_http_resume.py::test_preemptible_download_yields_and_resumes` (Review Focus 5): a MockTransport stream of
  40 chunks; a VIEW waiter appears after chunk 10 → `preempted`, partial kept; next call sends `Range` + `If-Range`
  and appends on 206; a 200 answer restarts; no validator → restart; a non-preemptible ticket never yields.
  `test_every_book_adapter_forwards_its_ticket`.
- `test_governor_better_waiting.py`: true only for a better, blocked waiter on a shared bucket.
- `test_household_repo.py`: defaults; WEBTOON override `true` still not allowed.
- `test_jobs_repo.py`: a second active download of a unit returns None; `transition` is one commit; `list_for`
  with a member id returns only that member's jobs; `requeue_running` turns `running` into `queued`.
- Frontend `keys.test.ts` additions. All command sets green; ARCHITECTURE updated (§3 `files/`, §5 schema 0004,
  §6 E46–E56, §8.4 roots, new §8.7 "Files", §10 phase-3 invariants mapped to tests, §12 volumes/config, §15.2);
  DESIGN.md §7 "Downloads" and "Storage & backup" layout entries.

---

## 5. Speed and I/O targets (HDD-only server; measured, not assumed)

| # | Target | Proof |
|---|---|---|
| **S-10** | Local **CBZ** first page (E29 + E30 + E31(0)) ≤ **150 ms** from the RAM tier, ≤ **400 ms p95** from the content HDD (RAM cold), network disabled, zero adapter calls, `X-OneShelf-Cache: ram\|local` | local: `test_local_speed.py` (adapters raise, path proven); live: `bench_open.py --local --cold-ram` (P3-8, V-8) |
| **S-11** | Local **EPUB** first spine item ≤ **1 s** on first ever open (sanitize included), ≤ 150 ms RAM / ≤ 400 ms p95 disk after; local **PDF**: S-7 unchanged (≤ 400 ms disk incl. render, ≤ 150 ms RAM) | same files |
| **S-12** | Downloads never delay the reader: (a) with a download job running on a class of concurrency 2 against a fake source of latency L, a VIEW page completes ≤ L + 50 ms (S-4 method); (b) on a concurrency-1 class a preemptible book download yields and the VIEW request starts ≤ **500 ms** after it queued; (c) live: S-1 median and S-6 p95 stay within their phase-1 targets while a 3-chapter download runs | (a)(b) `test_download_speed.py` (P3-2) + `test_http_resume.py` (P3-0); (c) `bench_open.py --during-download` |
| **S-13** | Nightly backup never stalls a user write: a progress PUT during an online backup of a 64 MB database completes ≤ **250 ms** p95; live: backup duration and S-6 p95 during a backup recorded | `test_backup.py` (P3-5); `bench_open.py --during-backup` |
| **S-14** | Startup: `LocalIndex.load` ≤ **150 ms** for 20 000 files warm; journal recovery and stray scan never delay `/api/ready` beyond the migration step (stray scan runs in the background) | `test_local_index.py`; live number recorded |

Rules behind the numbers: CBZ members are `ZIP_STORED` (one seek + one read per page; no inflate); open CBZ
handles are kept in an LRU (`LOCAL_OPEN_HANDLES`); local pages enter the RAM tier only (namespace `local_pages`;
the CBZ is their disk copy, like `book_res`); the download engine reads caches with `promote=False`, writes only to
the content disk (never the cache or database disk, ARCHITECTURE §8.4 / PERF-DISK-007), and commits the
database once per job, not per page (PERF-DB-009). If S-12c or S-13 misses on the home server, the next step is a
measurement (`iostat -x`, `Server-Timing`), then `ionice` for the engine/backup threads (PERF-DISK-008) — never a
lower `synchronous`.

---

## 6. Work packages

### P3-0 — Lead: contracts, stubs and shared pure modules

**Skills & references:** TDD, verification, code review. DB-MIGRATION-001, DB-STORAGE-007 (files on disk, paths in
the database), ARCH-STORAGE-001 (local filesystem + metadata DB), API-MEDIA-005 (HTTP `Range`), API-MEDIA-009
(safe media handling), API-EVOL-001 (additive changes), PERF-CONC-002 (bounded queues).

- [ ] Write the §4.7 tests (fail), then §4.1–§4.6; run both command sets; commit
  `feat(contracts): phase-3 files, downloads, import, backup`.
- [ ] ARCHITECTURE, DESIGN.md §7 and the ledgers' "Downloads (phase 3)" line (policy + reason, one line each);
  commit `docs: phase-3 contracts`.

### P3-1 — Storage roots, commit journal, content store, delete files

**Owns:** §3. **Consumes:** §4.2, §4.3, `LocalIndex`. **Skills & references:** TDD, systematic-debugging,
verification, code review. DB-STORAGE-007, ARCH-STORAGE-001, PERF-DISK-003 (fsync cost), PERF-DISK-007, FEAT-REL-005
(integrity checker), FEAT-REL-006 (bulk-delete safety), UX-ERROR-003 (destructive confirmation — for P3-6's dialog).

1. `files/storage.py`: `StorageRoots.open(config, conn) -> StorageRoots` (markers, `storage_roots` rows, data-root
   guard with `install_id` written once to `app_meta`, cache-root fallback), `status(kind) -> RootStatus` (`shutil.disk_usage`, no write), `recheck()` every
   `ROOT_RECHECK_S` on a daemon thread, pushing content state into `LocalIndex.set_root_state`, `adopt(kind)`.
2. `files/journal.py` + `files/content.py`: `ContentStoreImpl` per §4.3 (journal add/delete, recovery, strays,
   staging, `ensure_space` against `FilesSettings.content_min_free_gib`); `content_repo.py` gains the SQL.
   Crash points are injectable (`_crash_at: str | None`, tests only).
3. Routes E50–E53 (`api/storage.py`); E52/E53 delete only `local_files` (never shelf, progress, units — INV-10)
   and refuse with 503 while the content root is not `ok` (INV-18).
4. `cli.py adopt-root <kind>` (prompts for confirmation; prints what will change). `deploy/compose.yaml`: `/content`
   and `/backup` volumes (`ONESHELF_CONTENT_HOST_DIR`, `ONESHELF_BACKUP_HOST_DIR`), `TZ`; `.env.example` lines.

**Acceptance tests:** `test_storage.py` — first start writes markers for data/cache; `test_unmounted_content_root_is_unavailable_not_deleted`
(Review Focus 1: records exist, marker gone → `unavailable`, `LocalIndex.usable` → None, no row or op touched,
E52 → 503; marker back → `ok` within one recheck); data-root guard (new DB + content marker with an install id →
not ready); adopt flows. `test_journal.py::test_crash_at_each_commit_point_recovers_idempotently[after_fsync,
after_op_row, after_rename, after_db]` (Review Focus 2: recovery run twice ends in the same state — file listed
once, no op left, or the job requeued and no file listed); delete crash points likewise; strays reported, not
deleted. `test_content.py`: `ensure_space` raises `StorageFull` under the floor; `target_rel` collisions get a
distinct name. `test_storage_api.py`: E50/E51 owner only (member 403, locked owner 401). `test_delete_files_api.py`:
`test_delete_files_keeps_shelf_and_progress` (INV-10), `test_removing_from_shelf_keeps_files`, E53 count, a
member → 403.

### P3-2 — Download engine (queue, CBZ, resume, retry/backoff, auto-download)

**Owns:** §3. **Consumes:** §4.2–§4.6, `FakeContentStore` (until P3-1 merges), `cbz.write_cbz`, `classify_unit`,
`FakeAdapter`. **Skills & references:** TDD, systematic-debugging, verification, code review. LIB-FEATURE-031
(background job queue with visible status), API-ASYNC-001/004/006/007 (status resource, cancel, polling hints,
retention), API-REL-002 (backoff + full jitter, `Retry-After`), PERF-CONC-002/005, PERF-DB-009, FEAT-OFFLINE-010
(offline downloads), INV-8/16.

1. `files/eligibility.py`: `check(conn, registry, local_index, settings, profile_id | None, unit_id) ->
   Literal["ok","already_local","queued","not_readable","source_policy"]` — requester's filter and hidden sources,
   `classify_unit` ∈ {pages, epub}, `source_download_allowed`, not in `DOWNLOADS_NEVER`.
2. Job rows only through `files/jobs_repo.py` (§4.3); prune finished jobs after `DOWNLOAD_JOB_RETENTION_S` once
   a day; every state change one commit.
3. `files/downloads.py` `DownloadEngine(db_path, registry, caches, fetcher, store, local_index)`: `DOWNLOAD_WORKERS`
   threads, at most `DOWNLOAD_MAX_RUNNING_PER_SOURCE` running per source, FIFO by `created_at`; re-checks
   eligibility when a job starts (Review Focus 4); `pause()/resume()` from `FilesSettings.downloads_paused`;
   in-memory progress map merged into E46.
   - **Pages job:** descriptor from the descriptor cache, else `adapter.page_descriptor(ticket=BACKGROUND)`;
     each page: `caches.pages.get(key, promote=False)` else `adapter.fetch_page` at BACKGROUND (one in flight per
     job), `core.imagecheck`, then a full decode once (`reader.verify` decode function) → `staging/{job}/NNNN.ext`
     (temp + rename). Staging keeps `desc.json`; a changed descriptor version wipes staging. Then
     `cbz.write_cbz` (ComicInfo: work title, unit number/volume/title, language, `Manga=YesAndRightToLeft` for
     `rtl`, source URL) → `store.commit`.
   - **Book job:** `caches.books.get(promote=False)` → copy; if the reader is downloading it (`fetcher.book_state`)
     wait and copy; else `adapter.book_file` + `fetch_book` into `staging/{job}/book.part` with a **preemptible**
     BACKGROUND ticket (resume per §4.4) → `books.validate_book` (+ PDF `info` through the worker pool for the
     page count) → commit as `epub`/`pdf`.
   - **Errors:** `rate_limited`/`unavailable`/network → `waiting(backoff)`, `next_attempt_at` = max(`Retry-After`,
     full-jitter backoff from `DOWNLOAD_RETRY_BASE_S` to `DOWNLOAD_RETRY_MAX_S`), `failed` after
     `DOWNLOAD_MAX_ATTEMPTS`; `preempted` → `waiting(preempted)` for `DOWNLOAD_PREEMPT_BACKOFF_S`, no attempt;
     `StorageUnavailable` → `waiting(storage)`, `StorageFull` → `waiting(space)` (both re-checked on root/space
     change, no attempt); source disabled → `waiting(source_disabled)`; `not_found`, `robots_disallowed`,
     `forbidden_host`, `capability`, `too_large`, `parse_error`, `BookInvalid`, `CbzInvalid`, not eligible →
     `failed` with `error_code`. Cancel stops at the next page/chunk and discards staging.
   - **Restart:** jobs `running` at startup become `queued` (staging kept → resume).
4. Routes E46–E49 (`api/downloads.py`), thin.
5. `files/auto_download.py` `notify_progress(profile_id, unit_id)`: when the profile's `auto_download.next_units`
   = N > 0, queues the next N units in track order (`navigation`, INV-24) that pass `check`, once per
   (profile, unit) per process (memo), on the engine's thread — the PUT never waits.

**Acceptance tests:** `test_eligibility.py` — each reason; WEBTOON/Tapas never even with an override; Noor Book
`source_policy` by default; a hidden source or filtered work → `not_readable`. `test_downloads.py` (FakeAdapter,
FakeContentStore, fake clock): `test_pages_job_builds_cbz_in_reading_order`; `test_cached_pages_are_reused_without_fetch_or_promotion`;
`test_kill_mid_download_resumes_without_half_files` (Review Focus 2: stop the engine after 5 of 12 pages, new
engine → 7 fetches, one commit, nothing listed before it); `test_unit_turning_unreadable_fails_job_without_fetch`
(Review Focus 4: access level to `link`, source hidden for requester, unit `external`, source disabled →
`waiting`); `test_backoff_respects_retry_after_and_caps_attempts`; `test_permanent_errors_fail_at_once[*]`;
`test_book_job_copies_from_books_cache`; `test_book_job_preempted_by_view_resumes` (Review Focus 5);
`test_disk_full_waits_and_resumes`; `test_one_running_job_per_source`; `test_cancel_discards_staging`;
`test_job_writes_db_only_on_state_changes` (sqlite trace: ≤ 1 write per transition, 0 per page).
`test_auto_download.py`: off by default (INV-8); N = 2 queues exactly the next two eligible units; never for a
policy-excluded source; the PUT returns before any job row exists. `test_downloads_api.py`: E47 by `unit_ids` and
by `track_id` + `scope=unread` (skipped reasons listed); a member sees only own jobs in E46 and gets 404 cancelling
another's; owner sees all; a job of a work hidden for the viewer is omitted; `NOT_DOWNLOADABLE` when all skipped
for policy. `test_download_speed.py`: S-12(a)(b).

### P3-3 — Readers prefer local files (INV-11)

**Owns:** §3. **Consumes:** `LocalIndex.usable`, `ContentStore.path_of` (`FakeContentStore` until P3-1),
`cbz.read_member`, `classify_unit`. **Skills & references:** TDD, systematic-debugging, verification, code review.
LIB-ARCH-007 (reading from inside archives), LIB-FEATURE-033 (offline access), PERF-CACHE-008 (in-process L1),
PERF-DISK-002/010, INV-11.

1. `classify_unit`: after the filter/hidden checks in `_load` (unchanged order — a filtered unit is 404 even when
   local), `local_index.usable(unit.id)` → `cbz` → `("pages","images")`, `epub` → `("epub", None)`, `pdf` →
   `("pages","pdf")`, regardless of the unit's `availability` or the source's status (a local unit of a source
   that is now `link`-only or offline still opens). `UnitRef` gains `local: LocalFile | None`; `ReaderContext.local`.
2. `reader/local.py` `LocalPages(store, mem)`: `descriptor(entry) -> PageDescriptor` (items = page names,
   `version` = `entry.version`, quality `local`); `page(entry, index) -> CachedFile` — RAM tier namespace
   `local_pages` (key `lpage:{unit_id}:{version}:{index}`), else read the member from an LRU of open zip handles
   (`LOCAL_OPEN_HANDLES`), `core.imagecheck`, put in RAM. No disk-cache write, no network, no database.
3. `fetcher.py`: page tasks for local units run `LocalPages.page` (same queue, priorities and promotion, no
   governor); `book_path(unit) -> Path` = the local file when usable, else the `books` cache entry — used by
   `epub.py` (`EpubStore._zip`) and the PDF render path. Book-derived keys include the file identity:
   `manifest:{unit_id}:{SANITIZER_VERSION}:{v}` / `spine:…:{v}:{i}` with `v` = `entry.version` or `c` for the cache
   file, so a downloaded edition never mixes with a cached one. PDF descriptors already carry the file hash.
4. `prefetch.py`: AHEAD/next-unit warm-up of local units reads from the CBZ (cheap) and never calls the adapter;
   `warm.py` warm-up promotes local pages for "Continue reading" units from the content disk.
5. `api/reader.py`: `X-OneShelf-Cache: ram|local` for local pages; same immutable URLs (`?v={version}.local`).
   `api/works.py`: `Unit.local` (`ready` / `unavailable` when the entry exists but the root is not `ok`) and
   `Track.local_units` from `LocalIndex` (memory only).
6. Local unit whose root is unavailable: classification falls back to the phase-1 path (cache, then source);
   `Unit.local = "unavailable"`; an imported unit (source `local`) has no fallback → `kind = "unavailable"`.

**Acceptance tests:** `test_local_classify.py` (each format; a filtered or hidden unit is still 404 with a file; a
downloaded unit whose source later marks it `external` or goes offline still opens from its file);
`test_local_pages.py` (natural order, RAM hit after first read, oversized member refused, handle LRU bound);
`test_local_open.py` — `test_downloaded_units_open_with_every_adapter_raising` (a CBZ, an EPUB and a PDF through
E29–E33 with the registry raising on any call — the offline exit criterion), `test_local_unit_falls_back_when_root_unavailable`
(Review Focus 1), `test_local_epub_keys_do_not_mix_with_cached_edition`, no database write on any of these reads
(sqlite trace). `test_local_speed.py`: S-10 and S-11 local halves.

### P3-4 — Local import (CBZ/EPUB/PDF) and the `local` source

**Owns:** §3. **Consumes:** `cbz.inspect_cbz`, `books.validate_epub/validate_pdf`, the PDF worker pool,
`ContentStore` (fake until P3-1), `LocalIndex`. **Skills & references:** TDD, systematic-debugging, verification,
code review. API-SEC-010 (request size limits), API-MEDIA-009, API-SEC-008 (untrusted files), LIB-FEATURE-008 and
LIB-UX-009 (embedded metadata first), INV-3, P-11.

1. `api/imports.py` E54: owner only; `Content-Length` required and ≤ `IMPORT_MAX_BYTES[type]` (else 413 before
   reading); the body streams (`request.stream()`) to `staging/{job}/upload.part` on the content disk with a running
   byte count (cap enforced again), never to `/tmp`; `name` ≤ `IMPORT_NAME_MAX_CHARS`, type from `name`'s
   extension and magic bytes (they must agree); `work_id` (optional) must be a `local` work. Returns 202 with the
   job (`jobs_repo.insert_import`); validation runs on `ImportWorker` (one daemon thread in `importer.py`,
   started by the lifespan) at BACKGROUND, so it never competes with the download workers.
2. `files/importer.py` `run_import(job)`: CBZ → `inspect_cbz` + every page `core.imagecheck` and one full decode;
   EPUB → `validate_epub`, then OPF title/creator/language via the existing parser; PDF → `validate_pdf` + the
   worker's `info` (page count, encrypted → refused). Any failure → job `failed` with `IMPORT_INVALID` reason,
   staging discarded, **no rows written** (Review Focus 3). Metadata: embedded first (ComicInfo / OPF), then the
   form fields, then the file name; direction from ComicInfo `Manga`, else the form, else `rtl` for Arabic
   language and `ltr` otherwise; `vertical` only when chosen.
3. `library/catalog_local.py`: `create_local_unit(conn, meta, work_id: str | None) -> (work_id, track_id,
   unit_id)` — a new work + track (`source_id = 'local'`, `source_key = 'local:{uuid}'`) + one unit, or a new unit
   appended to the chosen local work (`source_order` = max + 1; number from ComicInfo for display only, INV-24).
   Never groups files by title on its own (INV-3). Cover: CBZ first page / EPUB cover image / PDF page 1 render,
   through `core.imagecheck`, registered in the covers cache. Then `store.commit(origin="import")` in the same job.
4. `sources/local.py` `LocalAdapter(local_index, titles: LocalTitles)`: `search(q)` matches normalised titles of
   local works held in memory (`LocalTitles`, loaded at startup and updated by the importer; no database, no
   network); `get_work`/`list_units` from the same memory; `page_descriptor`/`fetch_page`/`book_file` raise
   `capability` (local units are read only through `LocalIndex`). Unrated; hideable per profile (O-8).

**Acceptance tests:** `tests/fixtures/import/` generated by a fixture script in the tests (no binary blobs over
200 KB in git). `test_importer.py`: CBZ with ComicInfo (title, number, RTL), EPUB (OPF title, Arabic), PDF (page
count); `test_hostile_import_leaves_no_file_and_no_rows[bomb, traversal, symlink, nested_zip, svg_page,
html_page, encrypted_entry, too_many_entries, no_images, epub_bomb, encrypted_pdf, truncated_pdf]`; magic/extension
mismatch refused. `test_local_source.py`: search by Arabic and Latin title, hidden for a profile → absent,
capability errors. `test_imports_api.py`: member → 403; missing/oversized `Content-Length` → 411/413; upload then
E46 shows `done`; the work opens through E29 as `pages`/`epub`; appending to a chosen local work orders units.

### P3-5 — Nightly backup, file settings, phase-2 LATER fixes

**Owns:** §3. **Consumes:** §4.1–§4.3, `StorageRoots` (backup root), `household_repo`. **Skills & references:** TDD,
systematic-debugging, verification, code review. DB-REPL-004 (backup API, not a file copy), ARCH-REL-009 (backup
with restore verification), DB-STORAGE-003, PERF-DB-013 (`synchronous` stays FULL), PERF-DISK-008, FEAT-DATA-009
(local backups).

1. `files/backup.py` `run_backup(config, roots) -> BackupItem`: a dedicated read connection,
   `src.backup(dst, pages=BACKUP_STEP_PAGES, sleep=BACKUP_STEP_SLEEP_S)` into `oneshelf-YYYYMMDD-HHMMSS.db.part` on
   the backup root; on the copy `DELETE FROM sessions`, `PRAGMA integrity_check` must be `ok`, schema version read;
   `fsync`, rename to `.db`, `fsync(dir)`, a sidecar `.json` (size, sha256, schema version, created_at). Retention
   after a success only: keep the newest `keep_daily` days and the newest per ISO week for `keep_weekly` weeks;
   never delete the last verified backup; only files matching the name pattern with a sidecar are ever pruned.
   Backup root `unavailable` → fails with `STORAGE_UNAVAILABLE`, nothing written elsewhere.
2. `files/scheduler.py`: one daemon thread, wakes every 60 s; runs at `backup_time` (server local time); a missed
   run starts `BACKUP_CATCH_UP_DELAY_S` after startup; one run at a time; last error kept in memory for E56.
3. Routes E55 (`GET/PUT /api/settings/files`) and E56 (`api/backups.py`); E55 PUT changes take effect without a
   restart (engine pause, floor, source policy, schedule).
4. `cli.py`: `verify-backup PATH` (opens a copy in a temp dir: integrity, schema not newer than the code, profile /
   shelf / progress counts) and `restore-backup PATH --into DIR` (writes a fresh data dir for a scratch instance;
   refuses a non-empty DIR and the live data dir).
5. Phase-2 LATER 3, 4, 5, 6, 11 (§7).

**Acceptance tests:** `test_backup.py` — the copy opens, has no sessions, keeps profiles/shelf/progress/pin hash
column; retention over 40 simulated days (fake clock) keeps 7 + 4 and never the last verified one; a stray `.db`
without a sidecar is never deleted; S-13 (a progress PUT during the backup ≤ 250 ms p95); backup root unavailable
→ error, no file. `test_scheduler.py`: runs once at the set minute, catch-up after a missed run, no double run.
`test_backups_api.py`: owner only; POST 202 then a listed item; 409 while running. `test_backup_restore.py` — the
exit criterion: two profiles with shelves and progress → backup → `restore-backup --into scratch` →
`create_app(scratch)` serves both profiles' shelves and progress unchanged.

### P3-6 — Frontend: downloads screen, work-page download and delete

**Owns:** §3. **Consumes:** §4.5, `keys`, DESIGN.md §13 components only. **Read `docs/DESIGN.md` in full first.**
**Skills & references:** TDD, systematic-debugging, verification, code review. UX-FB-006 (background task status),
UX-FB-007 (download progress), UX-PERF-001 (indicator by wait length), UX-ERROR-003 (destructive confirmation),
API-ASYNC-006 (polling); DESIGN.md §2/§14 review.

1. **Work page:** each chapter row with a readable unit gets an icon button (Lucide `Download`, accessible name
   "تنزيل الفصل 12" / "Download chapter 12") → E47; state on the row: queued (clock icon + "في الانتظار"),
   running (2 px `ProgressLine` under the row, determinate when `pages_total`/`total_bytes` is known), local
   (`HardDrive` icon + "على الخادم" / "On the server"), local-unavailable ("القرص غير متصل" / "Disk not connected").
   Work actions gain "تنزيل الكل / Download all" and "تنزيل غير المقروء / Download unread" (secondary text buttons;
   result toast with created and skipped counts). Nothing shown for `SourceInfo.downloads !== "allowed"` except
   one muted line for `never` ("هذا المصدر لا يسمح بحفظ نسخ دائمة" / "This source does not allow permanent copies").
   Owner: row menu "حذف الملف / Delete file" and work action "حذف ملفات هذا العمل / Delete this work's files" →
   confirmation dialog naming the count and size, saying shelf and progress stay (INV-10); imported files get the
   sentence "لا يمكن تنزيله مرة أخرى" / "It cannot be downloaded again".
2. **Downloads screen** (`/downloads`, linked from Settings and from the work page when the profile has jobs):
   sections "جارٍ / Active" and "انتهى / Finished" as hairline lists (title, chapter, source, state in words,
   progress line, cancel/retry quiet buttons); the owner sees every profile's jobs with the requester's name; a
   paused queue shows one line with the owner's "resume" button. Polls E46 every 2 s while a job is active, else
   not at all.
3. Strings in `downloads.ts`/`work.ts` (en + ar, plurals with `Intl.PluralRules`, sizes in `<bdi>`).

**Acceptance tests:** `WorkScreen.test.tsx` — "download button calls E47 with the unit", "a running job shows a
determinate progress line", "local units show On the server", "a never-source shows the line and no buttons",
"owner delete asks for confirmation and calls E52", "a member sees no delete". `DownloadsScreen.test.tsx` —
"member sees own jobs with cancel", "owner sees requester names", "retry on a failed job", "polling stops when
nothing is active", Arabic render. Lint, typecheck, tests, build green; screenshots (390×844, 1440×900,
Arabic/light, English/dark) of the work page with download states and the downloads screen.

### P3-7 — Frontend: settings (storage, backup, import, source policy, auto-download), polish

**Owns:** §3. **Consumes:** §4.5. **Read `docs/DESIGN.md` in full first.** **Skills & references:** TDD,
systematic-debugging, verification, code review. UX-FB-007, UX-PERS-007 (labelled switches), UX-ERROR-002,
UX-FORM-007; DESIGN.md §2/§14 review.

1. **Settings → التخزين والنسخ الاحتياطي / Storage & backup** (owner): one row per root (name in words — "المكتبة
   والإعدادات", "الذاكرة المؤقتة", "الملفات", "النسخ الاحتياطي"), state in words, free/total in `<bdi>`; an
   unavailable root explains "القرص غير متصل؛ لم يُحذف شيء" / "Disk not connected; nothing was deleted", with
   "اعتماد هذا القرص / Use this disk" (E51) behind a confirmation; content totals; "pause downloads" switch;
   minimum free space field; backup switch, time field, keep daily/weekly fields, the list of backups (date, size,
   verified) and "نسخ احتياطي الآن / Back up now" (E56).
2. **Settings → Sources:** an owner switch "السماح بالتنزيل / Allow downloads" per source (E55 `source_downloads`),
   absent for `never` sources with their one-line reason.
3. **Settings → Reading:** "تنزيل الفصول التالية تلقائياً / Download next chapters automatically": off / 1 / 2 / 3
   (`Segmented`), PATCH `me/settings` (O-20).
4. **Settings → استيراد ملفات / Import files** (owner): file input (`.cbz,.epub,.pdf`, several at once), per file:
   type, direction, language prefilled from the name, optional "add to an existing file work"; uploads one at a
   time via `src/api/upload.ts` (XHR with `upload.onprogress`, PUT E54, cancellable) with a determinate progress
   line, then the job state from E46; errors mapped from `IMPORT_INVALID` reasons to sentences.
5. **LATER 7:** "sources without search" becomes one line naming them, hidden while the query is a URL.
   **LATER 8:** "New on" tiles use the shelf tile width.
6. Strings in `storage.ts`/`settings.ts`/`search.ts`/`home.ts`.

**Acceptance tests:** `StorageSection.test.tsx` ("unavailable root shows not deleted", "adopt asks first",
"member sees no storage section"); `BackupSection.test.tsx` ("saving the time PUTs E55", "Back up now posts E56
and shows running"); `ImportSection.test.tsx` ("upload shows progress and the resulting job", "an IMPORT_INVALID
reason is shown as a sentence", "cancel aborts the XHR"); `SourcesSettings.test.tsx` ("owner toggles Allow
downloads", "never source has no switch"); `ReadingSettings` ("auto-download segmented PATCHes me/settings");
`SearchScreen.test.tsx`, `HomeScreen.test.tsx` for LATER 7/8. Screenshots of each changed screen per DESIGN.md §14.

### P3-8 — Integration, home-server checks, bench, docs, exit (after P3-0…P3-7 merge)

1. Rebase, run every command set, fix seams (each named in the PR).
2. `tests/integration/test_phase3_exit.py` with fakes: download a pages unit, a fake 3asq-style unit and an EPUB
   book → registry raising on every call → all three open (E29–E33); kill-and-restart mid-download (engine
   stopped, new app on the same dirs) → no half file, job resumes; content marker removed → units `unavailable`,
   rows intact, marker back → `ready`; backup → scratch restore.
3. `bench_open.py`: `--local` (downloaded CBZ/EPUB/PDF, RAM and `--cold-ram`), `--during-download N`,
   `--during-backup` (owner PIN read with `getpass`, never an argument). Run on the home server; numbers into
   `docs/source-ledger/{mangadex,3asq,gutenberg}.md` §7 and README.
4. Home-server session V-7…V-9 (§2) plus phase-2 LATER 9/10 and phase-1 LATER 1; results in the ledgers.
5. README: the three-disk + `/backup` layout and compose mounts, `TZ`, downloads (what each source allows and
   why), import, delete, the nightly backup and the restore steps (`verify-backup`, `restore-backup`, swapping
   `oneshelf.db` with the container stopped), in Arabic and English. ROADMAP phase-3 exit status.

---

## 7. Phase-2 review LATER items (`docs/reviews/phase-2.md` §4)

| # | Item | Phase 3 |
|---|---|---|
| 1 | Progress/shelf-patch routes ignore hidden sources | **Done** in the phase-2 fix round (46c73eb) |
| 2 | E28 covers carry no profile check | **P3-0 documents it** in ARCHITECTURE §4.5 next to "raw media URLs are not re-checked": a cover is reachable only by an opaque id the profile was given; a per-hit check would put a database read on a cache hit (P-7) |
| 3 | Unbounded per-adapter memory (`tapas.py` `_locked`/`_signed`, `safahat.py` `_no_file`/`_ref_book`) | **P3-5**: bounded like WEBTOON's `_MAX_REMEMBERED`; test `test_remembered_sets_are_bounded` per adapter |
| 4 | Standard Ebooks `fetch_book` accepts any path | **P3-5**: only `/ebooks/{key}/downloads/*.epub`; test `test_fetch_book_refuses_other_paths` (downloads make this a permanent-file path) |
| 5 | E43 has no single-flight | **P3-5**: wrap `adapter.latest` like the cover single-flight; test "two cold loads → one adapter call" |
| 6 | E19 access change leaves the unit memo | **P3-5**: E19 with a changed `access` clears `fetcher.unit_memo`; extend `test_access_change.py` |
| 7 | Search screen copy for sources without search | **P3-7** item 5 |
| 8 | Two tile sizes on Home | **P3-7** item 5 |
| 9 | WEBTOON cover `Referer` | **P3-8** home-server session (V-1 item 5); drop the header if the CDN does not need it |
| 10 | Tapas `X-Requested-With` | **P3-8** home-server session (V-2); send only what is required |
| 11 | `CatalogService.close()` joins each worker for 2 s in turn | **P3-5**: one shared deadline; test "close with 4 stuck workers returns in ≤ 2.2 s" |
| 12 | Stale local `main` ref | **Resolved**: `main` = `origin/main` = 2149bbb |
| S5 | arXiv reduced mode waits ~15 s behind robots on the first abs fetch | **Deferred** while `ARXIV_REDUCED = False`; P3-8 revisits only if V-4 flips it |

Phase-1 LATER 1 (robots fetch per MangaDex@Home node) stays a measurement item for P3-8.

## 8. Exit criteria (ROADMAP phase 3)

1. On the home server: download a MangaDex chapter, a 3asq chapter and a Gutenberg book, unplug the network,
   read all three (and `test_phase3_exit.py` green offline).
2. Kill the process mid-download and restart → no half file shown, the job resumes (INV-16/17; crash-point tests
   green; a real `podman kill` in V-9).
3. An unmounted content disk shows "unavailable", nothing deleted, everything back once remounted (INV-18).
4. The nightly backup runs at the set time with retention, and a backup restores into a scratch instance with
   both profiles' shelves and progress (test + V-9 by hand).
5. Readers prefer local files (INV-11): S-10/S-11 local tests green, live numbers recorded; downloads never
   slow the reader: S-12 tests green and the phase-1 S-1/S-6 targets hold during a download (V-8); S-13/S-14 green.
6. Import of CBZ, EPUB and PDF opens in the phase-1 readers; the hostile-file suite is green.
7. Policies: Noor Book off by default, WEBTOON/Tapas never, only readable units downloadable, owner-only routes
   pass the guard suite (member 403, locked owner 401), members see only their own jobs; auto-download off by
   default (INV-8).
8. O-16…O-20 answered or running on their recorded defaults; ARCHITECTURE, README and ledgers updated; frontend
   design review (DESIGN.md §14) signed off; all command sets green on `phase-3`.
