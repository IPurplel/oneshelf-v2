# Phase-5 review (backend, security, data, speed): branch `phase-5` @ c28bfc7 (P5-0…P5-11 merged; P5-12 not started)

Reviewer A covers the backend. Reviewer B covers the frontend in `docs/reviews/phase-5-frontend.md`.
- **Scope:** `git diff origin/main...phase-5 -- backend docs`. `origin/main` is 2149bbb. That is 34 commits; for
  the backend, 69 files, +8 033 / −18.
- **Spec:**
  - CLAUDE.md
  - `docs/plan/phase-5.md`, all of it: §0.1 global constraints, §0.2 review focus, §4 contracts, P5-1…P5-6
  - ARCHITECTURE §4.5, §5.4, §6 (phase-5 paragraph), §8.5, §10 (INV-4, INV-23, P-1, P-7, P-9) and §15.2
- **No code was edited.** The only file written is this one.
- **Skill invoked:** `superpowers:requesting-code-review`. It framed the review: plan alignment, a "declined to
  judge" list, severities. The review itself was done directly, in passes (contracts → per package → cross-cutting
  checks), not dispatched.
- **Reproductions:** each finding marked *confirmed* was reproduced with a throw-away pytest file. The file was
  copied into the tree, run, and deleted; `git status` was clean afterwards. Sources are kept in `/tmp/p5rev/` on
  the review machine and not committed. Assertions are quoted below.
- **References used (grep by ID, excerpts only):**
  - API-REL-001: op-id replay. The plan's "200 with the first row whatever the body says" overrides the library's
    422-on-different-payload.
  - API-REL-005 and DB-TXN-003: revision CAS on notes.
  - API-PAGE-003: the keyset cursor (S3).
  - PERF-DB-009: one commit per flush on the HDD.
  - API-ERROR-008: the 404-not-403 policy.

## Verdict

**One MUST-FIX before the phase-5 PR: a deleted history entry comes back.** "Remove this entry" deletes the stored
row. If the reader is still open on that unit, the next progress PUT extends the same in-memory session, keeping the
same id, and the next flush writes the row again (M1). The rest of what phase 5 promises holds:
- **Per-profile isolation.** Every statement on the ten tables names `profile_id` (lint test green). Another
  profile's ids answer 404 on every route I probed by reading. Smart-shelf filters drop foreign tag and collection
  ids.
- **Content filter and hidden sources** apply to every list and count (`organise.visibility` everywhere).
- **Op-id replay** happens before the name check and the cap, inside one `BEGIN IMMEDIATE`.
- **CAS** on notes and on every reorder.
- **Corrections** live in their own table: a refresh cannot overwrite them (INV-4).
- **Clearing history** deletes `reading_history` rows only (INV-23). `forget`, then the delete, holds against an
  in-flight flush.
- **The progress hot path** gained one in-memory `note` and no DB write.
- **Smart-shelf SQL** is built only from fixed fragments, with every value bound.

The eight SHOULD-FIX items are cheap and sit in three files groups. The most consequential:
- Deleting one pending history entry silently drops the other unflushed sessions of the same work (S1).
- Reading done while history is paused can be recorded after resuming (S2).
- A content-type correction turns an Arabic PDF to LTR in the reader (S6).
- A smart query with many repeated `content_types` crashes with 500, and a saved one stays broken (S7).

Counts: **MUST-FIX 1 · SHOULD-FIX 8 · LATER 14.**

## 1. Checks (run fresh on c28bfc7, from `backend/`)

| Command | Result |
|---|---|
| `uv run ruff check .` | All checks passed! |
| `uv run ruff format --check .` | 267 files already formatted |
| `uv run mypy oneshelf` | Success: no issues found in 115 source files |
| `uv run pytest -q` | exit 0. `addopts` already has `-q`, so pytest prints no summary line. Rerun with `-o addopts="" -m "not live"`: **1482 passed, 18 deselected in 134.72s** |

- **Under load.** A second full run went in parallel with three runs of the speed files on a detached `origin/main`
  worktree (`/tmp/p5rev-main`, 2149bbb):
  - phase-5: 1 failed, 1481 passed. The failure was
    `tests/unit/sources/test_gutenberg.py::test_build_keeps_only_text_and_is_background_and_single_flight`
    (2 downloads instead of 1).
  - origin/main: `test_pdf_reader.py` + `test_pdf_pool.py` + `test_reader_speed.py` passed 2 of 3 times. One run
    failed with `test_pdf_pool.py::test_timeout_kills_and_respawns_then_next_job_succeeds`.
  - **Both flakes are pre-existing.** Phase 5 touches neither `sources/` nor `reader/pdf_*` (L12). Reader S-2
    passed in every run.
- **Authorship:** all 34 commits are by `IPurplel`. No commit message has a `Co-Authored-By`, `Claude-Session` or
  Anthropic trailer.
- **Speed probe.** 2 000 works were inserted into the integration library, each on the shelf, in one collection and
  carrying one tag. Each figure is the median of 5 calls through TestClient, including JSON encoding:

  | Endpoint | Median |
  |---|---|
  | collection detail (2 000 members) | 36.9 ms |
  | collections list | 12.3 ms |
  | smart preview, sort `recent` | 23.6 ms |
  | smart preview, sort `title` | 23.8 ms |
  | smart preview, sort `added` | 29.5 ms |
  | smart preview, sort `progress` | 25.5 ms |
  | smart preview, creator text match | 21.7 ms |
  | tags list | 8.9 ms |
  | shelf, `sort=title` with the corrections join | 37.9 ms |

  All are under the plan §5 target of 50 ms for 2 000 members, on this machine.
  - The two speed tests assert 0.5 s and 1.0 s, not 50 ms. That is generous, but the margin is documented in the
    test.
  - Matching the creator in Python costs nothing at this size (L6).

---

## 2. MUST-FIX (blocks the PR; each fix starts with a failing test)

### M1: A deleted history entry is written again by the next flush (*confirmed*)
- **Files:**
  - `backend/oneshelf/history/service.py:148-158` (`delete_one`)
  - `backend/oneshelf/history/recorder.py:135-141` (`snapshot` returns dirty sessions only)
  - `backend/oneshelf/history/types.py` (the `HistorySink` seam can forget only by profile or work)
- **Problem:**
  - After a flush, the open session stays in `_open` with `dirty=False`. It can still be extended for
    `HISTORY_SESSION_GAP_S`.
  - `delete_one` looks the id up in `sink.snapshot()`, which skips non-dirty sessions. It finds nothing pending, so
    it deletes only the stored row and never tells the recorder.
  - The reader is still open, so the next progress PUT extends the same session: same id, original `started_at`.
    The next flush upserts it, and the entry the user removed comes back with its whole duration.
  - This is the normal path: read, open History, remove the entry, go back to the reader.
  - Reproduction (note at t=0 and t=60, flush, `delete_one`, note at t=120, flush):
    `AssertionError: deleted entry resurrected: [HistorySession(id='70dd…', started_at='2026-12-20T10:00:00.000Z',
    ended_at='…10:02:00.000Z', active_s=120, …)]`.
- **Fix (contract change, lead):**
  - Add `forget_session(profile_id, session_id)` to `HistorySink`, `NullHistorySink` and the `RecordingSink` fake.
    In the recorder:
    - drop the matching `_open`/`_closed` entry whether it is dirty or not;
    - record the id in a per-profile tombstone set, which a flush that took it earlier checks under `_write_lock`,
      as the generations do;
    - take and release `_write_lock`, like `forget`.
  - `delete_one` then calls `forget_session`, then deletes the row. It no longer needs the snapshot lookup to decide.
  - The next note on that unit starts a new session.
- **Failing test first:** `test_deleted_entry_is_not_written_again` in `tests/unit/history/test_recorder.py`, using
  the sequence above. Add an API variant in `test_history_api.py`: PUT progress twice, flush, DELETE the entry,
  PUT again, flush, then GET is empty.

---

## 3. SHOULD-FIX (fix in this phase; each is cheap)

### S1: Removing one pending entry drops every other unflushed session of that work (*confirmed*)
- **File:** `backend/oneshelf/history/service.py:153-156`. The comment says it: "the seam forgets by work: also
  drops its other pending sessions".
- **Problem:**
  - Removing the entry for chapter 3, while chapter 4 of the same work was read in the last minute and is not yet
    flushed, loses the chapter-4 session.
  - The work's generation is also bumped, so an in-flight flush skips every session of that work.
  - Reproduction (two units, both pending; delete the first, flush): `AssertionError: other session lost: []`.
    Expected `[u2]`.
- **Fix:** the same `forget_session` as M1. One change fixes both.
- **Test:** `test_removing_one_pending_entry_keeps_the_others`.

### S2: Reading done while history is paused is recorded once history is resumed (*confirmed*)
- **File:** `backend/oneshelf/history/service.py:211-218` (`put_settings`). The recorder does not know about pause
  until a flush reads `history_enabled`.
- **Problem:**
  - Pausing calls `forget`, but `note` keeps collecting sessions in memory. They are dropped only by a flush that
    sees the profile paused.
  - If the user resumes before that flush, the flush sees `enabled=True` and writes the sessions read while paused.
    That is up to one flush interval of reading.
  - Plan E95 says "the recorder stops keeping that profile's sessions".
  - Reproduction (pause, two notes, resume, flush): `AssertionError: reading done while paused was recorded`.
  - Also, `forget` runs *before* the setting commits. A flush that takes notes made between the two still reads
    `enabled=True`.
- **Fix:** in `put_settings`, commit the setting first, then call `sink.forget(profile_id)` on **every** transition:
  on pause, and on resume, to drop anything noted while paused. No contract change is needed.
- **Tests:**
  - `test_reading_while_paused_is_not_recorded_after_resume`
  - `test_pause_forgets_after_the_setting_commits` (a flush between the two writes nothing)

### S3: The history keyset page can skip a visible stored entry (*confirmed*)
- **File:** `backend/oneshelf/history/service.py:71-108` (`list_page`).
- **Problem:**
  - The loop stops once `merged` (pending + fetched stored, visible only) has `limit + 1` entries. Rows not yet
    fetched sort after the last *fetched* stored row, but invisible fetched rows are filtered out.
  - So a pending session can fill the page while an unfetched visible stored row sorts before it. The cursor then
    moves past that row for good.
  - Reproduction: stored s1 (visible, 10:50), s2 and s3 (invisible), s4 (visible, 10:20); pending s5 (10:10) and
    s6 (10:05); `limit=2`. Paging gives `['s1', 's5', 's6']`; s4 is never served.
  - It needs pending sessions older than stored ones *and* history rows of works now hidden, so it is rare. It
    silently breaks API-PAGE-003's guarantee, though.
- **Fix:** keep only merged entries that sort at or before the last fetched stored key, unless `stored_done`. Keep
  fetching while fewer than `limit + 1` such entries exist.
- **Test:** `test_paging_never_skips_a_stored_entry_behind_invisible_rows`.

### S4: `Recorder.close()` can raise and abort the rest of shutdown
- **Files:**
  - `backend/oneshelf/history/recorder.py:76-88`: `close` re-raises a failed `flush`, for example on
    `database is locked` after `busy_timeout`.
  - `backend/oneshelf/app.py:124`: `app.state.history.close()` runs before `catalog.close()`, `fetcher.close()`,
    `renderer.close()` and `reg.close()`, in the same `finally`, unguarded.
- **Problem:**
  - A flush error at shutdown skips stopping the catalogue threads and the PDF worker pool, so processes leak.
  - The seam (`history/types.py` docstring) treats history as best effort everywhere else.
- **Fix:** `Recorder.close` logs a failed final flush and never raises, then closes its connection. A guard in
  `app.py` is optional, since `app.py` is a lead file; the recorder fix alone suffices.
- **Test:** `test_close_never_raises_when_the_final_flush_fails`. Patch `history_repo.upsert_sessions` to raise and
  assert that `close()` returns and the connection is closed.

### S5: `CorrectionStore` can memoise a snapshot from before a correction (*confirmed*)
- **File:** `backend/oneshelf/organise/corrections.py:30-37` (`for_profile` loads outside the lock, then
  `setdefault`).
- **Problem:**
  - Request A misses the memo and reads `work_corrections`. Then an E96 PUT commits and calls `invalidate`, which
    has nothing to drop yet. Then A installs its pre-write rows.
  - The stale memo then lives until the next E96 write by that profile, or a restart. Until then the shelf,
    collections, reader, history and smart shelves show the old title.
  - Reproduction: patch `list_for_profile` so a PUT and invalidate happen between its read and its return.
    `AssertionError: memo kept the pre-write snapshot`.
- **Fix:** a per-profile generation counter. `invalidate` bumps it under the lock. `for_profile` records the
  generation before loading and installs the result only if it is unchanged. It still returns the loaded rows, so
  the caller gets a fresh enough answer.
- **Test:** `test_invalidate_during_a_load_is_not_lost` in `tests/unit/organise/test_corrections_contract.py`.

### S6: Correcting the content type of an Arabic PDF flips its reading direction to LTR (*confirmed*)
- **File:** `backend/oneshelf/organise/corrections_service.py:71-86` (`_direction`), called by
  `overlay_reader_context`.
- **Problem:**
  - `reader/service.py:233-238` gives `rtl` to an Arabic PDF track whose direction is `auto`. That is the Noor Book
    case.
  - With a type correction and no direction correction, `_direction` re-reads the track (`auto`) and calls
    `corrected_direction`, which knows nothing of the PDF/Arabic rule. The result is `ltr`.
  - Any type correction on such a book does this, even to the same family (`book`). Tap zones, swipes and arrow keys
    then run backwards (DESIGN §11).
  - Reproduction: `AssertionError: track auto, shown rtl, type corrected to book -> ltr`.
  - The P5-5 note "PDF Arabic direction heuristic not re-applied" is this bug.
- **Fix:** in `overlay_reader_context`, apply the same rule before `corrected_direction`. Use `ctx.page_source` and
  `ctx.track.language`, both already on the context: `page_source == "pdf"`, track `auto`, and language `ar` mean
  `rtl` unless a direction is corrected. Keep `reader/service.py` untouched; ideally move the rule into one shared
  helper in a later phase.
- **Test:** `test_type_correction_keeps_an_arabic_pdf_rtl` (unit, on `overlay_reader_context` with a PDF context).

### S7: A `SmartQuery` with long `states` / `content_types` lists answers 500 (*confirmed*)
- **File:** `backend/oneshelf/api/schemas.py:1024,1031`. These are plain `list[...]` with no uniqueness and no
  maximum. The id lists use `_unique_ids` with `SMART_QUERY_MAX_IDS`.
- **Problem:**
  - `{"content_types": ["manga"] * 40000}` on `POST /api/smart-shelves/preview` raises
    `sqlite3.OperationalError: too many SQL variables` (`smart_repo.py:287`), which is a 500.
  - Each repeated `states` entry adds another `EXISTS` subquery.
  - A shelf *saved* with such a query 500s on every `GET …/items` until it is edited.
  - LAN-only, any profile.
- **Fix:** validate both lists like the id lists: unique, and at most the number of literal values (3 states,
  9 content types).
- **Test:** `test_smart_query_lists_are_unique_and_bounded` in `tests/unit/organise/test_phase5_schemas.py`.

### S8: `defaults.py` documents the wrong setting key
- **File:** `backend/oneshelf/settings/defaults.py:358`.
  - The comment says `` profile setting `history` = {"enabled": bool} ``.
  - The plan (E95) and the code (`history_repo.SETTING_KEY = "history_enabled"`, value a bare JSON bool) use
    `history_enabled`.
- **Fix:** correct the comment. The tests stay unchanged.

---

## 4. LATER (P5-12, a later phase, or an owner/lead decision)

1. **Smart shelves: a deleted tag or collection removes the clause, so `tags_any` / `collections_any` then match
   the whole library.**
   - `smart.py:_resolve` drops unknown ids, and an empty tuple means "no constraint".
   - `test_deleted_tag_in_a_query_is_ignored` asserts this on purpose ("only unknown ids: no constraint"), and plan
     E99 says "ignored".
   - It differs from `sources`: if every requested source is hidden, the query matches nothing.
   - A shelf "in collection Summer" whose collection was deleted showing every work will surprise users.
   - Lead decision: keep it, or make an emptied `*_any` match nothing.
2. **"Mark read" from the chapter list is reading history.**
   - E37 notes `state="read"`, so each tap creates a `completed` session with 0 s.
   - That counts in `sessions`, `units_completed`, `days_read` and streaks.
   - This follows the plan (history is recorded from E36 *and* E37). It is worth asking the owner under O-29.
3. **History entries show units from a hidden source when the work itself is visible.** E90 leaves such units out;
   E93/E94 filter by work only.
4. **Shelf `q` on a corrected work matches only the corrected title.** Before, it also matched the source title and
   its alt titles (`works.search_key`). Same for the smart `text` filter.
   - Options: `(c.title_key LIKE ? OR w.search_key LIKE ?)`, or accept it.
5. **Corrections cost one query in some reads.**
   - E29 with a *type* correction does one `get_track` primary-key read; plan §5 says "memo lookup". The P5-5 test
     covers title and direction only.
   - E23 does one read per track in the same case.
   - Both are cheap, but not "no extra query".
6. **Stats cost grows with the whole history.**
   - Stats load the profile's whole history on every call, which the current streak needs.
   - `_Visible` costs about 3 queries per distinct work in history or stats.
   - Both are fine at household scale. Measure before changing.
   - Matching the smart creator in Python is linear: 21.7 ms at 2 000 works.
7. **`delete_profile` calls neither `history.forget(pid)` nor `corrections.invalidate(pid)`.** Nothing is written:
   the flush skips missing profiles. Memory is freed only after the session gap.
8. **`NoteWrite.text` is length-checked before NFC.** Rare NFC expansions past 20 000 characters would hit the
   table CHECK as a 500. Normalise in the validator.
9. **Magic numbers in the history router.**
   - `api/history.py` has `max_length=200` (cursor) and `64` (`tz`, `work_id`).
   - `stats.parse_zone` has `64`.
   - Move them to `defaults.py`.
10. **The two streaks use different day sets.** `longest_streak_days` is counted inside the range;
    `current_streak_days` across all history. Document it in the UI copy, or count both on all history.
11. **P5-12: after rebasing on phases 3 and 4, every new list that shows a work title must go through
    `overlay_summaries` (INV-4).** That includes phase-4 follow/update feeds and any phase-3 file lists. Add them to
    `test_refresh_never_overwrites_a_correction`.
12. **Pre-existing flaky tests (not phase 5).**
    - `test_pdf_pool::test_timeout_kills_and_respawns_then_next_job_succeeds` failed 1 of 3 on `origin/main` under
      load.
    - `test_gutenberg::test_build_keeps_only_text_and_is_background_and_single_flight` failed once on phase-5 under
      load. Its code is unchanged by phase 5: a second `start_build` can start a second download.
    - Phase-2 review S7 addressed `test_pdf_pool` once already. It still has a timing edge.
13. **`history_repo` reads and writes `profile_settings` directly** (`history_enabled`, `enabled_map`) instead of
    through `profiles/settings_repo.py` (a shared contract). It is legal (a `*repo*` module), but a second write path
    for that table.
14. **Op-id replay with a different body answers 200 with the first row.** API-REL-001 suggests 422 for a
    different payload under the same key. The plan chose 200 deliberately (§0.1). Recorded only so nobody "fixes"
    it.

---

## 5. What was checked and is fine

- **P-1 isolation.**
  - Every repo statement on the ten tables names `profile_id`. `test_profile_scoping_phase5.py` scans all
    `*repo*.py`, and the checker test proves it catches a miss.
  - Composite foreign keys stop a `collection_items` or `work_tags` row from pointing at another profile's
    collection or tag.
  - Lookups by id are `WHERE profile_id = ? AND id = ?`, so another profile's ids are 404:
    collections, items, tags, bookmarks, highlights, smart shelves, history entries.
  - Works are shared, so per-work routes (tags, note, correction, annotations) read only the caller's rows.
  - Smart filters resolve tag and collection ids through `existing_ids(…, profile_id, …)`, so foreign ids drop out
    (`test_other_profiles_tag_ids_are_ignored`).
- **P-9 / O-8.**
  - `visibility.sql()` is used by every list: collection counts, covers, members and reorder; tag counts; smart
    candidates.
  - `require_work` guards every per-work route. `require_unit` checks the unit's *own* source as well as the work.
  - Annotations re-check the unit on PATCH and DELETE.
  - A collection's hidden members are counted, not listed, and keep their slots on reorder (E84 writes the visible
    members into the visible members' positions).
- **Op-id idempotency.**
  - Collections, tags, bookmarks, highlights and smart shelves look up `op_id` first, inside `BEGIN IMMEDIATE`,
    before NAME_TAKEN and before LIMIT_REACHED. A replay at the cap answers 200.
  - Unique indexes back them per profile. Tags created by name on a work carry `op_id NULL` (partial index).
  - Concurrent identical creates serialise on the write lock. Smart shelves also catch the `IntegrityError` path.
- **EDIT_CONFLICT.**
  - Note PUT compares `base_revision` with the stored revision inside the transaction, then
    `UPDATE … WHERE revision = ?` (DB-TXN-003). Blank text deletes with the same CAS.
  - Collection, item and smart-shelf reorders compare the exact set; duplicates are rejected by the schema.
- **INV-23.**
  - `reading_history` is referenced by nothing. The clear endpoints delete only it.
  - `forget` bumps generations, then waits on `_write_lock`, so a flush that took its set before the clear writes
    nothing (`test_clear_during_flush_leaves_nothing`, `test_forget_between_take_and_write_is_not_written`).
  - Pausing keeps stored rows.
- **P-7.**
  - `note` is a dict update under a lock (`test_note_is_constant_time`). The flush is one `BEGIN IMMEDIATE` per
    interval on the recorder's own connection (PERF-DB-009).
  - History reads merge `snapshot` and never flush.
  - The smart preview, every GET and E29 write nothing. With a title or direction correction, E29 is a memo hit and
    opens no query (see LATER 5 for type corrections).
  - `synchronous` is untouched.
- **Shutdown.** `close()` stops the thread, joins it, then flushes (`test_close_flushes`). See S4 for the error case.
- **INV-4.**
  - `work_corrections` is written only by E96. `catalog_write` never touches it.
  - The overlay covers E13, E23, E29 and E39, collections, history and smart shelves.
  - The shelf filter and `sort=title` use `COALESCE(c.title_key, w.search_key)`.
  - Search listings are not overlaid (`test_search_listings_are_not_overlaid`).
  - The memo is invalidated after every E96 write, in a `finally`.
- **Smart-shelf SQL.**
  - `smart_repo.candidates` joins fixed fragments only: `_STATE_SQL` and `_SORT_SQL` are keyed by `Literal`-validated
    values, and table names come from a fixed dict.
  - Every value is bound, including `IN (?,…)` lists. `text` is matched in Python on the folded key.
  - No user text reaches SQL text. Results are capped at `SMART_SHELF_ITEMS_MAX`, with `truncated` set.
- **SQL location, defaults and routers.**
  - No SQL outside `*repo*.py`.
  - Every cap comes from `defaults.py`, except LATER 9.
  - Routers are thin, and the literal `order`, `stats`, `settings` and `preview` routes are declared before `{id}`.
- **Migration 0006.**
  - All tables are `STRICT, WITHOUT ROWID`, with `profile_id` first and `ON DELETE CASCADE`.
  - CHECKs mirror the caps, and `json_valid` guards the JSON columns.
  - It references only phase-1 tables. Every foreign key and order read has an index.
  - Units and works are never deleted by the catalogue, so history foreign keys cannot poison a flush.
- **Errors.** The three new codes are 409 problem JSON with no internal detail. Bad `tz`, `range` or cursor answer
  422 `VALIDATION_FAILED`. `parse_zone` refuses path-like names.
- **Plan acceptance tests.** Every test that P5-1…P5-6 names exists and passes. The P5-12 guard, exit and INV-23
  suites are not written yet, as expected.

**Declined to judge** (outside this reviewer's scope or the plan):
- the frontend (reviewer B);
- the design review;
- the P5-12 rebase onto phases 3 and 4;
- the owner decisions O-28…O-33, taken as given;
- live `bench_open.py`, which runs only on the home server.

---

## 6. Fix round plan

Each package names its exact backend file set; no file appears in two packages. Each item starts with the failing
test named above (`superpowers:test-driven-development`), then follows `superpowers:verification-before-completion`
with the four CLAUDE.md backend commands. Packages F5B-1 and F5B-2 change P5-0 contract files (`history/types.py`,
`tests/fakes/history.py`, `organise/corrections.py`), and F5B-3 changes `api/schemas.py` and `settings/defaults.py`.
All of them go through the lead.

| Package | Items | Files (exact, disjoint) | Failing tests first |
|---|---|---|---|
| **F5B-1 history** | M1, S1, S2, S3, S4 | `backend/oneshelf/history/types.py`, `backend/oneshelf/history/recorder.py`, `backend/oneshelf/history/service.py`, `backend/tests/fakes/history.py`, `backend/tests/unit/history/test_recorder.py`, `backend/tests/integration/organise/test_history_api.py` | `test_deleted_entry_is_not_written_again` (+ API variant), `test_removing_one_pending_entry_keeps_the_others`, `test_reading_while_paused_is_not_recorded_after_resume`, `test_pause_forgets_after_the_setting_commits`, `test_paging_never_skips_a_stored_entry_behind_invisible_rows`, `test_close_never_raises_when_the_final_flush_fails` |
| **F5B-2 corrections** | S5, S6 | `backend/oneshelf/organise/corrections.py`, `backend/oneshelf/organise/corrections_service.py`, `backend/tests/unit/organise/test_corrections_contract.py`, `backend/tests/unit/organise/test_corrections_service.py` | `test_invalidate_during_a_load_is_not_lost`, `test_type_correction_keeps_an_arabic_pdf_rtl` |
| **F5B-3 contracts** | S7, S8 | `backend/oneshelf/api/schemas.py`, `backend/oneshelf/settings/defaults.py`, `backend/tests/unit/organise/test_phase5_schemas.py` | `test_smart_query_lists_are_unique_and_bounded` (S8 is a comment fix, no test) |

The three packages are independent and can run in parallel. LATER 1 and 2 need a decision first; LATER 11 belongs to
P5-12.
