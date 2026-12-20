# Phase-3 review A: backend, security and storage. Branch `phase-3` @ 22d6f33

Reviewer: lead reviewer A (backend, security, storage). Reviewer B covers the frontend and the design review in
`docs/reviews/phase-3-frontend.md`; those files are out of scope here. The scope is the backend part of
`git diff 2149bbb..22d6f33` (`origin/main` = phase-2 merge): `backend/**`, `deploy/**` and ARCHITECTURE §8.4, §8.7
and §10. That is 113 backend/doc files, +13 715 / −189.

The spec:
- CLAUDE.md
- `docs/plan/phase-3.md`, with O-16…O-20 decided provisionally on the recommended defaults
- ARCHITECTURE §8.4, §8.7, §10 and §15.2
- the phase-2 review format

No code was edited. Skill invoked: `superpowers:requesting-code-review`. It gave the review its structure; the
review itself was done directly, not dispatched.

Every MUST-FIX and two SHOULD-FIX items were **reproduced** with a small pytest file. The tests assert the current,
wrong behaviour, so each one passes today and must fail once the item is fixed. They were run in a throw-away
worktree (`/tmp/revA`, now removed) and copied to `/tmp/p3review-backend/` on the review machine (not committed).
Each file is named under its finding.

## Verdict

**Five MUST-FIX before the phase-3 PR.** All five are data-safety or "background never delays the reader" defects
that the happy-path suites do not reach:
1. The data-root guard is bypassed by the first-run setup.
2. A scratch restore takes over the live disks.
3. "Use this disk" adopts the empty mount point of an unmounted disk, and the real disk can then never come back.
4. While the cache root is unavailable, every book open writes into that root, leaks the file and fails.
5. Download jobs ask for book links at INTERACTIVE priority.

The core machinery is sound:
- The journal fsync order, crash-point recovery and idempotency are correct.
- Strays are reported and never deleted, and an unmounted content root is never written or cleaned.
- The CBZ/EPUB/PDF hostile-file handling holds.
- Every owner-only route is guarded, and members see and cancel only their own jobs (404).
- Hidden sources and the content filter apply to downloads, auto-download and local reads.
- The WEBTOON/Tapas never-list, Noor Book off by default, robots/forbidden → permanent failure, Retry-After and the
  local read path (no DB, no network) all hold.

Counts: **MUST-FIX 5 · SHOULD-FIX 8 · LATER 11.**

## 1. Checks (run fresh on 22d6f33, worktree `/tmp/revA`)

| Command | Result |
|---|---|
| `uv run ruff check .` | All checks passed! |
| `uv run ruff format --check .` | 283 files already formatted |
| `uv run mypy oneshelf` | Success: no issues found in 112 source files |
| `uv run pytest` | **1713 passed, 18 deselected in 194.35s**, exit 0 |
| Repro files (`/tmp/p3review-backend/test_r_*.py`, `test_zz_repro_bookcache.py`) | 8 passed: each confirms the defect it names |

- **Authorship:** all 20 phase-3 commits are by `IPurplel <207490743+IPurplel@users.noreply.github.com>`, and no
  commit message has an AI trailer.

---

## 2. MUST-FIX (blocks the PR; each fix starts with the failing test named)

### M1: The data-root guard only flips `/api/ready`; first-run setup creates the fresh library anyway

- **Files:**
  - `backend/oneshelf/files/storage.py:124-133` (the guard condition `foreign and profiles == 0`)
  - `backend/oneshelf/app.py:126-130, 215` (only `app.state.ready` is set)
  - `backend/oneshelf/api/profiles.py:63-71` (`POST /api/setup` is not guarded)
- **Problem:**
  - Plan §4.3 says that when the data disk is not mounted, startup "refuses to create a fresh library".
  - While `blocked_reason` is set, every route still serves. `GET /api/session` answers `setup_required: true`, so the
    SPA shows the "choose owner PIN" screen, and `POST /api/setup` returns 201 on the fresh database (reproduced).
  - From the next start on, `profiles == 0` is false, so the guard is gone for good. The household then uses an
    empty library that lives on the root filesystem under the mount point; it is hidden again once the disk is
    mounted.
  - The guard also looks only at the **content** marker. With a separate `/backup` disk and no download yet, a
    fresh database is not blocked at all (see S6).
  - Only the container healthcheck looks at `/api/ready`.
- **Repro:** `test_r_guard.py::test_guard_is_bypassed_by_setup`. A fresh DB next to another install's content disk:
  ready is 503, setup is 201, then after a restart `blocked_reason is None` and ready is 200.
- **Fix:**
  - While `storage_roots.blocked_reason` is set, `POST /api/setup` answers `503 STORAGE_UNAVAILABLE`, with
    `reason="data_root"` in the problem body.
  - `GET /api/session` keeps working, so the SPA can show the error.
  - Every other write route already needs a profile, and none can exist.
  - The check reads `request.app.state.storage_roots` in `api/profiles.py`. No contract change is needed; if the
    lead prefers a dedicated error code, that goes through `core/errors.py`.
- **Failing test first:** `tests/integration/test_data_root_guard.py::test_setup_is_refused_while_the_data_root_guard_blocks`.
  It asserts the setup answers 503, no profile row exists, and a second start is still blocked.

### M2: `restore-backup --into` makes a scratch instance that adopts the live content and backup disks

- **Files:**
  - `backend/oneshelf/cli.py:142-166` (`restore_backup` copies the DB byte for byte) and `:233` (the printed
    start command)
  - `backend/oneshelf/files/content.py:225, 233-241` (`_remove_orphan_staging` in `recover`)
  - `deploy/compose.yaml` (sets `ONESHELF_CONTENT_DIR=/content` and `ONESHELF_BACKUP_DIR=/backup` for **every**
    process in the container)
- **Problem:**
  - The restored copy keeps the live `app_meta.install_id`, the `storage_roots` ids, the pending `file_ops` and the
    active `file_jobs`.
  - Started as printed (`ONESHELF_DATA_DIR=<dir> python -m oneshelf`) inside the container, or anywhere the
    content/backup variables are set, the scratch instance finds the live markers and declares both roots `ok`.
  - Then, in its lifespan and before any port bind can fail:
    - journal recovery replays the backup's pending ops on the **live** disk. A pending `delete` op unlinks a live
      file.
    - `_remove_orphan_staging` deletes the staging folders of every job that is active live but not in the backup:
      a live download's pages, or an import mid-upload (reproduced).
    - the download engine resumes the backup's queued jobs and commits files into live `/content`.
    - the backup scheduler runs a catch-up backup into live `/backup` and prunes it with the scratch's settings.
  - Restoring into a scratch instance is the exit criterion (plan §8.4), and README P3-8 will document it. This is
    the operator's normal path.
- **Repro:** `test_r_scratch.py::test_scratch_instance_owns_live_disks`. Live backup, then a new live job with
  staging, then a restore, then the scratch app starts with the live content/backup dirs. Result: both roots are
  `ok`, and the live staging folder is gone.
- **Fix:** keep the live-swap path byte-exact (the raw `.db` from `/backup`), and neutralise the `--into` copy,
  in one transaction on the copy before the rename:
  - set a new `app_meta.install_id`
  - `DELETE FROM storage_roots`
  - `DELETE FROM file_ops`
  - set every `queued/running/waiting` job to `cancelled` with error code `RESTORED_COPY`

  The scratch instance then sees the live markers as another install's: `unavailable`, never written, never
  cleaned, and never pruned. Also print a start command that sets `ONESHELF_CONTENT_DIR=<dir>/content` and
  `ONESHELF_BACKUP_DIR=<dir>/backup`.
- **Failing test first:** `tests/integration/test_backup_restore.py::test_scratch_restore_never_touches_the_live_disks`.
  It runs the repro above and asserts: content and backup are `unavailable` in the scratch app; the live staging
  and live files are byte-identical before and after; no new file appears in the live backup folder.

### M3: E51/`adopt-root` adopt the empty mount point of an unmounted disk; the real disk is then stranded

- **Files:**
  - `backend/oneshelf/files/storage.py:239-273` (`adopt`: allowed from `unavailable` whenever the folder is empty)
  - `:148-165` (`_compute`: a marker of this install with a previously known `root_id` counts as foreign)
  - `backend/oneshelf/api/storage.py:49-54`
- **Problem:**
  - An unmounted content disk shows exactly "known root, empty folder". That is the one state in which E51 says
    yes, and Settings offers "اعتماد هذا القرص / Use this disk" for it.
  - After adopting:
    - downloads go to the system disk under the mount point.
    - every `local_files` row still says `ready`; opening one fails, because the file is on the absent disk.
    - when the real disk is mounted again, its marker has the old `root_id`, so it is `unavailable`, and adopt
      refuses it with `not_empty`.
  - There is no way back from the API or the CLI: the library's files are stranded until someone edits the marker
    by hand.
  - The same holds for the backup root.
  - INV-18 is kept to the letter (nothing deleted), but the disk is effectively lost to the app.
- **Repro:** `test_r_adopt.py::test_adopting_the_empty_mount_point_strands_the_real_disk`. Adopting the empty
  mount point succeeds; after a remount, adopt raises `AdoptRefused("not_empty")`.
- **Fix:**
  - `adopt(kind)` for `content` refuses an empty folder while `local_files` has rows, or `file_ops` has ops, with
    `AdoptRefused("files_on_missing_disk")`. For `backup`, it refuses while the old root still has known backups.
    E51 answers 409 with that reason.
  - Separately, a non-empty folder whose marker carries **this** `install_id` and `kind` is adoptable: it is the
    original disk, or a copy of it. Adopting it records its `root_id`.
  - Owner-facing copy for the new reason goes to reviewer B / P3-7 (the confirmation dialog should say "the disk
    with your files is not connected; connect it instead").
- **Failing tests first:** `tests/unit/files/test_storage.py`:
  - `test_adopt_refuses_an_empty_mount_point_while_files_are_recorded`
  - `test_the_original_disk_can_be_readopted_after_a_wrong_adopt`

### M4: Cache root unavailable → every book open writes into that root, leaks the file and then fails

- **Files:**
  - `backend/oneshelf/core/diskcache.py:131-134` (`path_for_new` always writes `{cache}/{ns}/.tmp`)
  - `:285-294` (`put_file` with the disk tier off keeps the caller's file and returns it, but `get` never finds it)
  - `backend/oneshelf/reader/fetcher.py:462-467` (`_run_book`)
  - `backend/oneshelf/app.py:72-86` (`_bind_cache_root`)
- **Problem:**
  - `_bind_cache_root` switches the disk tier off while `/cache` is unavailable (plan §4.3). Yet `_run_book` still
    downloads the whole EPUB/PDF into `books/.tmp/` **on the unavailable root**, which is the root filesystem under
    an empty mount point. `put_file` leaves it there.
  - `fetcher.book()` then asks `books.get()`, which returns `None` with the disk off, and raises
    `SourceError("unavailable", "book file missing after download")`.
  - Result: while the cache disk is away, no non-local book opens, and each attempt leaves one more full book file
    (up to `BOOK_MAX_BYTES`) on the system disk. Nothing ever removes it.
  - This breaks "an unavailable root is never written to" (§4.3) and turns a disposable-cache outage into a
    filling root filesystem.
- **Repro:** `test_zz_repro_bookcache.py::test_book_open_with_disk_tier_off` (it needs the `tests/unit/reader`
  conftest). It shows `SourceError("unavailable")` and exactly one non-empty leaked file in `books/.tmp`.
- **Fix** (inside `core/diskcache.py` + `core/caches.py`, lead contract files):
  - `build_caches` gives each `DiskCache` an `offline_dir` on the data root (`{data_dir}/tmp/cache-offline/{ns}`).
  - While the disk is off, `path_for_new` returns a path there.
  - `put_file` keeps a small in-memory map `key → path`, byte-capped LRU at `BOOK_OFFLINE_MAX_BYTES` (new default,
    for example 2 GiB). An evicted file is deleted, and the folder is emptied on re-enable and at startup.
  - `get` consults the map.
  - Nothing is ever written under an unavailable cache root.
- **Failing test first:** `tests/unit/core/test_diskcache_offline.py`:
  - `test_book_put_while_disk_off_is_readable_and_never_written_under_the_root`
  - `test_offline_books_are_bounded_and_deleted_on_eviction`
  - Plus the repro above, inverted, in `tests/unit/reader/`: the book opens and `books/.tmp` stays empty.

### M5: Download jobs fetch book links at `Priority.INTERACTIVE`, which can take the reader's reserved slot/token

- **Files:**
  - `backend/oneshelf/files/downloads.py:581` (`self._fetcher.book_ref(ref)`)
  - `backend/oneshelf/reader/fetcher.py:440-454` (`book_ref` takes no ticket)
  - `backend/oneshelf/sources/base.py:270` (`book_file(unit_key)` has no ticket)
  - the adapters: `sources/safahat.py:297`, `sources/standardebooks.py:291`, `sources/noorbook.py:288`, each
    `self._page(url, Priority.INTERACTIVE)`
- **Problem:**
  - Plan §0.1 says "every download request … at `Priority.BACKGROUND`", and P-6 says the page on screen never waits
    behind background work.
  - A book download job resolves its link through the adapter's `book_file`, which fetches the book page at
    INTERACTIVE. INTERACTIVE ≤ `RESERVED_FOR`, so it may use the class's reserved last slot/token. Background work
    thus spends the reserve meant for a user.
  - On Safahat/Standard Ebooks (`site` 0.5 r/s, burst 2) a download of several books can drain the bucket, so a
    user's VIEW/INTERACTIVE request on that host then waits about 2 s per token. This defeats S-12 in a way the
    preemptible-download test does not see.
- **Repro:** `test_r_bookref.py`: `SafahatAdapter.book_file` records one call at `Priority.INTERACTIVE`; Standard
  Ebooks has the same code.
- **Fix** (lead contract `sources/base.py`):
  - The adapter signature becomes `book_file(unit_key, *, ticket: Ticket | None = None)`; the default stays
    INTERACTIVE for the reader's cold open.
  - Every adapter passes `ticket` to `_page`.
  - `ReaderFetcher.book_ref(unit, *, ticket=None)` passes it through; the memo stays shared.
  - `_book_job` calls `book_ref(ref, ticket=Ticket(Priority.BACKGROUND))`.
  - Extend `tests/unit/sources/test_book_adapters_forward_ticket.py` to `book_file`.
- **Failing test first:** `tests/unit/files/test_downloads.py::test_book_job_resolves_the_link_at_background`.
  With a FakeAdapter that records `book_file`'s ticket, the recorded priority is `BACKGROUND`.

---

## 3. SHOULD-FIX (fix in this phase; each is cheap)

### S1: A preemption after the last chunk leaves a complete `.part`; the resume gets `416` and the job retries for hours
- **File:** `backend/oneshelf/sources/http.py:453-499`
- **Problem:**
  - `better_waiting` is checked after **every** chunk, the final one included. The download can therefore "yield"
    with the whole file on disk.
  - The next attempt sends `Range: bytes=<size>-`. A correct server answers `416`, which is mapped to
    `SourceError("unavailable")`, and the partial file is kept because `keep` includes `unavailable` and a sidecar
    exists.
  - Every retry repeats this until `DOWNLOAD_MAX_ATTEMPTS`; with the 60 s base and full jitter, that is hours. Then
    the job fails and its staging is discarded.
  - API-MEDIA-005 (RFC 9110 §14) lists `416` as the answer to an unsatisfiable range.
- **Repro:** `test_r_resume416.py`. The view waiter arrives after chunk 40 of 40: `preempted`, full size on disk,
  then three resumes are all `unavailable` with the partial file kept.
- **Fix:**
  - Do not yield when `written == total` (the body is complete).
  - In `_download_resumable`, treat `416` on a Range request as "restart": drop the partial file and the sidecar,
    and retry once without `Range`.
  - Better still, when `Content-Range: bytes */N` and the size equals N, accept the file as complete.
- **Test first:** `test_http_resume.py::test_preempted_on_the_last_chunk_completes_without_416_loop`.

### S2: One bad journal op makes `recover()` raise, and the server never starts
- **Files:**
  - `backend/oneshelf/files/content.py:205-225` (no per-op isolation)
  - `backend/oneshelf/files/importer.py:396-400, 408-417` (`_undo` removes the unit while an `add` op may be
    pending)
- **Problem:**
  - If an import's `store.commit` raises after the rename (an `fsync_dir` EIO, or a `database is locked` on
    `finish_add`), `run_import` calls `_undo` and deletes the unit row. The `add` op stays pending, and the target
    file stays.
  - At the next start, `recover` finishes the op. `INSERT INTO local_files` then violates the FK
    `unit_id → units(id)`, `IntegrityError` leaves the lifespan, and the container restart-loops.
  - Any other `OSError` in one op does the same, for example a permission problem on one folder.
- **Repro:** `test_r_recover_fk.py`. Crash at `after_rename`, delete the unit row, restart: `recover` raises
  `sqlite3.IntegrityError`.
- **Fix:**
  - `recover` handles each op in its own `try`. An op whose unit no longer exists is dropped and its file left as a
    stray (reported, not deleted).
  - Any other error leaves the op pending, is logged and is counted in a new `RecoveryReport.failed`, which E50
    shows.
  - `run_import` must not `_undo` once `begin_add` has run. The store can tell it: `commit` raises a
    `CommitIncomplete` after the op row.
- **Test first:** `test_journal.py::test_an_op_for_a_vanished_unit_never_blocks_startup`.

### S3: PDF `info` always runs at `Priority.VIEW`, including for imports and downloads
- **Files:**
  - `backend/oneshelf/reader/pdf.py:231-243` (`_submit(..., Priority.VIEW)`)
  - `reader/pdf_types.py:39` (contract: no priority)
  - callers `files/importer.py:256` and `files/downloads.py:605`
- **Problem:**
  - Import validation of an untrusted, possibly slow PDF, and the page count of every downloaded PDF, run at VIEW,
    so they may occupy the reserved worker 0.
  - With the import worker and two download workers, background work can hold both PDF processes until their
    timeout while a reader's VIEW render waits. That breaks P-6.
- **Fix:**
  - The contract becomes `PdfRenderer.info(path, *, priority=Priority.VIEW)`, through the lead.
  - The importer and the engine pass `Priority.BACKGROUND`.
- **Test first:** `tests/unit/reader/test_pdf_pool.py::test_background_info_never_takes_the_reserved_worker`.

### S4: Cancel and shutdown do not interrupt a running book download
- **File:** `backend/oneshelf/files/downloads.py:563-590`
- **Problem:**
  - `_interrupt(run)` is checked before and after `fetch_book`, never during it.
  - E48 cancel of a running book job, `pause`, and `stop()` all wait for the whole file. At arXiv/Noor Book rates
    that can be minutes. Plan P3-2 says "Cancel stops at the next page/chunk".
  - `stop()` gives up after 15 s per thread, and the fetcher is then closed under the running download.
- **Fix:**
  - Pass an abort check into the download. Either give `Ticket` a `cancelled` event (lead contract, same change as
    M5), or wrap `on_progress`.
  - `SourceHttp._download_resumable` raises `SourceError("preempted")` when it is set, which keeps the partial file
    for stop/pause. Cancel then discards staging as it does today.
- **Test first:** `test_downloads.py::test_cancel_stops_a_running_book_download_at_the_next_chunk`.

### S5: E47 commits once per unit (one fsync each on the HDD)
- **Files:** `backend/oneshelf/api/downloads.py:167-178`, `files/jobs_repo.py:65-78`
- **Problem:**
  - "Download all" on a 300-chapter track runs 300 autocommit `INSERT`s. With `synchronous=FULL` on the HDD that
    is 300 WAL fsyncs, about 3–9 s of request time.
  - The request also delays every other writer, progress PUTs included.
  - PERF-DB-009 (group changes into one transaction; never weaken fsync) applies.
- **Fix:**
  - Run the eligibility checks first, then insert every job in **one** `transaction(conn)`.
  - `insert_download` keeps its `None`-on-unique behaviour inside a `SAVEPOINT`.
- **Test first:** `test_downloads_api.py::test_download_all_is_one_commit` (an sqlite `set_trace_callback` counts
  `COMMIT`s, which must be ≤ 1).

### S6: The data-root guard ignores the backup marker
- **File:** `backend/oneshelf/files/storage.py:122-124`
- **Problem:** with `ONESHELF_BACKUP_DIR` on its own disk and no download yet, the content root has no marker, so a
  fresh database is not blocked. The real backups then sit next to it as `unavailable` (safe, but silent).
- **Fix:** `foreign` = the `install_id` of the content **or** the backup marker. This goes with M1.
- **Test first:** `test_storage.py::test_guard_also_trips_on_a_foreign_backup_marker`.

### S7: Jobs of a deleted profile run with no filter at all
- **Files:**
  - `backend/oneshelf/files/downloads.py:463-472`
  - `files/eligibility.py:52` (`profile_id is None` = the system: no hidden sources, no content filter)
- **Problem:**
  - `ON DELETE SET NULL` turns a deleted member's queued jobs into system jobs, which then download without any
    filter.
  - The same happens to their retries by the owner.
- **Fix:** the engine fails a download job whose `requested_by` is NULL with `UNIT_NOT_READABLE`, or profile
  deletion cancels that profile's active jobs.
- **Test first:** `test_downloads.py::test_jobs_of_a_deleted_profile_never_run_unfiltered`.

### S8: README and the operator's restore steps are not written yet (P3-8 item 5)
- **Problem:** README has no phase-3 section. That section is where the restore steps go: `verify-backup`,
  `restore-backup`, and stopping the container before swapping `oneshelf.db`. Because of M2 they need the exact
  environment variables.
- **Fix:** write it after M2 lands, with the new printed command. (Backend-adjacent; listed so it is not lost.)

---

## 4. LATER (phase 4 or a fix round; none blocks)

1. **New parent folders are not fsynced** (`files/journal.py:57-61`). `place` fsyncs only the target's direct
   parent; a freshly created `library/<source>/<work>` entry in its own parent is not. On ext4/XFS a later fsync
   commits the journal anyway, but POSIX does not promise it. Fsync each folder that `mkdir` created, from the top
   down.
2. **Recovery can run while a worker commits.** When the content root comes back, `_on_root_state` runs `recover`
   on the recheck thread while a worker that was woken by `_require_ok` may be mid-commit (`files/content.py:78-81,
   289-299`). It is benign today: every step is idempotent and the worker's failed `os.replace` is retried. A store
   lock around commit, delete and recover makes that explicit.
3. **`GET /api/storage` calls `roots.recheck()`**, which runs the listeners (journal recovery, cache tier switch)
   on a request thread (`api/storage.py:41`). Refresh the states only, and leave the listeners to the recheck
   thread.
4. **`ensure_space(staged.size_bytes)` double-counts.** It runs after the file is already staged on the same disk
   (`files/downloads.py:489, 533`), so a job just above the floor waits for `space` forever while holding its
   staging.
5. **Backup retention trusts the wall clock** (`files/backup.py:121-172`). A clock that jumps back makes the new
   backup the "oldest", and `prune` deletes it right after it is written. Never prune the backup just made, and
   order by name together with the sidecar time.
6. **`If-Range` with `Last-Modified`** is used even when that date is not at least 1 s older than `Date` (a weak
   validator, RFC 9110 §13.1.5). Prefer the strong ETag, or skip resume.
7. **`LocalPages` handle eviction race** (`reader/local.py:128-157`). A handle evicted between the lookup and the
   read raises `ValueError`, which becomes `CbzInvalid("unreadable")` for that page. Retry once with a fresh handle.
8. **`delete` and `ensure_space` on an `unadopted` content root write its marker as a side effect**
   (`content.py:78`). Writing the marker should be reserved for the first staging.
9. **Scheduler and DST:** `_slot_on` uses the current fixed offset (`files/scheduler.py:50-62`), so on a DST change
   day the run is an hour off. Build the slot with `zoneinfo`.
10. **The cache marker is written at the first phase-3 start, even into an unmounted cache mount**
    (`storage.py:141-143`). The real cache disk is then `unavailable` and cannot be adopted (it is not empty). With
    M3's "this install's marker" rule the fix is small: adopt a cache folder that has no marker when the owner
    confirms.
11. **`_EXT[media]` KeyError** (`files/downloads.py:560`): an image type outside the four known ones fails the job
    as `INTERNAL`. `check_image` currently allows only those four, so this cannot happen yet. Map unknown types
    explicitly.

---

## 5. Work bundles (non-overlapping by file; each bundle runs TDD from the tests named above)

| Bundle | Items | Files it touches (only these) |
|---|---|---|
| **A: storage, journal, backup, guard** | M1, M2, M3, S2 (store side), S6, S8 (after M2), L1, L2, L3, L5, L8, L10 | `files/storage.py`, `files/content.py`, `files/journal.py`, `files/backup.py`, `cli.py`, `api/profiles.py` (setup refusal only), `api/storage.py`, `README.md`; tests `tests/unit/files/test_{storage,journal,content,backup}.py`, `tests/integration/test_{backup_restore,storage_api}.py`, new `tests/integration/test_data_root_guard.py` |
| **B: source stack and download engine** (touches lead contracts `sources/base.py`, `reader/pdf_types.py`, `files/jobs_repo.py`, so the lead does or approves those) | M5, S1, S2 (importer side: no `_undo` after `begin_add`), S3, S4, S5, S7, L4, L6, L11 | `sources/base.py`, `sources/http.py`, every adapter's `book_file` (`sources/{safahat,standardebooks,noorbook,arxiv,gutenberg,mangadex,threeasq,tapas,webtoon,fake,local,registry_core}.py`), `reader/fetcher.py` (`book_ref` ticket only), `reader/pdf.py`, `reader/pdf_types.py`, `files/downloads.py`, `files/importer.py`, `files/eligibility.py`, `files/jobs_repo.py`, `api/downloads.py`; tests `tests/unit/sources/test_{http_resume,book_adapters_forward_ticket}.py`, `tests/unit/files/test_{downloads,importer}.py`, `tests/unit/reader/test_pdf_pool.py`, `tests/integration/test_downloads_api.py` |
| **C: cache tier offline, local reader, scheduler** (`core/diskcache.py` and `core/caches.py` are lead contracts) | M4, L7, L9 | `core/diskcache.py`, `core/caches.py`, `settings/defaults.py` (one new default `BOOK_OFFLINE_MAX_BYTES`), `app.py` (`_bind_cache_root` only), `reader/local.py`, `files/scheduler.py`; tests new `tests/unit/core/test_diskcache_offline.py`, `tests/unit/reader/test_local_pages.py`, `tests/unit/files/test_scheduler.py` |

- **The bundles share no source file.**
- **S2 is split by file:** A makes `recover` isolate each op; B stops `run_import` from undoing rows once the op row
  is written. Each half has its own test, and either half alone stops the restart loop.
- **Frontend follow-up for reviewer B / P3-7:** M3 adds a new E51 refusal reason, `files_on_missing_disk`. The
  Storage section's "Use this disk" confirmation needs a sentence for it, and should not offer adopt while the
  content root has recorded files.

## 6. What was checked and is fine

- **Journal (INV-16/17):** the add order is fsync(file) → fsync(staging dir) → op row commit → rename → fsync(target
  dir) → one transaction (row + op removed) → `LocalIndex.put`. Delete removes from the index first. Recovery runs
  only when the root is `ok` and is idempotent (`test_journal.py` crash points, re-checked by reading). The rare
  "replace previous file" unlink can at worst leave a reported stray. `_distinct` never overwrites a stray. Stray
  scan is read-only, and `Journal.unlink` only `rmdir`s empty folders below `library/`.
- **Unmounted disk (INV-18):** a known root whose marker is missing or different is `unavailable`, and
  `ensure_marker` raises for it. Recovery and orphan-staging cleanup are skipped, `LocalIndex.usable` is `None`, and
  E52/E53 answer 503. Backup refuses an unavailable root, and a backup root nested in content first requires
  content. The cache sweep does nothing while the tier is off.
- **Backup:** an online `Connection.backup` in steps, with a restart cap and a single-pass WAL-snapshot fallback
  (DB-REPL-004: the backup API, not a file copy). Sessions are deleted and the copy is vacuumed, then
  `integrity_check` runs. fsync → rename → fsync(dir) → sidecar. Retention runs after a success only, deletes only
  pattern-plus-sidecar files, and always keeps the newest verified backup. `restore-backup` refuses the live data
  dir, any folder inside or around it, and any non-empty folder (but see M2).
- **Untrusted files:**
  - CBZ: magic, entry/page caps, `safe_member`, duplicates, encrypted flag, symlink mode bits, nested archives,
    total size, ratio and no images are all checked; members are read by name with a byte cap; every page goes
    through `check_image` and the first page is fully decoded.
  - EPUB: `validate_epub`, the encrypted flag, and `encryption.xml` other than font obfuscation is refused as DRM.
  - PDF: worker pool only (encrypted and too-many-pages are refused).
  - Magic and extension must agree.
  - E54 requires `Content-Length` (411), refuses above the cap (413) before reading, counts bytes while streaming
    to staging on the content disk (never `/tmp`), and checks the size again in the worker. An interrupted upload
    ends `failed`, never half-imported (`recover_interrupted`).
- **Access:**
  - `require_owner` is on E50–E56.
  - E46 shows a member only their own jobs and hides works hidden for the viewer.
  - E48/E49 on another member's job answer 404; members get 404 for import jobs.
  - Only the owner sees requester names.
  - E47, auto-download and the engine re-check the requester's hidden sources and content filter, and the engine
    re-checks when the job starts.
  - Local reads apply the filter before the local-first classification, and the memo is cleared on E44/E45.
- **Source compliance:**
  - `DOWNLOADS_NEVER` beats any override, and E55 does not even store one.
  - Noor Book and `local` are off by default.
  - `external`/`unavailable`/locked units never classify as `pages`/`epub`.
  - Robots-disallowed, `forbidden_host`, `not_found`, `capability`, `too_large` and `parse_error` are permanent
    failures.
  - Retry-After is the floor of the full-jitter backoff.
  - A preempted job waits 30 s without using an attempt.
  - Resume uses `Range` only with a strong ETag or a Last-Modified sidecar, and `200` restarts.
  - Every page and descriptor request is at BACKGROUND, apart from M5.
- **Speed rules:**
  - The local page path (`reader/local.py`) touches neither the DB, the disk cache nor the network; a RAM hit is a
    dict read.
  - The memo hit is guarded by `_local_unchanged` (two dict reads).
  - The engine writes the DB only on state changes.
  - The auto-download hook is a `put_nowait` after the progress commit.
  - `promote=False` keeps downloads out of the RAM tier.
  - `synchronous` is untouched everywhere.

## 7. References and skills

- **Skills:** `superpowers:requesting-code-review` (structure; review done directly).
- **References** (grepped in `/home/user/refs`, excerpts only):
  - **PERF-DB-009** (group commits, never weaken fsync): S5.
  - **API-MEDIA-005** (Range / 206 / `Content-Range` / `416`): S1.
  - **DB-REPL-004** (SQLite backup API instead of a file copy): confirms the backup approach in §6.
  - No ID was needed or invented for the journal, the markers or CBZ (plan §0 says none exists).
