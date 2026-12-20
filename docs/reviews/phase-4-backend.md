# Phase-4 review A (backend, security, data, speed): OneShelf v2, branch `phase-4` @ 33f9c0c

Reviewer: A (backend, security, data, speed). Reviewer B covers the frontend in a separate file.
- **Scope:** `git diff origin/main...phase-4`, where `origin/main` = 2149bbb (the phase-2 merge). That is 30 commits,
  93 files, +8 506 / −25. The backend part is `backend/**` plus `docs/plan/phase-4.md`.
- **Spec:** CLAUDE.md; docs/plan/phase-4.md (whole, revision 1); ARCHITECTURE §3, §4.5, §5, §6, §7.2 and §10 (INV-1/9/22),
  as the plan cites them; docs/reviews/phase-2.md as the format template.
- **No code was edited.** The only reproductions are pytest files under `/tmp/p4repro/` on the review machine; they are not
  committed.
- **Skill:** I invoked `superpowers:requesting-code-review` to frame the review. No Agent tool was available, so I did
  the review directly by following the skill.
- **References used** (grep only):
  - DB-TXN-001 and DB-TXN-005: one transaction per logical change; dedupe keys for idempotent fan-out. Used for S1 and to
    confirm the dedupe design.
  - DB-LIFE-001 and DB-LIFE-003: the citation check in L10.
  - API-EVENT-003 and API-EVENT-009: the SSE checks and the thin-event check.
  - PERF-DB-014: batching inside one transaction (S1).
  - LIB-MANGA-011 and LIB-MANGA-012: these are repo entries (Suwayomi, Mihon), not rules. They were not needed for any
    finding.

## Verdict

**Not ready to merge. There are two MUST-FIX items, and the first one is the heart of the phase.**

**M1: P4-1 (INV-1, the suspicious-catalogue guard) never landed.**
- Commit 289127d is titled "P4-1: catalogue trust assess/record and apply_catalog hook (INV-1)". Its content is the five
  P4-8 frontend files, identical to c54d37d.
- `catalog_trust.assess` and `catalog_trust.record` still raise `NotImplementedError`. `catalog_write.apply_catalog` has no
  hook. Neither test file exists.
- The rest of the pipeline (detect, scheduler, `check_state`) reads a `catalog_trust` table that nothing ever writes.
- Reproduced end to end through the real `FollowChecker`:
  - A re-keyed source sends one follower a notification with **120 new chapters** and marks all 120 old units missing
    (Review Focus 2).
  - A truncated catalogue (3 of 120) marks **117 units missing** (Review Focus 1).

**M2: following a track whose stored catalogue is incomplete sets a baseline anyway.** The first check then releases every
unit that was not stored. Reproduced: 110 false "new chapters".

The rest of the backend is in good shape:
- Release detection against a baseline is correct and race-safe.
- Exactly one notification per follower holds (the release ledger is keyed per unit, the dedupe key is unique, and the
  writes run under BEGIN IMMEDIATE).
- Checks run at BACKGROUND priority, grouped by source, with jitter, and only from the scheduler thread.
- The read paths (E60/E61/E65/E67/E68) are traced write-free.
- Profile isolation answers 404 (never 403).
- The SSE bus is bounded and never blocks.
- INV-9 and INV-22 hold.
- Phase 4 did not touch the reader or the catalogue refresh path, so the phase-1/2 timing tests are not affected (see L3).

Counts: **MUST-FIX 2 · SHOULD-FIX 6 · LATER 12.**

## 1. Checks (run fresh on 33f9c0c, from `backend/`)

| Command | Result |
|---|---|
| `uv run ruff check .` | All checks passed! |
| `uv run ruff format --check .` | 258 files already formatted |
| `uv run mypy oneshelf` | Success: no issues found in 106 source files |
| `uv run pytest -q` | All dots, exit 0. With the default `addopts` (`-q`), `-q` becomes `-qq` and pytest prints no summary line. |
| `uv run pytest -o addopts="" -q` | **1434 passed, 18 skipped in 118.26s**. The 18 skipped tests are the `live` tests: clearing `addopts` also drops the `-m 'not live'` filter, and they skip without `ONESHELF_LIVE=1`. |
| timing tests: `test_pdf_reader.py`, `test_pdf_pool.py`, `reader/test_reader_speed.py` | Run 3× on phase-4 and 3× on `main` (2149bbb), the two sets at the same time, so each loaded the other: **30 passed each run, on both branches**. See L3. |

- **Authorship:** all 30 phase-4 commits are by `IPurplel`. No commit message has `Co-Authored-By` or any other AI
  trailer.
- **Reproductions** (`/tmp/p4repro/test_repro.py`; GrowingFakeAdapter, FakeClock, real migrations, real `FollowChecker`,
  real `detect` and `notify_release`):

| Scenario | Observed |
|---|---|
| baseline check → 13 h later `rekey` → full check | `result='new', new_units=120`; notifications `[120]`; `missing 120` |
| baseline check → 13 h later `collapse(keep=3)` → full check | `result='ok'`; `missing 117`; `catalog_trust rows 0` |
| a stored catalogue that is incomplete (10 of 120, `complete=False`) → E62 follow → full check 13 h later | `baseline 12:01`; `result='new', new_units=110`; notifications `[110]` |

---

## 2. MUST-FIX (blocks the merge; each fix starts with a failing test)

### M1: INV-1 is absent. P4-1's work is not on the branch, so collapses are believed and re-keys are notified

- **Files:**
  - `backend/oneshelf/library/catalog_trust.py:64-74`: `assess` and `record` raise `NotImplementedError("P4-1")`.
  - `backend/oneshelf/library/catalog_write.py:202`: `apply_catalog` has no trust hook. `git diff origin/main` on this
    file is empty.
  - `backend/tests/unit/library/test_catalog_trust.py` and `backend/tests/integration/test_catalog_trust_refresh.py`
    do not exist.
- **History:** branch `p4-1` = 289127d, and its worktree `/home/user/wt/p4-1` is clean, with no stash. The commit changes only
  the five P4-8 frontend files:
  - `UpdatesScreen.tsx` and `UpdatesScreen.test.tsx`;
  - the snapshot file;
  - `testdata.ts`;
  - `updates.ts`.

  They are the same diff as c54d37d. The P4-1 implementation was never committed anywhere.
- **Problem:**
  - Nothing writes `catalog_trust`. As a result:
    - `detect` never returns `suspicious` or `absorbed` in production;
    - `check_state` never shows `suspicious`;
    - `FollowScheduler._needs_full` never forces the 2 h full re-check.
  - The P4-3 tests (`test_confirmed_rebase_is_absorbed_silently` and others) pass only because they write
    `catalog_trust` rows by hand.
  - End to end (§1 table):
    - A site migration releases the whole catalogue as new (Review Focus 2).
    - A complete-but-truncated listing marks units missing and renumbers them (Review Focus 1). The user-triggered
      refresh in `CatalogService` has the same exposure.
    - A 3asq incremental first page with all-new keys (the `disjoint` rule) would release up to 50 units.
  - Exit criteria 3 and 4 and the phase goal ("a collapsing or re-keyed catalogue never produces false releases") are
    not met.
- **Fix:** implement P4-1 as the plan specifies:
  - `assess` and `record` with the O-25 rules.
  - The hook at the top of `apply_catalog`. On `hold`, apply the result as if stopped early: upsert, append new keys,
    set no `missing_since`, do not renumber. On `confirm` and `trusted`, apply normally. Then call `record`.
  - Two refinements the plan does not spell out:
    1. On `hold`, do **not** overwrite `tracks.catalog_complete`. The stopped-early branch already leaves it alone, so
       routing `hold` through that branch is enough.
    2. "trusted from suspicious" may clear a **collapse** hold only on a **complete** result. Otherwise a stopped-early
       page that shares one key with the stored list can clear the hold. The re-keyed units stored during the hold
       would stay listed and be released on the next check, because the units a hold stored are only marked missing
       by a complete apply.
- **First failing tests:**
  - `test_collapse_holds_and_never_marks_missing` in `tests/unit/library/test_catalog_trust.py`, plus the rest of the
    plan's P4-1 list.
  - **Checker-level tests**, in `tests/integration/test_follow_checks.py`, so this regression is caught where it bites:
    - `test_rekeyed_catalogue_is_held_then_absorbed_without_notifications`: rekey → `suspicious`, 0 notifications →
      ≥ 30 min → confirm → `absorbed`, still 0;
    - `test_collapsing_catalogue_is_suspicious_and_never_marks_missing`;
    - `test_partial_result_does_not_clear_a_collapse_hold`.
  - The phase-1/2 catalogue tests (`tests/unit/library/test_catalog_write.py`, the E26 refresh tests) must stay green
    unchanged. That is the no-regression check for the hook.

### M2: a baseline is set from an incomplete (or stale) stored catalogue, so the first check reports old chapters as new

- **File:** `backend/oneshelf/follows/service.py:132`. The baseline is set when
  `track.catalog_fetched_at is not None and not self.is_refreshing(track_id)`.
- **Problem:**
  - `catalog_fetched_at` is also set when a refresh ended incomplete. For example, a page failed: `complete=False`
    without stopping early, so `catalog_complete = 0` but the fetch time is written.
  - Following such a track sets `baseline_at = now`. The first full check stores every unit that was missing, each
    with `first_seen_at` = check time > baseline, and releases all of them. Reproduced: **110 false new chapters** from
    a 10-of-120 stored list.
  - A stale complete catalogue has a softer version of the same problem. If the list was fetched months ago, every
    chapter published since then arrives as "new" on the first check, although it was published before the follow.
  - The plan's wording ("complete (`catalog_fetched_at` set)") let this through. The plan text should be corrected too
    (lead, P4-12).
- **Fix:** set the baseline from the stored catalogue only when all of these hold:
  - `track.catalog_complete`;
  - `catalog_fetched_at` is within `CATALOG_STALE_AFTER_S` (an existing default; reuse it, do not add a number);
  - the track is not refreshing.

  Otherwise leave the baseline NULL with the 120 s first check. That check is full, sets the baseline, and releases
  nothing (P4-3 rule 2).
- **First failing test:** in `tests/unit/follows/test_service.py`:
  - `test_follow_with_incomplete_catalogue_leaves_baseline_null`;
  - `test_follow_with_stale_catalogue_leaves_baseline_null`.

---

## 3. SHOULD-FIX (fix in this phase; each is cheap)

### S1: a notify failure after the batch commit loses that batch's notifications for good

- **Files:**
  - `backend/oneshelf/follows/checker.py:178-215`: `apply_catalog`, `detect` and `record_check` commit, then
    `notify(...)` runs, inside `try/log`.
  - `backend/oneshelf/notifications/service.py:28-84`: `notify_release` opens its own `transaction`.
- **Problem:**
  - Once `release_units` holds the units, they are never released again: the release ledger is keyed per unit, so each
    unit is released at most once.
  - If `notify_release` raises, the batch exists with **zero** notifications and nothing retries. Causes include
    `database is locked` after the 5 s busy timeout while another writer holds the lock, or a bug in the visibility
    helpers.
  - This breaks "exactly one notification per follower" silently. The plan asked for the separate transaction, but
    DB-TXN-001 (one logical change, one transaction) and DB-TXN-005 (the dedupe key makes a re-run safe) both point the
    other way.
- **Fix:**
  - Split `notify_release` into a non-committing `fan_out(conn, batch) -> (releases, notified)` and keep a thin
    `notify_release` wrapper for callers.
  - The checker calls `fan_out` **inside** its BEGIN IMMEDIATE, after `detect`. A failure then rolls back the batch
    too, and the next check releases and notifies again, exactly once.
  - Publish the `notification` events after the commit, as now. Batching all inserts in the one transaction is also the
    HDD-friendly shape (PERF-DB-014).
- **First failing test:** `test_notify_failure_rolls_back_the_batch_and_the_next_check_notifies_once` in
  `tests/unit/follows/test_checker.py`.

### S2: the hourly notification prune is not wired (P4-4 and P4-5 signatures do not meet)

- **File:** `backend/oneshelf/follows/scheduler.py:186-194`.
- **Problem:**
  - `_prune_notifications` looks up `getattr(service, "prune", None)` and calls `prune(conn, now_iso)`.
  - `notifications/service.py` has no `prune`. The only prune is `notifications_repo.prune(conn, profile_id, *, now)`,
    and it runs only inside `notify_release`, once per inserted notification.
  - So the hourly sweep never prunes. A profile that stops receiving notifications keeps rows older than 90 days
    forever, against O-23 ("the hourly sweep prunes").
  - The `getattr` stub hides the mismatch: no test failed.
- **Fix:**
  - Add `notifications.service.prune(conn, now_iso)`. In one transaction it calls `notifications_repo.prune` for every
    profile from `profiles.repo.list_profiles`; no new SQL is needed.
  - Call it directly from `sweep`, and drop the `getattr`.
- **First failing test:** `test_sweep_prunes_old_notifications_of_a_quiet_profile` in
  `tests/unit/follows/test_scheduler.py`.

### S3: notifications apply hidden sources per work, while follows apply them per track

- **Files:**
  - `backend/oneshelf/notifications/service.py:20-25` (`work_visible_to` → `shelf_repo.work_visible`, work level);
  - `backend/oneshelf/notifications/notifications_repo.py:71-75` (`_visible`: `hidden_sources_sql` on the `works`
    alias only);
  - compare `backend/oneshelf/follows/service.py:64-67`, where a track on a hidden source is invisible.
- **Problem:**
  - Suppose the owner hides 3asq for a member, and the member follows a work's 3asq track while the work also has a
    MangaDex track. Then:
    - E60 and E61 hide that follow (track level);
    - the fan-out still notifies the member about 3asq releases;
    - E65 lists them;
    - E67 counts them in the nav badge and the tile badge.
  - Plan §0.1 asks for hidden sources at fan-out and on every read, and O-8 hides the source, not just whole works.
- **Fix:**
  - Fan-out: skip a follower when its track's `source_id` is in that profile's hidden set, besides the work check.
  - Reads: `page`, `unread_count` and `unread_summary` join `tracks t` and add `t.source_id NOT IN (...)` (bound
    parameters). The rows stay and come back when the source is shown again.
- **First failing tests:**
  - `test_fan_out_skips_a_follower_whose_track_source_is_hidden` in `tests/unit/notifications/test_service.py`;
  - `test_hidden_track_source_hides_its_notifications_and_badge` in `tests/integration/test_notifications_api.py`.

### S4: SQL outside `*repo*` / `catalog_*` modules, one of them in a route handler

- **Files:**
  - `backend/oneshelf/notifications/service.py:39`: `SELECT id, first_seen_at FROM units WHERE id IN (...)`.
  - `backend/oneshelf/api/notifications.py:55-62`: `_units` runs `SELECT id, number, title FROM units ...` inside the
    E65 handler.
- **Problem:** this breaks two CLAUDE.md conventions: SQL lives only in repo/catalog modules, and route handlers are
  thin. Both queries are parameterized, so this is a structure issue, not an injection issue.
- **Fix:**
  - Service: use the existing `catalog_read.get_unit(conn, unit_id)` (`UnitRow` has `first_seen_at`, `number` and
    `title`).
  - E65 preview: add a `notifications_repo` or `catalog_read`-backed helper, and build the preview in a small service
    function. The handler only shapes the answer.
- **First failing test:** a source-scan test, `test_no_sql_outside_repo_modules_in_phase4_packages`. It greps
  `conn.execute(` in `notifications/service.py` and `api/notifications.py` and expects none. Behaviour stays covered by
  the existing E65 tests.

### S5: E66 publishes no `notifications_read` event

- **File:** `backend/oneshelf/api/notifications.py:96-114`.
- **Problem:**
  - The event contract (`events/types.py`, `schemas.LiveEventType`, `types.ts`) has `notifications_read`, and the
    frontend's `events.ts` invalidates the summary on it. No backend code ever publishes it.
  - When the profile marks notifications read on one device or tab, its other open tabs keep a stale unread badge until
    the staleTime refetch.
- **Fix:** after the commit, publish `Event("notifications_read", {"unread": unread})` for `me.id` through
  `runtime.get_publisher(request)`.
- **First failing test:** `test_mark_read_publishes_notifications_read_once` in
  `tests/integration/test_notifications_api.py` (RecordingPublisher on `app.state.events`).

### S6: two timing figures live outside `defaults.py`

- **Files:**
  - `backend/oneshelf/follows/checker.py:36`: `REFRESH_RETRY_S = 60`;
  - `backend/oneshelf/follows/scheduler.py:27`: `STOP_JOIN_S = 5.0`.
- **Problem:** CLAUDE.md says "Defaults live only in `settings/defaults.py`".
- **Fix:** move both into the phase-4 block as `FOLLOW_REFRESH_RETRY_S` and `FOLLOW_SCHEDULER_STOP_JOIN_S`. This is an
  append to a contract file, so it needs the lead's approval; the fix round below assumes that approval.
- **First failing test:** extend `test_phase4_contracts.py`-style consistency in `tests/unit/follows/test_checker.py`:
  the refresh reschedule equals `defaults.FOLLOW_REFRESH_RETRY_S`.

---

## 4. LATER (P4-12 or phase 5; none blocks the merge)

The four "known integration items" are classified here and in S1/S2:

| Item | Classification |
|---|---|
| E66 `NotificationsReadResult` has no `updated` | **L1** (documentation fix) |
| plan says event `follows`, the contract says `follow` | **L2** (documentation fix) |
| the prune sweep is not wired | **S2** |
| a notify failure after the batch commit loses notifications | **S1** |
| timing tests flake under load | **L3**: pre-existing, not a regression |

### L1: E66 `updated`

- The P4-0 contract has only `unread`: `schemas.NotificationsReadResult` and `types.ts`. The handler passes
  `updated=...`, and `_Model(extra="ignore")` drops it silently. The tests assert `{"unread": n}`, and the frontend does
  not use `updated`.
- No user-visible bug. Decision for the lead:
  - either correct plan §4.3 and ARCHITECTURE §6 (P4-12) to `{unread}` and drop the dead `updated=` argument;
  - or add `updated` to both contracts.

### L2: `follow` vs `follows`

- The plan's E68 row and P4-6/P4-7 say `follows`. The contract (`events/types.py`, `LiveEventType`, `types.ts`) and both
  ends of the code use `follow`, plus `units`, `notifications_read` and `hello`.
- Code and contract agree. Fix the plan text and ARCHITECTURE §6 in P4-12.

### L3: timing tests

- `test_pdf_reader` (cold pool), `test_pdf_pool` (timeout) and the reader S-2 tests are **pre-existing timing
  sensitivity, not a phase-4 regression**:
  - phase 4 changes nothing under `oneshelf/reader/` or in those three test files (empty diff);
  - the follow scheduler's first tick is ≥ 60 s after startup, so it never runs inside a test app;
  - 3 loaded runs on each branch passed 30/30 on both phase-4 and `main`.
- The phase-2 review (S7) already flagged `test_pdf_pool`'s timing assumption. Owner: whoever next touches the reader
  tests (phase 3 owns `reader/**`).

### L4: E60 issues about 8 queries per follow

- `follows/service.py:173-180` runs these for every follow:
  - `get_track` and `get_work`;
  - `get_hidden_sources` and `allowed_ratings`, re-read for every row;
  - the watch, the trust row and `new_unit_ids`.
- At household scale (tens of follows) this is fine. At `FOLLOW_MAX_PER_PROFILE` = 2000, no speed figure has been
  measured.
- Hoist the hidden-source and filter reads out of the loop, and add an F-3-style test if the cap stays at 2000.

### L5: checker `follow`/`units` events skip the visibility check

- `checker.py:228-237` publishes to every active follower, including one whose filter now hides the work.
- Only ids are published, for a track the profile followed itself (API-EVENT-009 thin events), so nothing leaks beyond
  what the profile already had. For consistency with §0.1, publish only to followers who can see the work.

### L6: E69 during an in-flight check

- The running check's `record_check` overwrites the `next_check_at = now` that `request_check` wrote. E69 answered
  `queued: true`, but the request is absorbed by a check whose fetch began before it.
- Harmless, but worth one line in ARCHITECTURE, or have `record_check` keep an earlier `next_check_at`.

### L7: shutdown can outlast the 5 s join

- A check waiting on a BACKGROUND ticket, or walking a long 3asq list, outlives `stop()`'s 5 s join. The thread is a
  daemon, so exit is not blocked.
- After the timeout, the closing registry can make that check record a spurious `error` with backoff.
- Let the progress callback return False once the scheduler is stopping, and skip `record_check` on shutdown. Phase-1
  LATER 10 did the same for catalogue refreshes.

### L8: the badge and the work page can disagree

- E67 `works[].new_units` = the sum of `unit_count` over unread notifications.
- E60/E61 `new_units` = released units minus the units the profile has opened.
- So a tile can say 5 new while the work page lists 3, after 2 were read in the reader.
- Align them, for example by having E67 subtract opened units in the same grouped query, or document the difference.

### L9: a stale comment in `defaults.py`

- `NOTIFICATIONS_KEEP_DAYS` says "(read ones first)". O-23 says read and unread both count, and `prune` ignores read
  state. Fix the comment.

### L10: wrong reference citation

- The plan (P4-4, P4-5) and the `notifications_repo.prune` docstring cite **DB-LIFE-001** for the retention sweep. In
  the library, DB-LIFE-001 is "soft delete + a partial index". That fits `follows.removed_at` and the `follows_track`
  partial index.
- Retention is closer to DB-LIFE-003 ("a retention policy"). Correct the citations in P4-12.

### L11: dead stand-ins in `test_follow_checks.py`

- `_impl()` probes `detect(None, "x", ...)` for `NotImplementedError` and falls back to stand-ins. Both real
  implementations exist now, so the stand-ins are dead code, and a future stub regression would pass silently.
- Remove them. This is folded into F4B-1, which owns the file.

### L12: phase-3 rebase and foreign keys (P4-12)

- Phase 3's `catalog_local.py` deletes `units`, `tracks` and `works`. The phase-4 tables reference those without
  cascade: `release_units`, `track_watch`, `catalog_trust` and `notifications`.
- Local works are not followable (O-22), and `record` writes no row for a trusted track, so no rows should exist. P4-12
  should still delete a local work in its exit test after the rebase, with `foreign_keys=1`.

---

## 5. What was checked and is fine

### Release detection (P4-3, `follows/detect.py`, `watch_repo.py`)

- Follows plan rules 1–4.
- The first check only sets the baseline.
- Candidates are `first_seen_at > baseline_at`, still listed, and not already in `release_units`, in source order. So
  "not highest number" holds: 12.5 and unnumbered extras are released.
- The baseline does not move on release.
- `release_units.unit_id` is the PRIMARY KEY, so a unit is released once ever, even if it disappears and comes back.
- Absorption happens once (`rebased_at > baseline_at`, then the baseline moves).
- `test_concurrent_detection_releases_once` uses two connections, threads and BEGIN IMMEDIATE.
- ISO timestamps come from `clock.to_iso`: one fixed format with milliseconds and `Z`, so comparing them as strings is
  safe.

### Exactly one notification per follower (P4-5)

- The dedupe key is `release:{batch.id}`, with `UNIQUE(profile_id, dedupe_key)` and `ON CONFLICT DO NOTHING`. A re-run
  inserts nothing and publishes nothing.
- Units first seen before a profile's follow are excluded per follower (Review Focus 4).
- With `notify=false`, the follower gets no notification but still gets a `ProfileRelease`.
- Events are published after the commit.
- Races:
  - only the scheduler thread runs checks;
  - E69 only moves `next_check_at`;
  - a user's catalogue refresh is not run alongside a check (`is_refreshing` → reschedule), and BEGIN IMMEDIATE
    serializes any overlap anyway;
  - release dedupe sits on the unit, so no interleaving can release a unit twice.
- Review Focus 6: a removed follow is not an active follower, so it is not notified for a batch that ran while it was
  removed. Restore keeps `created_at` (tested).

### Scheduler and checker (P4-4)

- Every source request uses `Ticket(Priority.BACKGROUND)` through the adapter, so it passes through
  `SourceHttp`/governor/robots (F-2 test).
- Checks are grouped by source and run in sequence with `FOLLOW_CHECK_SPACING_S`. At most 2 sources run at once.
- The jitter is ±1 h, with a seeded RNG in the tests.
- Suspicious → 2 h. Backoff is full-jitter, capped, and never sooner than `Retry-After`. `not_found` uses the normal
  interval. Robots, capability, disabled and forbidden-host errors → `skipped`.
- 3asq incremental checks read the first page only (F-1); full checks read every page. A full check runs at least every
  7 days, and whenever the baseline is missing.
- An idle tick is one indexed SELECT (F-6).
- The start delay is 60 s, `stop()` joins and sets the wake event, and E69 has a 10-minute throttle.
- The sink gets only `download_new` releases, and a sink failure never fails the check.
- `detect` failure rolls back the catalogue write.
- No reader code changed (empty diff for `oneshelf/reader/**`), so the reader never waits behind a check.

### No DB write on read paths (F-5)

- E60 and E61 (`test_reads_issue_no_writes`), and E65 and E67, are covered by a `sqlite3` trace over every connection.
- E68 (`test_stream_performs_no_db_writes`):
  - its heartbeat re-validates the session with `load_session`, a SELECT, instead of `SessionStore.resolve`, so no
    activity is recorded;
  - the handler closes its request connection before streaming.
- Session activity elsewhere is batched in memory (phase 1).

### Profile isolation

- Every `follows` and `notifications` statement filters by `profile_id`. The two exceptions are household jobs, and
  both are documented: `active_followers` (background fan-out) and `purge_removed` (sweep).
- Unfollow, restore and E69 on another profile's track → 404.
- Marking another profile's notification id read updates nothing (tested).
- SSE subscribes by the session's profile, and a member never receives the owner's events (tested).
- `new_unit_ids` reads `reading_state` scoped by `profile_id`.

### Content filter

- Applied at E62 (follow), E64 (restore), E69, E60 and E61. E61 answers 404 when no track is visible.
- Applied on every notification read (E65, E67), with rows kept and restored when the filter changes (Review Focus 5,
  tested).
- Applied at fan-out. Hidden sources are per work there; see S3.

### SSE (P4-6)

- `asyncio.Queue(64)` per stream; on overflow the stream is drained and gets one `resync`. Publish is O(streams of that
  profile), never blocks and never raises (Review Focus 7, F-4).
- A ring of 64 events per profile serves `Last-Event-ID` replay. An id that is too old, or larger than the current
  sequence (after a server restart), gets `resync`.
- At most 8 streams per profile and 64 in total; the oldest stream is evicted.
- `close()` ends every stream at shutdown, and `runtime.stop` calls it.
- Headers: `Cache-Control: no-store` and `X-Accel-Buffering: no`. The first frame is `retry:` and the heartbeat is
  `: hb` (API-EVENT-003).
- Events carry only ids and counts (API-EVENT-009).
- No session → 401.

### INV-9

- `FollowWrite.download_new` defaults to False and the model is strict.
- With `NullReleaseSink`, E62 answers 422; with `RecordingReleaseSink(allowed=True)` it is allowed (tested).
- An update changes only `notify` and `download_new`.

### INV-22

- No phase-4 code writes `reading_state`, `progress` or the shelf (`test_never_touches_reading_state`).
- E66 writes only `notifications.read_at`.

### SQL

- Every statement is parameterized. The f-strings interpolate only `?` placeholder lists, fixed column lists, or the
  fixed-alias fragments from `rating_sql` and `hidden_sources_sql`.
- Repo placement is clean apart from S4.

### Migration 0005

- STRICT tables. The per-profile tables lead with `profile_id` and use `ON DELETE CASCADE`.
- `follows_track` is a partial index on active follows; `notifications_unread` is a partial index on unread rows.
- The dedupe index is unique; `unit_count ≥ 1`; `json_valid` is enforced.
- The schema-version tests are set to 5. Never-edit-a-migration holds: 0005 is new.

### Defaults

- Every figure is in the phase-4 block, apart from S6.
- No figure raises a source budget. The check spacing comes on top of the governor.

### `app.py`

- `follows_runtime.start` runs before `ready = True`.
- `stop` runs before `sessions.stop()` and before the catalogue and registry shut down.
- The routers are mounted in a separate loop. There is no route clash: `GET /follows/summary` against
  `PUT/DELETE /follows/{track_id}`.

### Phase-1/2 catalogue refresh

- Unchanged: `catalog_write.py` and `catalog.py` have empty diffs, and the full suite is green. M1 must keep it that
  way; its test list includes the existing catalogue tests.

---

## 6. Fix round plan

There are four packages with disjoint file sets and no frontend files. Each package starts with the failing test named
in it, then runs the CLAUDE.md backend command set under `superpowers:verification-before-completion`. The packages can
run in parallel: no file appears in two of them.

### F4B-1: INV-1 catalogue trust (M1, plus L11)

- **May edit:**
  - `backend/oneshelf/library/catalog_trust.py`;
  - `backend/oneshelf/library/catalog_write.py` (the hook in `apply_catalog` only);
  - `backend/tests/unit/library/test_catalog_trust.py` (new);
  - `backend/tests/integration/test_catalog_trust_refresh.py` (new);
  - `backend/tests/integration/test_follow_checks.py`.
- **Covers:**
  - M1: `assess`, `record` and the `apply_catalog` hook. A hold keeps `catalog_complete`. Only a complete result clears
    a collapse hold.
  - L11: remove the stand-ins.
- **First failing test:** `test_collapse_holds_and_never_marks_missing`. Then, at checker level,
  `test_rekeyed_catalogue_is_held_then_absorbed_without_notifications` in `test_follow_checks.py`.

### F4B-2: the follow baseline (M2)

- **May edit:**
  - `backend/oneshelf/follows/service.py`;
  - `backend/tests/unit/follows/test_service.py`;
  - `backend/tests/integration/test_follows_api.py`.
- **Covers:** M2. The baseline is set only for a complete, fresh (`CATALOG_STALE_AFTER_S`), non-refreshing catalogue.
  L4 (hoisting the per-row settings reads) may ride along if it is trivial.
- **First failing test:** `test_follow_with_incomplete_catalogue_leaves_baseline_null`.

### F4B-3: checks, fan-out and sweep (write side: S1, S2, S3 fan-out half, S4 service half, S6)

- **May edit:**
  - `backend/oneshelf/follows/checker.py`;
  - `backend/oneshelf/follows/scheduler.py`;
  - `backend/oneshelf/notifications/service.py`;
  - `backend/oneshelf/settings/defaults.py` (two appended names, lead-approved);
  - `backend/tests/unit/follows/test_checker.py`;
  - `backend/tests/unit/follows/test_scheduler.py`;
  - `backend/tests/unit/notifications/test_service.py`.
- **Covers:**
  - S1: a non-committing `fan_out` inside the checker's transaction, with the events after the commit.
  - S2: `service.prune(conn, now)` over all profiles, called directly from `sweep`.
  - S3 fan-out: track-source hidden check.
  - S4: the service uses `catalog_read.get_unit`, with no raw SQL.
  - S6: `FOLLOW_REFRESH_RETRY_S` and `FOLLOW_SCHEDULER_STOP_JOIN_S`.
- **First failing test:** `test_notify_failure_rolls_back_the_batch_and_the_next_check_notifies_once`. Then:
  - `test_sweep_prunes_old_notifications_of_a_quiet_profile`;
  - `test_fan_out_skips_a_follower_whose_track_source_is_hidden`.

### F4B-4: notification reads and E66 (read side: S3 read half, S4 handler half, S5)

- **May edit:**
  - `backend/oneshelf/notifications/notifications_repo.py`;
  - `backend/oneshelf/api/notifications.py`;
  - `backend/tests/unit/notifications/test_repo.py`;
  - `backend/tests/integration/test_notifications_api.py`.
- **Covers:**
  - S3 reads: `page`, `unread_count` and `unread_summary` exclude tracks on hidden sources.
  - S4: the E65 unit preview SQL moves into the repo, and the handler only shapes the answer.
  - S5: E66 publishes `notifications_read` after the commit.
  - Optional, if the lead decides L1 that way: drop the dead `updated=` argument.
- **First failing test:** `test_hidden_track_source_hides_its_notifications_and_badge`. Then
  `test_mark_read_publishes_notifications_read_once`.

### For the lead (not a fix package)

- Correct plan §6 P4-2 step 2 (the baseline condition, M2), §4.3 E66 and E68 (L1, L2) and the DB-LIFE citations (L10).
  P4-12 then carries the same into ARCHITECTURE §6.
- Record in the phase-4 PR description that commit 289127d's title does not match its content (M1). Do not rewrite the
  shared history.
