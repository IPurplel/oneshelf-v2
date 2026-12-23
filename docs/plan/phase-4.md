# Phase 4 — Implementation plan (follow & notifications)

> **For agentic workers:** every package follows CLAUDE.md "How agents work here". Invoke each skill explicitly with
> the Skill tool. Use the reference library through `REFERENCE_INDEX.md` and grep. Implement package by package with
> `superpowers:subagent-driven-development` (one worker per package, lead review per PR). Steps use checkbox
> (`- [ ]`) syntax.

**Goal:** a profile follows a work's track (work + language + source). OneShelf checks followed tracks in the
background, and each new chapter produces exactly one notification per following profile. A collapsing or re-keyed
catalogue never produces false releases. Badges, an Updates inbox and live events keep the UI current. Downloading
new releases is an explicit opt-in per follow, off by default.

**Architecture:** this phase adds three backend packages:
- `oneshelf/follows/` holds follows, the watch, detection, the checker, the scheduler and the runtime wiring.
- `oneshelf/notifications/` holds the repository and the fan-out service.
- `oneshelf/events/` holds the per-profile SSE bus.

It also adds `library/catalog_trust.py`, the INV-1 guard, which `catalog_write.apply_catalog` calls. Checks reuse
`adapter.list_units` and `catalog_write`, both unchanged in behaviour, with a **BACKGROUND** governor ticket. The
reader hot path is untouched. Nothing is written on a read path: GET handlers and the SSE stream only read, and every
write happens in a scheduled check or in an explicit user action.

**Tech stack:** as phase 2. **No new dependency.** SSE is a plain `StreamingResponse`, and the browser uses
`EventSource`.

**Spec:** `docs/ROADMAP.md` "Phase 4", `docs/ARCHITECTURE.md` (§3, §4.5, §5, §6, §7.1–§7.2, §9, §10 INV-1/9/22,
§11), `CLAUDE.md`, `docs/DESIGN.md` (all of it, before any frontend package), and this plan.

Revision 1, 2026-12-20 (lead). P4-0 is done on branch `phase-4`, which was cut from `main` @ 2149bbb.

---

## 0. How the work runs

```
P4-0 lead: contracts, seams, repos, stubs (done) ── on branch phase-4
        │
        ├── P4-1 catalogue trust (INV-1) ───────────┐
        ├── P4-2 follows service + API ─────────────┤
        ├── P4-3 release detection ─────────────────┤  backend, parallel
        ├── P4-5 notifications + API ───────────────┤
        ├── P4-6 event bus + SSE ───────────────────┤
        ├── P4-4 checker + scheduler (tests on      │
        │        fakes of P4-1/3/5 until merged) ───┤
        ├── P4-7 FE live events + Updates nav ──────┤
        ├── P4-8 FE Updates inbox ──────────────────┤  frontend, parallel (mockApi + fixtures)
        ├── P4-9 FE Following list ─────────────────┤
        ├── P4-10 FE work-page follow panel ────────┤
        └── P4-11 FE new-chapter badges ────────────┘
                         │ all merged, then phase 3 merged into main, phase-4 rebased
                         ▼
        P4-12 integration, phase-3 download wiring, exit tests, docs (sequential, lead)
```

- **Base branch is `phase-4`.** Package branches are named `p4-<n>-<slug>` (for example `p4-3-detect`). Each starts
  from `phase-4` and opens a PR into `phase-4`.
- **Phase 3 is not merged yet** (it is on `origin/phase-3`). The merge order is phase 3 → phase 4 → phase 5. No
  package edits a file that phase 3 adds or changes, apart from the append-only shared edits in §3.1. **No package
  imports `oneshelf.files.*`.**
- Workers: Sonnet (medium). Lead: Opus (high). The lead owns the contracts, reviews every PR against this plan,
  ARCHITECTURE and CLAUDE.md, and takes the owner decisions (§2).
- **Skills (mandatory; say so in the PR):**
  - `superpowers:test-driven-development` before any implementation code.
  - `superpowers:systematic-debugging` on any failure.
  - `superpowers:verification-before-completion` before saying done. Paste the CLAUDE.md command output.
  - `superpowers:requesting-code-review` when the package is complete.
- **References:** each package's "Skills & references" line names the starting IDs. All were verified present in
  `/home/user/refs` on 2026-12-20. No library has an ID for "catalogue collapse detection". Do not invent one.
- **Contract files are read-only for P4-1…P4-11:**
  - the phase-1/2 list in CLAUDE.md;
  - `db/migrations/0005_follows.sql`, `events/types.py` and `follows/types.py`;
  - the phase-4 blocks of `defaults.py`, `schemas.py`, `types.ts` and `keys.ts`;
  - `tests/fakes/{follows,release_source}.py`;
  - `src/test/mockApi.ts`, `src/app/toast.tsx` and `src/features/follows/useFollowSummary.ts`.

  If a contract is wrong, stop and report it to the lead.
- **Merge order:** P4-0 → P4-1, P4-3, P4-5, P4-6 (any order) → P4-2 → P4-4 → P4-7…P4-11 (any order) → P4-12.
- **Definition of done** for each package:
  - the acceptance tests exist and pass;
  - the CLAUDE.md commands pass for the side touched (output pasted);
  - no file outside the package's ownership changed;
  - new UI strings exist in both `en` and `ar`;
  - the PR has **References** and **Skills** sections.

### 0.1 Global constraints (every package)

- **Checks are background work.** Every source request a check makes uses a `Priority.BACKGROUND` ticket through
  `SourceHttp`, which applies the governor, robots and Crawl-delay. A check never raises a budget. A reader request
  (VIEW/NEAR) always overtakes a check.
- **No DB write on a read path** (CLAUDE.md speed rules):
  - E60, E61, E65, E67 and E68 only read.
  - Marking a notification read is an explicit POST (E66).
  - The scheduler writes only in its own thread.
  - Opening a work page does not write either: it is the frontend that calls E66 (O-26).
- **Per-profile isolation:**
  - `follows` and `notifications` rows are always filtered by `profile_id`.
  - Another profile's follow or notification answers 404, never 403.
  - `track_watch`, `release_*` and `catalog_trust` are household tables with no profile data. They hold only
    track and unit ids.
- **Content filter (ARCHITECTURE §4.5) and hidden sources (O-8)** are checked at follow time (E62), at fan-out
  (P4-5), and again on every read (E60/E61/E65/E67). A work the profile can no longer see disappears from every
  list and count. Its rows stay, and come back if the filter allows the work again.
- **INV-9:** `download_new` defaults to false and is set only by an explicit E62 body. E62 refuses `download_new:
  true` with 422 when `sink.download_allowed(source)` is false: always with `NullReleaseSink` (no download engine),
  and with `DownloadReleaseSink` (P4-12) when the household source policy forbids permanent copies.
- **INV-22:** nothing in this phase writes `reading_state`, `progress` or the shelf. Opening a notification
  navigates to the work and marks the notification read, and that is all it does.
- **Tests never touch the network.** Checks run against `GrowingFakeAdapter` (`tests/fakes/release_source.py`):
  `grow`, `collapse`, `restore`, `rekey`, and 50-per-page newest-first paging. Time comes from `FakeClock`
  (`tests/fakes/follows.py`).
- **Defaults** live only in the phase-4 block of `defaults.py`. If a package needs a number, it asks the lead.

### 0.2 Review focus (failure modes no single happy-path test covers; each has a test in its owner package)

1. **A source answers a truncated catalogue.** For example, 3asq returns 3 of 120 chapters during an outage. Units
   must not be marked missing, the next check must not re-release them, and no notification appears → P4-1
   `test_collapse_holds_and_never_marks_missing`, P4-12 `test_collapsing_catalogue_is_suspicious_and_silent`.
2. **A source re-keys every chapter** (a site migration changes every URL). The confirmed rebase absorbs the change
   without notifying 120 "new" chapters → P4-3 `test_confirmed_rebase_is_absorbed_silently`.
3. **Two checks race.** A scheduled check and a user's catalogue refresh, or two scheduler threads, both apply the
   same new units. Exactly one batch results → P4-3 `test_concurrent_detection_releases_once` (two connections,
   BEGIN IMMEDIATE).
4. **A profile follows after the units appeared.** Within one batch, a profile that followed later must not be told
   about units first seen before its follow → P4-5 `test_units_before_follow_are_not_notified`.
5. **A follower's filter tightens, or the source becomes hidden, after the notification was written.** The
   notification and its badge disappear without being deleted → P4-5 `test_filter_change_hides_existing_notifications`.
6. **Unfollow, then undo after a check ran in between.** Undo restores the follow with its original `created_at`,
   and the check's batch was not notified to the removed follow → P4-2 `test_undo_after_check_keeps_created_at`.
7. **A slow SSE client** must never block the checker. Its queue overflows and it gets `resync` → P4-6
   `test_slow_subscriber_gets_resync_and_never_blocks_publish`.

---

## 1. What exists and what is new

| Area | Exists (phases 1–3) | New in phase 4 |
|---|---|---|
| Catalogue | `adapter.list_units` (complete or stopped early), `catalog_write.apply_catalog` (marks missing and renumbers on complete results), `units.first_seen_at` | INV-1 trust state per track (`catalog_trust`), hold mode in `apply_catalog` |
| Background | Catalogue refresh threads (`CatalogService`), governor priorities | Follow scheduler (one thread plus a small pool), BACKGROUND checks grouped by source |
| Per-profile data | Shelf, progress, settings, content filter, hidden sources | `follows`, `notifications` |
| Live UI | Polling via TanStack Query | `GET /api/events` (SSE) → query invalidation |
| Downloads | Phase 3 (merged in P4-12): eligibility, job queue, engine | `ReleaseSink` seam: `DownloadReleaseSink` when the download engine runs (P4-12), else `NullReleaseSink` |

## 2. Owner decisions (provisional; the lead decided them under the owner's delegation, and the owner may change them)

Phase 3 used O-16…O-20, so phase 4 uses **O-21…O-26**. They go into ARCHITECTURE §15 in P4-12.

| # | Question | Decision (ships until the owner says otherwise) |
|---|---|---|
| **O-21** | How often should a followed track be checked? | Every **12 h ± 1 h** jitter (`FOLLOW_CHECK_INTERVAL_S`, `FOLLOW_CHECK_JITTER_S`). A full check at least every 7 days. A manual "check now" (E69) at most once per 10 min per track. |
| **O-22** | Can a book from Gutenberg, Standard Ebooks, arXiv, Safahat, Noor Book or a local import be followed? | **No.** These sources publish a work once, and "new chapter" has no meaning there (`FOLLOW_EXCLUDED_SOURCES`). The follow button is absent on those works. |
| **O-23** | How long are notifications kept? | **90 days or the newest 500 per profile**, whichever limit is hit first. Read or unread, both count. The hourly sweep prunes. |
| **O-24** | Where does the inbox live? | A **fifth destination**, "التحديثات / Updates", in the sidebar and the bottom bar, with an unread count. The "Following" list is reached from the Updates screen header and from Settings, not from the nav. |
| **O-25** | When is a shrunken or changed catalogue believed? | When it loses ≥ 5 units **and** ≥ 50 % of the known ones, it is held as **suspicious**. Nothing is marked missing, nothing is released, and a full re-check runs in 2 h. A second complete check, ≥ 30 min later and agreeing on the same lost set, **confirms** it. The change is then applied, and any re-keyed units are absorbed **without** notifications. A partial (first-page) check that shares no key with ≥ 5 known units is also suspicious. |
| **O-26** | Does opening a work page clear its notifications? | **Yes.** The work page calls E66 `{work_id}` once when it opens with unread notifications for that work, so the badge clears. Opening a single chapter does not mark anything. |
| (undo) | How long is an unfollow undoable? | 10 min (`FOLLOW_UNDO_WINDOW_S`). A toast with "Undo" shows for 8 s, and the Following list keeps an "Undo" row until the window ends. |

## 3. File ownership

| Package | Owns |
|---|---|
| P4-0 (lead, done) | `db/migrations/0005_follows.sql`; `settings/defaults.py` (phase-4 block); `api/schemas.py` (phase-4 block); `events/{__init__,types}.py`; `events/bus.py` (stub → P4-6); `follows/{__init__,types}.py`; `follows/follows_repo.py` (→ P4-2), `follows/watch_repo.py` (→ P4-3), `follows/runtime.py` (→ P4-4); stubs `follows/{detect,checker,scheduler}.py`, `notifications/{__init__,service}.py`, `library/catalog_trust.py` (`get_state` implemented); empty routers `api/{follows,notifications,events}.py`; `app.py` (imports, `follows_runtime.start/stop`, one router loop); `tests/fakes/{follows,release_source}.py`; `tests/unit/{db/test_migration_0005,core/test_phase4_contracts,test_profile_scoping_phase4,test_phase4_fakes}.py`; `tests/unit/follows/{conftest,test_follows_repo,test_watch_repo}.py`; `tests/integration/test_phase4_wiring.py`; `frontend/src/api/{types,keys}.ts` (phase-4 blocks) + `keys.phase4.test.ts`; `src/test/mockApi.ts` (ambient routes) + `mockApi.phase4.test.ts`; `src/app/toast.tsx` (action) + `toast.action.test.tsx`; `src/app/routes.tsx` (`/updates`, `/following`) + `routes.phase4.test.tsx`; `src/features/follows/useFollowSummary{,.test}.ts(x)`; `src/i18n/strings/{follows,following,updates}.ts` (skeletons) + `index.ts`; stubs `src/features/updates/UpdatesScreen.tsx`, `src/features/following/FollowingScreen.tsx`; this plan |
| P4-1 | `library/catalog_trust.py` (`assess`, `record`); `library/catalog_write.py` (the trust hook in `apply_catalog` only); `tests/unit/library/test_catalog_trust.py`; `tests/integration/test_catalog_trust_refresh.py` |
| P4-2 | `follows/service.py` (new); `follows/follows_repo.py`; `api/follows.py`; `tests/unit/follows/test_service.py`; `tests/integration/test_follows_api.py` |
| P4-3 | `follows/detect.py`; `follows/watch_repo.py`; `tests/unit/follows/test_detect.py` |
| P4-4 | `follows/checker.py`; `follows/scheduler.py`; `follows/runtime.py`; `tests/unit/follows/{test_checker,test_scheduler}.py`; `tests/integration/test_follow_checks.py` |
| P4-5 | `notifications/notifications_repo.py` (new); `notifications/service.py`; `api/notifications.py`; `tests/unit/notifications/**`; `tests/integration/test_notifications_api.py` |
| P4-6 | `events/bus.py`; `api/events.py`; `tests/unit/events/**`; `tests/integration/test_events_api.py` |
| P4-7 | `src/api/events.ts` (+ test); `src/app/Shell.tsx` (+ `Shell.test.tsx`); `src/app/LiveEvents.tsx` (new, mounted in Shell); `src/i18n/strings/shell.ts` |
| P4-8 | `src/features/updates/**`; `src/i18n/strings/updates.ts` |
| P4-9 | `src/features/following/**`; `src/i18n/strings/following.ts` |
| P4-10 | `src/features/follows/FollowPanel*.tsx` (+ tests), `src/features/follows/hooks.ts`; `src/i18n/strings/follows.ts`; `src/features/work/WorkScreen.tsx` (**one** import line and **one** `<FollowPanel workId=… />` line; nothing else) |
| P4-11 | `src/features/shelf/WorkTile.tsx` (+ `WorkTile.test.tsx`); `src/features/shelf/ShelfScreen.tsx`; `src/features/home/HomeScreen.tsx` (badge wiring only); `src/features/follows/NewBadge.tsx` (+ test) |
| P4-12 | `follows/download_sink.py` (new); `tests/integration/test_phase4_exit.py`, `tests/unit/follows/test_download_sink.py`; `docs/ARCHITECTURE.md`; `docs/DESIGN.md` §7; `docs/ROADMAP.md`; `docs/design-review/phase-4/**`; the rebase onto phase 3; integration fixes (each named in the PR) |

### 3.1 Shared files that phase 3 also changes (conflict plan for the rebase)

Phase 4 edits these files **append-only**, in self-contained blocks, so that rebasing onto phase 3 is mechanical:

- `defaults.py`, `schemas.py` and `types.ts`: a phase-4 block at the end of the file.
- `keys.ts`: two new top-level keys (`follows`, `notifications`) after the existing ones.
- `app.py`: the import lines, one `follows_runtime.start(...)` line before `app.state.ready = True`, one
  `follows_runtime.stop(app)` line after `stop.set()`, and a separate router loop.
- `routes.tsx`: two lines after `settings`. Phase 3 adds `downloads` after `shelf`, so the two edits do not overlap.
- `i18n/strings/index.ts`: imports and spreads. A trivial conflict is expected next to phase 3's `storage` import.
- Tests that count the schema version (`test_migrate.py`, `test_migration_0003.py`, `test_system_api.py`): set to 5.
- `test_profile_scoping.py`: the PER_PROFILE regex.

**Phase-4 packages never touch** these files that phase 3 changes: `catalog.py`, `api/works.py`, `api/sources.py`,
`progress/service.py`, `reader/**`, `sources/{base,http,governor}.py`, `core/errors.py`, `api/deps.py`,
`ChapterList.tsx`, `LatestRow.tsx`, `features/settings/**`, `errors.ts`, `work.ts`, `settings.ts`, `search.ts`.
`WorkScreen.tsx` gets the two lines from P4-10 only. Phase 3 changes this file too, so P4-12 resolves that conflict.

**No new error code:**
- Not followable → `409 CAPABILITY_UNAVAILABLE`.
- Over the follow cap, or `download_new` not allowed → `422 VALIDATION_FAILED`.
- Unknown or invisible track, or another profile's row → `404 NOT_FOUND`.

---

## 4. Contracts (P4-0, done)

### 4.1 `settings/defaults.py` (phase-4 block)

These are the follow-check, scheduler, trust, notification and event figures listed in §2. The block also has
`FOLLOW_EXCLUDED_SOURCES` (O-22) and `FOLLOW_FIRST_PAGE_ONLY_SOURCES = ("3asq",)`: an incremental check of these
sources reads only the first, newest-first chapter-list page, as the ROADMAP requires. Every figure is a cap or an
interval. None of them raises a source budget.

### 4.2 Migration `0005_follows.sql`

- **`follows`**
  - Primary key: `(profile_id, track_id)`.
  - Columns: `work_id`, `notify` (default 1), `download_new` (default 0, INV-9), `created_at`, `updated_at`,
    `removed_at` (soft unfollow).
  - Indexes: partial `follows_track WHERE removed_at IS NULL`; `follows_work`; `follows_removed`.
- **`track_watch`** (one row per followed track)
  - Columns: `baseline_at`, `last_check_at`, `last_full_at`, `next_check_at`, `last_result`, `last_error_code`,
    `failures`.
  - `last_result` is one of `ok | new | suspicious | error | skipped`.
- **`release_batches`** `(id, track_id, detected_at, unit_count ≥ 1)`.
- **`release_units`**
  - Columns: `unit_id` (primary key), `batch_id`, `track_id`.
  - A unit is released **at most once**, ever.
- **`catalog_trust`**
  - Columns: `track_id` (primary key), `state` (`trusted | suspicious`), `reason` (`collapse | disjoint`),
    `lost_hash`, `lost_count`, `known_count`, `suspicious_since`, `last_suspicious_at`, `rebased_at`.
- **`notifications`**
  - Primary key: `(profile_id, id)`.
  - Columns: `kind` (`release`), `dedupe_key`, `work_id`, `track_id`, `batch_id`, `unit_ids_json`, `unit_count`,
    `created_at`, `read_at`.
  - `UNIQUE (profile_id, dedupe_key)`.
  - Indexes: `(profile_id, created_at, id)` for the keyset cursor; partial unread `(profile_id, work_id)`.

### 4.3 HTTP contract (`api/schemas.py`, mirrored in `types.ts`)

| # | Route | Who | Contract |
|---|---|---|---|
| E60 | `GET /api/follows` | profile | → `FollowList {items: FollowItem[]}`. Active follows only, newest first, filter and hidden sources applied. |
| E61 | `GET /api/works/{work_id}/follows` | profile | → `WorkFollows {work_id, tracks: TrackFollow[]}`. One entry per visible track; `followable`, `following`, `new_unit_ids`. 404 if the work is not visible. |
| E62 | `PUT /api/follows/{track_id}` | profile | `FollowWrite {notify=true, download_new=false}` (strict) → `FollowItem`. Creates or updates. A re-follow after removal is a new follow (new `created_at`). Errors: 404 invisible; 409 not followable; 422 cap or `download_new` not allowed. |
| E63 | `DELETE /api/follows/{track_id}` | profile | → `FollowRemoved {track_id, undo_until}`. Soft delete. 404 if not following. |
| E64 | `POST /api/follows/{track_id}/restore` | profile | → `FollowItem`. Only within the undo window, keeping the original `created_at`; else 404. |
| E65 | `GET /api/notifications?before=&limit=` | profile | → `NotificationPage {items, unread, next_before}`. Keyset on `(created_at, id)`, newest first; `limit` ≤ `NOTIFICATIONS_PAGE_MAX`. |
| E66 | `POST /api/notifications/read` | profile | `NotificationsRead` (exactly one of `ids` / `work_id` / `all`) → `NotificationsReadResult {unread}` (corrected in P4-12: the contract never had `updated`). |
| E67 | `GET /api/follows/summary` | profile | → `FollowSummary {unread, works: [{work_id, new_units}]}`. Read only. Sized for the nav badge and the tiles. |
| E68 | `GET /api/events` | profile | `text/event-stream`. Event types (`LiveEventType`): `hello`, `notification`, `notifications_read`, `follow`, `units`, `resync` (corrected in P4-12: the type is `follow`, not `follows`); `id:` per event and once on connecting; `Last-Event-ID` replay. The server ends every stream first when it stops. A heartbeat comment every `EVENTS_HEARTBEAT_S`; `retry: EVENTS_RETRY_MS`. |
| E69 | `POST /api/follows/{track_id}/check` | profile (a follower) | → `FollowCheckRequested {track_id, queued, next_check_at}`. At most once per `FOLLOW_MANUAL_CHECK_MIN_S`; otherwise `queued: false`. |

Events are thin (`LiveEvent {type, unread?, work_id?, track_id?, notification_id?, check_state?}`: ids and counts
only). The client refetches what it shows (`keys.ts`): `follow`, `units`, `notification` and `resync` invalidate
`keys.follows.all`; `notification`, `notifications_read` and `resync` invalidate `keys.notifications.all`; `hello`
changes nothing. E66 publishes `notifications_read`; `hello` is reserved and not sent today.

### 4.4 Internal contracts

- **`follows/types.py`**
  - Data types: `FollowRow`, `WatchRow`, `DueTrack`, `ReleaseBatch`, `DetectResult`,
    `ProfileRelease(profile_id, track_id, work_id, unit_ids, download_new)`.
  - `ReleaseSink` protocol: `download_allowed(source_id)` and `on_releases(conn, releases)`. `NullReleaseSink`
    implements it as "never allowed" and does nothing on releases.
  - `is_followable(info)`: the source has the `catalog` capability and is not in `FOLLOW_EXCLUDED_SOURCES`.
  - `check_state(watch, trust)`: returns `suspicious`, `pending`, `error` or `ok`.
- **`events/types.py`**
  - `Event(type, data)`.
  - `EventPublisher` protocol: `publish(profile_id, event)`, which is thread-safe and never blocks, and `close()`.
  - `NullPublisher`.
- **`library/catalog_trust.py`**
  - `get_state(conn, track_id) -> TrustState` (implemented).
  - `assess(conn, track_id, result, *, fetched_at) -> Assessment(verdict: trusted|hold|confirm, reason, lost, known_count)` (P4-1).
  - `record(conn, track_id, assessment, *, fetched_at)` (P4-1).
- **`follows/runtime.py`**
  - `start(app, config, registry)` sets these on `app.state`:
    - `events`: an `EventBus`, or a `NullPublisher` while the bus is a stub;
    - `release_sink`: `NullReleaseSink()`;
    - `follow_scheduler`.
  - `stop(app)`.
  - Getters: `get_publisher`, `get_release_sink`, `get_follow_scheduler`. The routers use these instead of `api/deps.py`.
- **Fakes**
  - `RecordingPublisher`, `RecordingReleaseSink(allowed)` and `FakeClock` (`now`, `advance`, `set`, `install`).
  - `GrowingFakeAdapter` (`grow`, `collapse`, `restore`, `rekey`, paged `list_units`).

### 4.5 Frontend contract

- **`types.ts` phase-4 block:** `FollowItem`, `TrackFollow`, `WorkFollows`, `FollowRemoved`, `FollowCheckRequested`,
  `Notification`, `NotificationPage`, the `NotificationsRead` union, `NotificationsReadResult`, `FollowSummary`,
  `LiveEvent`.
- **`keys.ts`**
  - `keys.follows.{all, list, summary, work(id)}`
  - `keys.notifications.{all, list}`
- **`useFollowSummary()` / `useNewUnits(workId)`** (`src/features/follows/useFollowSummary.ts`) are shared by
  P4-7, P4-10 and P4-11.
- **Toast:** `confirm(text, {action: {label, onClick}})`. A toast with an action stays 8 s (UX-FB-008).
  Its action button is `md` (44 px) on every width (P4-12; `sm` is desktop-only, DESIGN §13).
- **`api.del<T>(path)`** returns the parsed DELETE body (fix round, ratified in P4-12): the Following undo row reads
  E63's `undo_until` from it.
- **Shared components added in the fix round** (ratified in P4-12, DESIGN §13 entries exist): `Badge` (count and new
  tones) and `Menu` (the one WAI-ARIA menu button; `ItemMenu` is its '⋯' trigger).
- **`mockApi` ambient routes:** E67 → `{unread: 0, works: []}`, and E61 → `{tracks: []}`. Existing screen tests keep
  passing when the Shell or a work page starts reading them.
- **Routes:** `/updates` and `/following` (stub screens). **i18n skeletons:** `follows.ts` (shared badge and toast
  keys), `following.ts`, `updates.ts`.

### 4.6 P4-0 acceptance tests (all green)

- `test_migration_0005.py`: tables, the checks, the unique dedupe key, the partial indexes.
- `test_phase4_contracts.py`: defaults are consistent, `FollowWrite` never downloads by default, the
  `NotificationsRead` exactly-one rule, `is_followable`, `check_state`, `NullReleaseSink`.
- `test_follows_repo.py` and `test_watch_repo.py`: every statement is scoped by profile; restore keeps
  `created_at`; `due` only returns tracks with an active follow; `insert_batch` skips units that were already
  released.
- `test_profile_scoping_phase4.py`: classification of the new tables.
- `test_phase4_fakes.py`.
- `test_phase4_wiring.py`: the app starts and stops with the runtime, and the routers are mounted.
- Frontend: `keys.phase4.test.ts`, `mockApi.phase4.test.ts`, `toast.action.test.tsx`, `useFollowSummary.test.tsx`,
  `routes.phase4.test.tsx`.

---

## 5. Speed and load targets

| # | Target | How it is shown |
|---|---|---|
| F-1 | A due check of a 3asq track (incremental) costs **one** chapter-list request | P4-4 `test_incremental_3asq_reads_first_page_only` (adapter call count) |
| F-2 | A check never delays a reader request: its tickets are BACKGROUND | P4-4 `test_checks_use_background_tickets` (governor spy) |
| F-3 | E67 answers in ≤ 20 ms with 2 000 follows and 500 notifications (local, warm SQLite) | P4-5 `test_summary_is_fast` |
| F-4 | Publishing an event never blocks: one `call_soon_threadsafe` per subscriber, O(1) | P4-6 `test_publish_cost_is_constant` |
| F-5 | No write on read paths: E60/E61/E65/E67/E68 issue no INSERT/UPDATE/DELETE | `sqlite3` trace in P4-2/P4-5/P4-6 integration tests |
| F-6 | The scheduler at rest (nothing due) does one indexed `SELECT` per tick | P4-4 `test_idle_tick_is_one_select` |

---

## 6. Work packages

### P4-0 — Lead: contracts, seams, repos, stubs (done)

- [x] §4.6 tests first (RED), then §4.1–§4.5; full backend and frontend command sets green. Commits: `feat(contracts):
  phase-4 backend contracts …` and `feat(contracts): phase-4 frontend contracts …`.
- [x] This plan.

### P4-1 — Catalogue trust (INV-1 suspicious catalogue)

**Owns:** §3. **Consumes:** `catalog_trust.get_state`, `CatalogResult`, the `0005` `catalog_trust` table.
**Skills & references:** TDD, systematic-debugging, verification, code review. DB-TXN-001 (one transaction per
logical change), DB-CONSTR-001, LIB-MANGA-011 (chapter-list sync). No reference covers collapse detection; the rule
is O-25.

1. `assess(conn, track_id, result, *, fetched_at)`. **known** is the track's listed units (`missing_since IS NULL`).
   - **Complete result:**
     - `lost` = known keys absent from the result.
     - If `len(lost) ≥ CATALOG_SUSPICIOUS_MIN_LOST` **and** `len(lost) / known ≥ CATALOG_SUSPICIOUS_MIN_FRACTION`:
       - the verdict is `confirm` when the stored state is `suspicious`, its `lost_hash` equals
         `sha256(sorted(lost))`, and `fetched_at - suspicious_since ≥ CATALOG_SUSPICIOUS_CONFIRM_MIN_S`;
       - otherwise it is `hold`, with reason `collapse`.
     - Otherwise the verdict is `trusted`.
   - **Stopped-early result:** `hold`/`disjoint` when the result shares no key with known and `known ≥
     CATALOG_SUSPICIOUS_MIN_LOST`; otherwise `trusted`.
2. `record(...)` upserts `catalog_trust`, and **only when something changes**:
   - `hold`: set `suspicious`, keep `suspicious_since` when the hash is unchanged, otherwise restart it;
     `last_suspicious_at` = now.
   - `confirm`: set `trusted`, `rebased_at` = `fetched_at`.
   - `trusted` from `suspicious`: set `trusted` and clear the hold fields.
   - `trusted` with no row: write nothing.
3. Hook at the top of `catalog_write.apply_catalog`, in the caller's transaction:
   - `hold` applies the result **as if stopped early**: upsert what came, append new keys after the highest order,
     no `missing_since`, no renumbering.
   - `confirm` and `trusted` apply normally.

   Then call `record`. The user-triggered refresh (CatalogService) passes through the same hook, so a collapse seen
   by a refresh is held too.

**Acceptance tests:**
- `test_catalog_trust.py`:
  - `test_small_loss_is_trusted`, for 4 of 100 lost or 5 of 20 lost, below the fraction;
  - `test_collapse_holds_and_never_marks_missing` (Review Focus 1);
  - `test_second_agreeing_check_too_soon_still_holds`;
  - `test_second_agreeing_check_confirms_and_sets_rebased_at`;
  - `test_different_lost_set_restarts_the_clock`;
  - `test_restore_after_hold_returns_to_trusted_without_changes`;
  - `test_disjoint_first_page_is_suspicious`;
  - `test_partial_page_sharing_a_key_is_trusted`;
  - `test_record_writes_nothing_when_unchanged` (sqlite trace).
- `test_catalog_trust_refresh.py`: through E26/refresh with `GrowingFakeAdapter.collapse` → units stay listed;
  after `restore` → trusted.

### P4-2 — Follows service and API (E60–E64, E69)

**Owns:** §3. **Consumes:** `follows_repo`, `watch_repo.ensure/set_baseline/set_next_check`, `runtime.get_*`,
`is_followable`, `check_state`, `catalog_read`, `settings_repo` (filter and hidden sources), `RecordingPublisher`.
**Skills & references:** TDD, systematic-debugging, verification, code review. LIB-FEATURE-034 (follow/subscribe a
series), UX-FB-008 (undo instead of confirm; corrected in P4-12, UX-FB-010 is the notification inbox), API-REST-006, DB-CONSTR-005, DB-TXN-005.

1. `follows/service.py`: `follow`, `unfollow`, `restore`, `list_for_profile`, `for_work` and `request_check`. Each
   write is one `transaction(conn)` followed by `publisher.publish(profile_id, Event("follows", …))` after the
   commit.
2. **E62 `follow`:**
   - The track must exist, and its work must be visible (filter + hidden sources), else 404.
   - `is_followable(registry.info(source))`, else 409.
   - `count_active < FOLLOW_MAX_PER_PROFILE`, else 422.
   - `download_new` requires `sink.download_allowed(source_id)`, else 422.
   - Then `watch_repo.ensure(track)`. When the stored catalogue is complete (`catalog_complete`), fresh
     (`catalog_fetched_at` within `CATALOG_STALE_AFTER_S`) and the track is not refreshing (`is_refreshing`), set
     `baseline_at` to now (corrected in P4-12 after review M2: "fetched once" was not enough) and `next_check_at` to now + interval + jitter.
     Otherwise leave the baseline NULL with `next_check_at` = now + `FOLLOW_FIRST_CHECK_DELAY_S`, so the first full
     check sets the baseline (P4-3) and nothing is released before it.
   - An update (already following) changes only `notify` and `download_new`.
3. **E63 / E64:** soft remove, and restore within `FOLLOW_UNDO_WINDOW_S` with the original `created_at`.
4. **E60 / E61:** read-only joins. `new_units` and `new_unit_ids` come from the profile's **unread** notifications,
   minus units the profile has opened (`progress` rows: read-only, so INV-22 holds). `check_state` comes from
   `track_watch` + `catalog_trust`, and `download_allowed` from the sink.
5. **E69:** follower only (404 otherwise). `scheduler.request_check(track_id)` returns the queued time, or `None`
   within `FOLLOW_MANUAL_CHECK_MIN_S` of the last check.

**Acceptance tests:**
- `test_service.py`:
  - follow with a complete catalogue sets the baseline; with no catalogue, the baseline is NULL and the check is
    due in 120 s;
  - follow is idempotent;
  - refused for an excluded source (409), over the cap (422), `download_new` when the sink does not allow it (422);
  - allowed with `RecordingReleaseSink(allowed=True)`;
  - `test_undo_after_check_keeps_created_at` (Review Focus 6);
  - restore after the window → 404.
- `test_follows_api.py`:
  - E60–E64/E69 happy paths;
  - another profile's follow → 404;
  - a member cannot see the owner's follows;
  - a work hidden by the filter → 404 on E62 and absent from E60;
  - hidden source → absent;
  - `follow` event published once per write;
  - E60/E61 issue no writes (trace, F-5).

### P4-3 — Release detection against a baseline

**Owns:** §3. **Consumes:** `watch_repo`, `catalog_trust.get_state`, `DetectResult`, `ReleaseBatch`.
**Skills & references:** TDD, systematic-debugging, verification, code review. LIB-MANGA-012 (new-chapter
detection), DB-TXN-001, DB-TXN-005 (BEGIN IMMEDIATE for read-modify-write), DB-CONSTR-002.

`detect(conn, track_id, *, now_iso)` runs inside the caller's `with transaction(conn):`, which is BEGIN IMMEDIATE.
It reads the watch row (none → `DetectResult(skipped)`) and `catalog_trust.get_state`.

1. **Suspicious:** release nothing, do not move the baseline → `state="suspicious"`.
2. **`baseline_at IS NULL`:** establish it (`set_baseline(now)`) and release nothing → `state="baselined"`. The
   first check never notifies.
3. **`trust.rebased_at > baseline_at`:** the confirmed rebase is absorbed. Move the baseline to now and release
   nothing → `state="absorbed"`.
4. **Otherwise:** the candidates are units of the track with `first_seen_at > baseline_at`, `missing_since IS
   NULL`, and not in `release_units`, in source order. If there are none → `state="none"`. Otherwise
   `watch_repo.insert_batch(track_id, unit_ids, now)` (which itself skips already-released units) →
   `state="released"`, with the batch. The baseline does **not** move on release: `release_units` is the memory, so
   a unit is released once even if it disappears and comes back.

Release is defined by "first seen after the baseline". It is not "the highest chapter number" (ROADMAP), so
re-numbered, half (12.5) or unnumbered extras are released correctly.

**Acceptance tests (`test_detect.py`):**
- `test_first_check_sets_baseline_and_releases_nothing`;
- `test_new_units_after_baseline_are_released_once` (a second detect → none);
- `test_units_seen_before_baseline_are_never_released`;
- `test_missing_units_are_not_released`;
- `test_suspicious_releases_nothing_and_keeps_baseline`;
- `test_confirmed_rebase_is_absorbed_silently` (Review Focus 2: `rekey` → hold → confirm → 0 releases);
- `test_lower_or_unnumbered_new_units_are_released` (not "highest number");
- `test_concurrent_detection_releases_once` (Review Focus 3: two connections and threads, one batch);
- `test_reappearing_unit_is_not_released_again`.

### P4-4 — Checker, scheduler, runtime

**Owns:** §3. **Consumes:** `catalog_write.apply_catalog` (with the P4-1 hook), `detect`, `notify_release`,
`ReleaseSink`, `EventPublisher`, `watch_repo.due/record_check`, `follows_repo.purge_removed`,
`watch_repo.drop_orphans`, the governor `Ticket`. Until P4-1/P4-3/P4-5 merge, tests inject `detect_fn` and `notify`.
**Skills & references:** TDD, systematic-debugging, verification, code review. API-ASYNC-001 (background work with
status), PERF-BACKEND-011, PERF-DB-014, API-PAGE-003/009 (bounded paging of a source list), DB-LIFE-003 (retention; corrected in P4-12, DB-LIFE-001 is soft delete, which fits `follows.removed_at`
sweep).

1. **`FollowChecker.check(track_id, *, full)`:**
   - Look up the track and its source.
   - A disabled source, a non-followable source, or a robots/capability error → `skipped`. The next check is
     scheduled at the normal interval.
   - Call `adapter.list_units(…, ticket=BACKGROUND, progress=…)`. On an incremental check of a source in
     `FOLLOW_FIRST_PAGE_ONLY_SOURCES`, the progress callback returns False after the first page. Every other source
     and every full check reads the complete list.
   - Then, in **one** BEGIN IMMEDIATE transaction: `apply_catalog` → `detect` → `watch_repo.record_check(result,
     …, full, now)`. When the result is `released`, `notify_release` runs next in its own transaction, per its
     docstring.
   - After the commits, publish the events and call `sink.on_releases(conn, [r for r in releases if r.download_new])`.
     The sink is called inside `try`/log and never fails the check.
   - **Errors:**
     - `rate_limited`, `unavailable` or a network error → `error`, `failures + 1`,
       `next_check_at = now + max(Retry-After, full-jitter(FOLLOW_RETRY_BASE_S · 2^(failures-1)) capped at
       FOLLOW_RETRY_MAX_S)`.
     - `not_found` → `error` with the normal interval.
   - When a user's refresh of the same track is running (`is_refreshing(track_id)`), reschedule 60 s later. Never
     run the two together.
2. **`FollowScheduler`:**
   - A daemon thread; the first tick after `FOLLOW_SCHEDULER_START_DELAY_S`, then every `FOLLOW_SCHEDULER_TICK_S`
     (or on `wake()`).
   - `run_due()` takes `due(now, FOLLOW_CHECK_BATCH)` and groups the tracks by source.
   - At most `FOLLOW_CHECK_PARALLEL_SOURCES` sources run at once. Within a source, checks run in sequence, with
     `FOLLOW_CHECK_SPACING_S` between them.
   - `full` = baseline NULL, or trust suspicious, or `last_full_at` older than `FOLLOW_FULL_CHECK_EVERY_S`.
   - After a check, `next_check_at` is:
     - `now + FOLLOW_CHECK_INTERVAL_S ± rng·FOLLOW_CHECK_JITTER_S` for `ok`, `new`, `skipped` or an absorbed rebase;
     - `now + FOLLOW_SUSPICIOUS_RECHECK_S` for `suspicious`;
     - backoff for `error`.
   - `request_check` (E69) sets `next_check_at = now` unless the last check was within `FOLLOW_MANUAL_CHECK_MIN_S`,
     then wakes the scheduler.
   - **Sweep** every `FOLLOW_SWEEP_INTERVAL_S`: `purge_removed(now - FOLLOW_UNDO_WINDOW_S)`, `drop_orphans()` and
     `notifications_service.prune(conn, now)` (P4-5).
   - `stop()` joins within 5 s. A short-lived test app never runs a check, because the start delay is ≥ 30 s.
3. **`runtime.py`:** pass `is_refreshing` from `app.state.catalog_service`, and the RNG.

**Acceptance tests:**
- `test_checker.py` (GrowingFakeAdapter, FakeClock):
  - `test_incremental_3asq_reads_first_page_only` (F-1);
  - `test_full_check_reads_every_page`;
  - `test_checks_use_background_tickets` (F-2);
  - `test_new_units_produce_one_batch_and_one_notify_call`;
  - `test_error_backs_off_with_retry_after`;
  - `test_robots_or_capability_is_skipped`;
  - `test_sink_gets_only_download_new_releases`;
  - `test_sink_failure_does_not_fail_check`;
  - `test_refreshing_track_is_rescheduled`.
- `test_scheduler.py`:
  - grouping by source;
  - at most two sources at once;
  - jitter within ± 1 h (seeded RNG);
  - suspicious → 2 h;
  - `request_check` throttle;
  - sweep purges expired unfollows and orphan watches;
  - `test_idle_tick_is_one_select` (F-6);
  - stop joins.
- `test_follow_checks.py` (integration, real DB): follow → grow 3 → `run_due` → one batch, one notification per
  follower.

### P4-5 — Notifications (fan-out, inbox, summary; E65–E67)

**Owns:** §3. **Consumes:** `notifications` table, `follows_repo.active_followers`, `ReleaseBatch`,
`ProfileRelease`, `settings_repo`, `catalog_read`, `EventPublisher`.
**Skills & references:** TDD, systematic-debugging, verification, code review. UX-FB-008, API-PAGE-003 (keyset
pagination), API-PAGE-009, DB-INDEX-002, DB-CONSTR-002 (unique dedupe key), DB-LIFE-003 (retention; corrected in P4-12), PERF-API-002.

1. **`notifications_repo.py`:** all SQL. Every statement filters by `profile_id`, except `prune`, which runs per
   profile.
   - `insert(... ON CONFLICT(profile_id, dedupe_key) DO NOTHING)`
   - `page(profile_id, before, limit)`, keyset on `(created_at, id)` descending
   - `mark_read_ids`, `mark_read_work`, `mark_read_all`
   - `unread_count`, `unread_by_work`
   - `prune(now)`: older than `NOTIFICATIONS_KEEP_DAYS`, beyond the newest `NOTIFICATIONS_KEEP_MAX` per profile
2. **`notify_release(conn, batch, *, publisher)`**, as its docstring says:
   - For each active follower: units = the batch units with `first_seen_at > follow.created_at`.
   - Skip the follower when the work is not visible (filter + hidden sources) or no units remain.
   - With `notify`, insert one notification: dedupe key `release:{batch.id}`, at most `NOTIFY_UNITS_MAX` unit ids,
     `unit_count` = all units.
   - Commit, then publish `notification` for each notified profile.
   - Return a `ProfileRelease` for every follower with units.
3. **Reads:**
   - E65 renders `units` from the first `NOTIFY_PREVIEW_UNITS` ids (number and title from `units`). The work must
     still be visible: invisible works are skipped, and `unread` counts only visible ones.
   - E67 (`unread`, `works[].new_units`) is a single grouped query with the visibility filter.
   - E66 does the read update and returns the new `unread`.
   - Invalid `before` → 422.

**Acceptance tests:**
- `tests/unit/notifications/test_service.py`:
  - `test_one_notification_per_profile_per_batch` (re-run → still one);
  - `test_units_before_follow_are_not_notified` (Review Focus 4);
  - `test_notify_false_gets_no_notification_but_is_returned`;
  - `test_filtered_profile_gets_nothing`;
  - `test_never_touches_reading_state` (INV-22: progress, reading_state and shelf rows unchanged);
  - `test_events_published_after_commit`.
- `test_repo.py`: keyset paging is stable with equal timestamps; prune keeps 500 / 90 days; profile scoping.
- `test_notifications_api.py`:
  - E65 pages;
  - E66 by ids, by work, all (exactly-one rule → 422);
  - another profile's id → not updated, `updated = 0`;
  - `test_filter_change_hides_existing_notifications` (Review Focus 5);
  - E67 counts;
  - `test_summary_is_fast` (F-3);
  - E65/E67 issue no writes (F-5).

### P4-6 — Event bus and SSE (E68)

**Owns:** §3. **Consumes:** `Event`, `EventPublisher`, `LiveEvent`, the `EVENTS_*` defaults, the session dependency.
**Skills & references:** TDD, systematic-debugging, verification, code review. API-EVENT-003 (SSE for one-way
server push), API-EVENT-009 (resumable streams / Last-Event-ID), PERF-BACKEND-011.

1. **`EventBus`:**
   - It keeps per-profile subscribers, each an `asyncio.Queue(EVENTS_QUEUE_MAX)` with its loop.
   - `publish(profile_id, event)` is callable from any thread. It assigns a monotonically increasing id, appends to
     a per-profile ring of `EVENTS_REPLAY_MAX`, and does `loop.call_soon_threadsafe(put_nowait)`. On `QueueFull` it
     drops that subscriber's queue contents and enqueues `resync`.
   - `subscribe(profile_id, last_event_id)` → an async iterator: the replay since `last_event_id` (or `resync` if it
     is older than the ring), then live events.
   - Limits: `EVENTS_MAX_PER_PROFILE` and `EVENTS_MAX_TOTAL`. Over a limit, the oldest stream of that profile is
     closed.
   - `close()` ends every stream.
2. **E68:**
   - `StreamingResponse(media_type="text/event-stream")` with `Cache-Control: no-store` and `X-Accel-Buffering: no`.
   - It writes `retry: EVENTS_RETRY_MS` first, then `id:`/`event:`/`data:` frames (data = `LiveEvent` JSON), and a
     `: hb` comment every `EVENTS_HEARTBEAT_S`.
   - It stops when the client disconnects, or when the session ends or switches profile (checked on each
     heartbeat).
   - It only reads: no DB write, not even session activity (F-5).
3. **`runtime.start`** then gets an `EventBus` (the stub fallback disappears).

**Acceptance tests:**
- `tests/unit/events/test_bus.py`:
  - `test_publish_reaches_only_that_profile`;
  - `test_replay_after_last_event_id`;
  - `test_too_old_last_event_id_gets_resync`;
  - `test_slow_subscriber_gets_resync_and_never_blocks_publish` (Review Focus 7);
  - `test_publish_from_another_thread`;
  - `test_publish_cost_is_constant` (F-4);
  - limits;
  - `close` ends streams.
- `test_events_api.py`: no session → 401; frames and `retry:`; a member never receives the owner's events;
  heartbeat (patched interval); no DB writes.

### P4-7 — Frontend: live events and the Updates destination

**Owns:** §3. **Consumes:** E68 (`LiveEvent`), `keys.follows`, `keys.notifications`, `useFollowSummary`. **Read
DESIGN.md in full first.** **Skills & references:** TDD, systematic-debugging, verification, code review.
API-EVENT-003, UX-NAV-006 (expose the top 3–5 destinations; five is its upper bound. It is not a badge pattern: the badge follows
DESIGN.md §13 `Badge`), UX-ERROR-001; DESIGN.md §2/§14 review.

1. **`src/api/events.ts`:** `connectEvents(onEvent)` uses `EventSource('/api/events')`.
   - Each `LiveEventType` invalidates the keys listed under §4.3 (`follow`/`units`/`notification`/`resync` →
     `keys.follows.all`; `notification`/`notifications_read`/`resync` → `keys.notifications.all`).
   - One stream per browser, not per tab (decided in the fix round, ratified in P4-12): the tab holding a Web Lock
     opens the `EventSource` and relays each event to the other tabs over a `BroadcastChannel`.
   - It closes on profile switch and logout.
   - It relies on the browser's own reconnect, with the server's `retry:`. A permanent error falls back silently to
     the normal staleTime refetch: no error UI.
2. **`LiveEvents.tsx`** is mounted once in the Shell.
3. **The Shell gets a fifth destination, "التحديثات / Updates"** (`/updates`, Lucide `Bell`), with the unread count
   from `useFollowSummary` as a small count badge. The badge component comes from DESIGN.md §13, or the lead is
   asked first. It is hidden at 0, shows "99+" above 99, and its accessible name includes the count.
4. **Strings:** `shell.nav.updates` and `shell.nav.updates.count.*` (plural).

**Acceptance tests:**
- `events.test.ts`: a fake EventSource; each event type invalidates the right keys; it closes on switch.
- `Shell.test.tsx`: five destinations; the badge shows 3 from E67 and hides at 0; its accessible name has the count;
  RTL.

### P4-8 — Frontend: the Updates inbox

**Owns:** §3. **Consumes:** E65, E66, `keys.notifications`, `Cover`, `EmptyState`, `ErrorState`, `Skeleton`,
`Button`. **Read DESIGN.md in full first.** **Skills & references:** TDD, verification, code review. UX-FB-008,
UX-ERROR-001, API-PAGE-003 (load more by cursor); DESIGN.md §2/§14.

1. `UpdatesScreen`:
   - A list newest first, grouped by day ("اليوم / Today", "أمس / Yesterday", then the date).
   - Each row shows the cover, the work title, "{n} new chapters" (plural) and the first chapter numbers
     (`<bdi>`). Unread rows carry a dot and bold text. Tapping a row opens the work page.
   - "Mark all as read" (E66 `all`), shown when `unread > 0`.
   - "More" loads the next page by `next_before`.
   - A header link to "Following" (`/following`).
2. Empty state: "لا تحديثات بعد. تابع عملًا لتعرف بفصوله الجديدة." / "No updates yet. Follow a work to hear about
   its new chapters." Error → `ErrorState` with retry.

**Acceptance tests (`UpdatesScreen.test.tsx`):** renders E65 rows with plural text; "mark all" posts `{all:
true}` and the unread dot disappears; "More" requests `before=`; empty and error states; tapping a row navigates to
the work; Arabic/RTL snapshot of a row.

### P4-9 — Frontend: the Following list

**Owns:** §3. **Consumes:** E60, E62, E63, E64, E69, toast action. **Read DESIGN.md in full first.**
**Skills & references:** TDD, verification, code review. LIB-FEATURE-034, UX-FB-008 (undo; corrected in P4-12); DESIGN.md §2/§14.

1. `FollowingScreen`: the E60 list. Each row shows the cover, the title, the source · language (`<bdi>`), and the
   check state as one quiet line:
   - "آخر فحص قبل ٣ ساعات / Checked 3 h ago" (relative time with Western digits);
   - "بانتظار الفحص الأول / Waiting for the first check";
   - "القائمة تبدو ناقصة — نتحقق / The chapter list looks incomplete — re-checking";
   - "تعذّر الفحص / Couldn't check".
2. Per-row menu:
   - notifications on/off (E62 `notify`);
   - "check now" (E69; `queued: false` → "Checked recently");
   - Unfollow (E63) → toast "No longer following · Undo" (E64).
3. Empty state links to Search.

**Acceptance tests:** rows and states from E60; toggling notify PUTs `{notify: false, download_new: <unchanged>}`;
unfollow then Undo calls E63 then E64 and the row returns; "check now" throttled text; empty state.

### P4-10 — Frontend: the follow panel on the work page

**Owns:** §3. **Consumes:** E61, E62, E63, E64, E66 `{work_id}` (O-26), toast action, `useNewUnits`. **Read DESIGN.md in
full first.** **Skills & references:** TDD, verification, code review. LIB-FEATURE-034, LIB-MANGA-012 (marking new
chapters), UX-FB-008 (undo); DESIGN.md §2/§14.

1. **`FollowPanel workId`** (E61):
   - For each followable track (source · language), a "متابعة / Follow" button (secondary). When following, it
     becomes "تتابعه / Following" with a menu: notifications on/off, "Download new chapters" (shown **only** when
     `download_allowed`; INV-9: default off, explicit switch), and Unfollow (toast with Undo).
   - Nothing renders when no track is followable (O-22).
   - New chapters (`new_unit_ids`) are listed in the main column above the chapter list (`NewChapters`; moved out of
     the header column in the fix round, ratified in P4-12) as "{n} new chapters" with links to the readers.
   - On mount, when the work has unread notifications, call E66 `{work_id}` once (O-26) and invalidate
     `keys.follows.summary`.
2. **`WorkScreen.tsx`:** an import, `<FollowPanel workId={workId} />` under the header actions and `<NewChapters
   workId={workId} />` in the main column (three lines after the fix round).

**Acceptance tests:**
- follow PUTs `{notify: true, download_new: false}`;
- the download switch is hidden when `download_allowed` is false and shown and PUT when true;
- unfollow → Undo;
- non-followable → renders nothing;
- E66 `{work_id}` is called once on mount only when there are unread notifications;
- Arabic labels.

### P4-11 — Frontend: new-chapter badges

**Owns:** §3. **Consumes:** `useNewUnits`, the `follows.badge.new.*` keys. **Read DESIGN.md in full first.**
**Skills & references:** TDD, verification, code review. UX-NAV-006, LIB-MANGA-012; DESIGN.md §2/§14 (one accent;
no glow or gradient).

1. **`NewBadge {count}`:** a small text badge ("{n} new" plural), using the accent token only, with a localized
   accessible name.
2. **`WorkTile`** gets an optional `newUnits` prop that renders the badge on the cover corner (logical `end`).
   `ShelfScreen` and `HomeScreen` (Continue reading, shelf rows) pass `useNewUnits(work_id)`.
3. **One E67 request per screen.** The hook shares the query; the screen test asserts it.

**Acceptance tests:** a badge on a tile with 3 new; none at 0; one E67 call for a shelf of 20; RTL position via
logical classes; `HomeScreen.test.tsx` and `ShelfScreen.test.tsx` still pass thanks to the ambient E67 route.

### P4-12 — Integration, phase-3 wiring, exit (lead; after P4-1…P4-11 merge and after phase 3 is in `main`)

1. **Merge `main` (with phase 3) into `phase-4`** (done as a merge, not a rebase: the branch was pushed):
   - resolve the append conflicts listed in §3.1;
   - check that migrations 0004 and 0005 both apply, and that `LATEST`/`schema_version` = 5;
   - delete any dev database already at v5 from before the rebase (0004 would otherwise be skipped).
2. **`follows/download_sink.py` `DownloadReleaseSink(db_path, registry, local_index, engine, caches)`:**
   - `download_allowed(source_id)` = `household_repo.source_download_allowed(get_files_settings(conn), source_id)`
     and the source is not in `DOWNLOADS_NEVER`.
   - `on_releases(conn, releases)`: for each release and each unit, if `eligibility.check(conn, registry,
     local_index, settings, r.profile_id, unit_id, caches=caches) == "ok"`, call `jobs_repo.insert_download(conn,
     unit_id, r.profile_id)`. Each insert is its own transaction. Then call `engine.wake()` once.
   - It never raises: it logs and counts.
   - `runtime.start`: `app.state.release_sink = DownloadReleaseSink(...)` when `app.state.download_engine` exists
     (one line; the sink import is the second).
3. **Exit tests** in `tests/integration/test_phase4_exit.py` (GrowingFakeAdapter, real app, scheduler driven by
   `run_due` + FakeClock):
   - `test_adding_chapters_notifies_each_follower_exactly_once` (two profiles follow, one does not; grow 3; two
     runs → exactly one notification each, none for the third; E67 counts);
   - `test_collapsing_catalogue_is_suspicious_and_silent` (collapse → `check_state` `suspicious`, no notification,
     units still listed; restore → `ok`, still none);
   - `test_unfollow_undo_restores_the_follow` (E63 → E64 inside the window; after the window → 404 and the sweep
     purges);
   - `test_download_new_queues_jobs_only_when_opted_in` (INV-9, with the phase-3 engine faked at `wake`);
   - `test_a_local_work_is_not_followable_and_deletes_cleanly` (backend review L12).
4. **Docs:**
   - ARCHITECTURE: §3 modules, §5 tables, §6 E60–E69, §7.2 BACKGROUND checks, §10 INV-1/9/22 mapped to tests, §15
     O-21…O-26.
   - DESIGN.md §7: an "Updates" and a "Following" layout entry, inserted after the Shelf paragraph (phase 3 adds its
     entries at the end of §7).
   - ROADMAP: tick phase 4.
   - Design review screenshots under `docs/design-review/phase-4/` (390×844 and 1440×900, Arabic/light and
     English/dark: Updates, Following, the work page with the panel, the shelf with badges).

---

## 7. Notes for phase 5 (parallel)

- Phase 5 uses **E70+**, **O-27+**, migration **0006**.
- It should avoid `catalog_write.py`, `Shell.tsx`, `WorkTile.tsx`, `ShelfScreen.tsx` and `HomeScreen.tsx`, or
  limit itself to append-only edits there, because P4-1/P4-7/P4-11 own them in this phase.

## 8. Exit criteria (ROADMAP phase 4)

1. **Per-profile follows (work + language + track)** with notify and download opt-in. Excluded book sources are not
   followable (O-22) → P4-2, P4-10.
2. **Scheduled checks** every ~12 h with jitter, at BACKGROUND priority, grouped by source; 3asq incremental checks
   read only the first page → P4-4 (F-1, F-2).
3. **Trusted vs suspicious catalogue** (≥ 50 % and ≥ 5 lost → two agreeing complete checks, INV-1) → P4-1, P4-12
   `test_collapsing_catalogue_is_suspicious_and_silent`.
4. **Release detection against a baseline, not "highest number"** → P4-3.
5. **Per-profile notifications with dedupe keys; INV-22** → P4-5, P4-12
   `test_adding_chapters_notifies_each_follower_exactly_once`.
6. **"New chapters" badges and the Updates inbox; SSE `/api/events` for live updates** → P4-6, P4-7, P4-8, P4-11.
7. **"Download new releases" only as an explicit per-follow opt-in, default off (INV-9)** → P4-2 (422 when the source policy forbids it),
   P4-12 `test_download_new_queues_jobs_only_when_opted_in`.
8. **Unfollow undo works** → P4-2, P4-9, P4-12 `test_unfollow_undo_restores_the_follow`.
9. **Every command set green on `phase-4`; design review (DESIGN.md §14) signed off; no new write on a read path**
   (F-5).
