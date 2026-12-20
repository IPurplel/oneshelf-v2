# Phase 5 — Implementation plan (Organise)

> **For agentic workers:** every package follows CLAUDE.md "How agents work here". Invoke each skill explicitly
> with the Skill tool. Use the reference library through `REFERENCE_INDEX.md` and grep. Implement package by
> package with `superpowers:subagent-driven-development` (one Sonnet worker per package, lead review per PR) or
> `superpowers:executing-plans`. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** each profile organises its own library: ordered collections (a work may sit in many), tags, one
private note per work, bookmarks and highlights in EPUB text and on page images, reading history with simple
stats, its own corrections to a work's title, type and direction that a source refresh never overwrites (INV-4),
and smart shelves saved as filters. Clearing history deletes nothing else (INV-23).

**Architecture:** unchanged from phases 1–2 (ARCHITECTURE §2, §4, §5, §8). Everything new is **per-profile data**
in new tables (migration `0006_organise.sql`), behind thin routers, services and `*_repo.py` modules. Nothing new
touches a source or the network. The reader hot path stays free of database writes: bookmarks and highlights are
explicit user actions (one INSERT each, with a client operation id); reading history is **recorded in memory**
from the progress writes that already happen and is flushed in the background (§4.5). Corrections are read from
a per-process memo, so a memo hit costs no query (§4.4).

**Tech stack:** as phase 2 (Python 3.13, FastAPI, Pydantic 2, stdlib `sqlite3`; React 19, TanStack Query,
Tailwind 4). **No new dependency** on either side (no drag-and-drop library; reordering uses buttons).

**Spec:** `docs/ROADMAP.md` "Phase 5", `docs/ARCHITECTURE.md` (§4.5 filter, §5.4 scoping, §8.5 progress, §10
INV-4/INV-23, P-1/P-7/P-9), `docs/DESIGN.md` (all of it for frontend work), `CLAUDE.md`, this plan.
`docs/plan/phase-1.md` stays the reference for every contract this plan does not change.

Revision 1, 2026-12-20 (lead). P5-0 is done on branch `phase-5` (commits listed in §4.8).

---

## 0. How the work runs

```
P5-0 lead: contracts, seams, stubs (done) ── on branch phase-5
        │
        ├── P5-1 BE collections (E80–E84) ──────────────┐
        ├── P5-2 BE tags + notes (E85–E88) ─────────────┤
        ├── P5-3 BE bookmarks + highlights (E89–E92) ───┤
        ├── P5-4 BE history recorder, API, stats ───────┤  parallel, one branch + worktree each;
        ├── P5-5 BE corrections + overlay (E96, INV-4) ─┤  frontend packages code against the types
        ├── P5-6 BE smart shelves (E97–E99) ────────────┤  and mock the API (src/test/mockApi.ts)
        ├── P5-7 FE collections screens ────────────────┤
        ├── P5-8 FE work organise panel, note, editor ──┤
        ├── P5-9 FE reader bookmarks + highlights ──────┤
        ├── P5-10 FE smart shelves ─────────────────────┤
        └── P5-11 FE history + stats ───────────────────┘
                         │ all merged
                         ▼
        P5-12 integration: guard suites, exit tests, design review, docs (sequential)
```

- **Base branch is `phase-5`** (cut from `main` @ 2149bbb). Package branches `p5-<n>-<slug>` (e.g.
  `p5-1-collections`) start from `phase-5` and PR into `phase-5`.
- **Merge order of the phases is 3 → 4 → 5.** Phase 3 adds `0004_files.sql`, phase 4 `0005_follows.sql`; this
  phase adds `0006_organise.sql`, which depends on neither (it names only phase-1 tables and its own).
  `migrate.py` applies versions in order and accepts the gap, **but a database must never run phase 5 before 3
  and 4 are merged**: a database at version 6 would never apply 0004/0005. `phase-5` is rebased on `main` after
  phases 3 and 4 merge, before P5-12 starts.
- Workers: Sonnet (medium). Lead: Opus (high). The lead owns the contracts, reviews every PR against this plan,
  ARCHITECTURE, DESIGN and CLAUDE.md, and takes the decisions in §2 to the owner.
- **Skills (mandatory; say so in the PR):** `superpowers:test-driven-development` before any implementation code;
  `superpowers:systematic-debugging` on any unexpected failure; `superpowers:verification-before-completion`
  before saying done (paste the CLAUDE.md command output); `superpowers:requesting-code-review` when complete.
- **References:** each package names its starting IDs (all verified present in `/home/user/refs` on 2026-12-20).
  No library has an ID for EPUB text-anchor re-attachment beyond LIB-RESEARCH-016 (Hypothesis); do not invent one.
- Merge order inside the phase: P5-0 → P5-1…P5-6 (any order) → P5-7…P5-11 (any order) → P5-12. File ownership
  (§3) makes conflicts impossible inside the phase, except `api/progress.py` (§4.8) which only P5-5 touches.
- **Contract files are read-only for P5-1…P5-11:** the CLAUDE.md list, plus everything P5-0 created or changed
  (§3 first row). The **stubs** listed there are handed over: the named package replaces the stub body and keeps
  its signature. Wrong contract → stop and report to the lead; never work around it.
- **Definition of done per package:** acceptance tests exist and pass; CLAUDE.md commands pass for the side
  touched (output pasted); no file outside the package's ownership changed; new UI strings in `en` and `ar`;
  frontend PRs carry the DESIGN §14 screenshots; the PR has **References** and **Skills** sections.

### 0.1 Global constraints (every package)

- **P-1:** per-profile data of another profile answers **404 `NOT_FOUND`**, never 403, never an empty 200 that
  leaks existence. Every per-profile SQL statement filters by `profile_id` (checked by
  `tests/unit/test_profile_scoping_phase5.py`, which scans every `*repo*.py` / `catalog_*.py`).
- **P-9 / O-8:** every list and entry point applies the profile's content filter **and** its hidden sources,
  through `organise.visibility` (§4.4). A work the profile may not see is absent from lists and 404 by id; it is
  **hidden, never deleted** (loosening the filter brings it back with its collections, tags and notes intact).
- **P-7:** no database write on any read path. GET endpoints and `POST /api/smart-shelves/preview` write nothing.
  History is noted in memory (`HistorySink.note`) and flushed in the background; history reads merge
  `HistorySink.snapshot` instead of flushing.
- **Operation ids:** every create (collection, tag, bookmark, highlight, smart shelf) carries `op_id`
  (8–64 of `[A-Za-z0-9_-]`, unique per profile). The first create answers **201**; a replay with the same op_id
  answers **200 with the row made the first time** and never creates a second one, whatever the replayed body
  says (API-REL-001). Clients generate op_ids with `crypto.randomUUID()` once per user action and reuse them on
  retry.
- **Names:** collection, tag and smart-shelf names are NFC, trimmed, compared by `core.text.normalize_key`
  (NFKC, casefold, Arabic folding) per profile; a clash answers **409 `NAME_TAKEN`**. Renaming to a different
  spelling of the same key is allowed.
- **Caps** (all in `settings/defaults.py`, §4.1): reaching one answers **409 `LIMIT_REACHED`**; nothing is
  silently dropped.
- **Errors:** the three new codes are `EDIT_CONFLICT` (stale note revision or a reorder that does not match the
  current set), `NAME_TAKEN`, `LIMIT_REACHED`. The frontend maps them through `errorText` (strings exist).
- SQL only in `*repo*.py` / `catalog_*.py`, parameterised; routers thin; services hold the logic; defaults only
  in `defaults.py`. New per-profile tables are only the ten in `0006_organise.sql`.
- UI: DESIGN.md is binding. Components only from §13 plus the two this phase adds (`Chip`, `Field`); tokens only
  from `tokens.css` (one new reading token, §4.6). No drag-and-drop: order changes use "Move earlier / Move later"
  buttons (keyboard and screen-reader friendly; DESIGN §12).

### 0.2 Review focus (failure modes no single happy-path test covers; each has a named test)

1. **Two profiles, one work** (the exit criterion): Alice and Bob put the same work in differently named
   collections, tag it differently, write different notes, bookmark different pages and correct its title
   differently; each sees only their own → P5-12 `test_two_profiles_organise_the_same_work_independently`.
2. **Another profile's id** on every phase-5 endpoint (GET, PUT, PATCH, DELETE, item routes) answers 404 and
   changes nothing → P5-12 `test_every_phase5_endpoint_answers_404_for_another_profiles_ids` (table-driven over
   the routers), plus each backend package's own `test_*_of_another_profile_is_404`.
3. **Clearing history while a flush is in flight** must leave no row behind, and must not touch progress,
   shelf, notes, annotations, collections, tags, corrections or smart shelves → P5-4
   `test_clear_during_flush_leaves_nothing`, P5-12 `test_clearing_history_deletes_nothing_else` (INV-23).
4. **A source refresh renames the work** after the profile corrected its title: the correction still wins
   everywhere the work is shown (work page, shelf, shelf filter and sort, continue row, reader, collections,
   smart shelves, history); deleting the correction shows the refreshed source title → P5-5
   `test_refresh_never_overwrites_a_correction` (INV-4).
5. **A collection holds a work the profile may no longer see** (filter tightened or source hidden): the work is
   absent from the detail, `hidden_count` counts it, reordering the visible members keeps its slot, and
   loosening the filter brings it back in place → P5-1 `test_reorder_keeps_hidden_members_in_their_slots`.
6. **A replayed create** after a lost response (same op_id) returns the first row and makes no second →
   P5-1/P5-2/P5-3/P5-6 `test_create_replay_returns_the_first_row`.
7. **History must not write on the request path:** 500 progress PUTs produce zero `reading_history` writes until
   the flush, and one transaction at the flush → P5-4 `test_notes_do_not_write_until_flush`.
8. **Highlight on a re-sanitized EPUB chapter:** when `sanitizer_version` changed, the client re-anchors by quote
   (`exact` + `prefix`/`suffix`) or shows the highlight as "could not place" in the list, never on the wrong
   text → P5-9 `reanchors by quote when offsets no longer match` and `lists an unplaceable highlight`.

---

## 1. Scope and what waits

In (ROADMAP "Phase 5", all per profile):

| ROADMAP item | Where |
|---|---|
| collections (multi-membership, ordered) | E80–E84 (P5-1), screens (P5-7), add-to-collection sheet on the work page (P5-8) |
| tags | E85–E87 (P5-2), tag chips on the work page (P5-8), tag filters in smart shelves (P5-6/P5-10) |
| private notes per work | E88 (P5-2), note screen (P5-8) |
| bookmarks and highlights (EPUB + pages) with operation ids | E89–E92 (P5-3), reader (P5-9) |
| reading history and simple stats | recorder + E93–E95 (P5-4), history screen (P5-11) |
| user corrections (title, type, direction) that survive refresh (INV-4) | E96 + overlay (P5-5), editor sheet (P5-8) |
| smart shelves as saved filters | E97–E99 (P5-6), screens (P5-10) |

LATER (not this phase; recorded so nobody builds them): highlight colours (O-30), Markdown in notes (O-31),
export/import of organise data (phase 7, INV-20), sharing a collection with another profile, notes on units,
per-unit history graphs, drag-and-drop reordering, full-text search inside notes and highlights.

---

## 2. Owner decisions (provisional until the owner answers; the lead builds with these defaults)

| # | Question | Provisional answer (built now) |
|---|---|---|
| **O-28** | Are **corrections** per profile or household-wide? | **Per profile.** Alice renaming a work never changes it for Bob. Stored in `work_corrections` (own table, so a refresh cannot overwrite it, INV-4). The owner gets no special power over others' corrections. |
| **O-29** | **Reading history**: on by default? retention? | **On** for every profile (`HISTORY_ENABLED_DEFAULT`), each profile can pause it (E95) and clear all of it, one work, or one entry (E93). Kept until cleared (no automatic expiry). Recorded on the server from progress writes; no extra client requests. |
| **O-30** | **Highlight colours**? | **One highlight style**, no colour choice (DESIGN one-accent rule): a solid paper-toned marker (`--color-reading-highlight`) plus an underline in `--color-reading-muted`, so it is never colour alone. A highlight may carry a short note. |
| **O-31** | **Notes**: how many, what format? | **One private note per work**, plain text up to 20 000 characters, shown with line breaks kept; no Markdown. Saved with revision CAS so two devices never silently overwrite each other (409 `EDIT_CONFLICT`). |
| **O-32** | What do **smart shelves** search? | **The profile's own library only**: works on its shelf, in its collections, tagged, with progress, a note or an annotation. Not the source catalogues. Filters: on shelf, state, favourite, tags (all/any/none), collections, sources, content types, has note, has annotations, title text; sorts recent/title/added/progress. |
| **O-33** | Does adding to a **collection** put the work on the shelf? | **No** (INV-10 spirit: independent actions). A collection item shows "Add to shelf" when the work is not on it. Removing from the shelf leaves collections alone, and the reverse. |

---

## 3. File ownership

Backend paths are under `backend/`, frontend under `frontend/`. "Stub → Pn" means P5-0 made the file and package
Pn replaces its body (keeping names and signatures).

| Package | Owns (creates or edits; nobody else touches these in phase 5) |
|---|---|
| **P5-0 (lead, done)** | `oneshelf/db/migrations/0006_organise.sql`; `settings/defaults.py` (phase-5 block); `api/schemas.py` (error codes, phase-5 block, `BookManifest.sanitizer_version`); `api/deps.py` (`get_history`, `get_corrections`); `app.py` (phase-5 routers, `_start_history`, state); `api/progress.py` (history note after E36/E37 commits); `organise/{__init__,visibility,corrections,corrections_repo}.py`; `history/{__init__,types}.py`; stubs `history/recorder.py` → P5-4, `api/{collections,tags,notes,annotations,history,corrections,smart_shelves}.py` → P5-1/2/2/3/4/5/6; `tests/fakes/history.py`; `tests/unit/db/test_migration_0006.py` (+ `drop_organise` used by `test_migrate.py`, `test_migration_0003.py`); `tests/unit/organise/{test_phase5_schemas,test_visibility,test_corrections_contract}.py`; `tests/unit/history/test_history_types.py`; `tests/unit/test_profile_scoping_phase5.py`; `tests/integration/test_phase5_wiring.py`; `tests/integration/organise/{conftest,test_fixtures}.py`; `tests/integration/test_system_api.py` (health reads the newest migration). Frontend: `src/api/{types,keys}.ts` (+ `keys.test.ts`); `src/i18n/strings/errors.ts` (3 codes); `src/i18n/strings/index.ts`; skeletons `src/i18n/strings/{collections,organise,annotations,smart,history}.ts` → P5-7/8/9/10/11; `src/components/{Chip,Field}.tsx` (+ tests); `src/styles/{tokens.css,tokens.test.ts}` (highlight token); `src/app/routes.tsx` (+ `routes.phase5.test.tsx`); `src/app/dev/DesignPage.tsx` (organise section); `src/features/organise/ShelfSectionNav.tsx` (+ test, final); `src/features/shelf/ShelfScreen.tsx` (one import + `<ShelfSectionNav />`); `src/features/work/WorkScreen.tsx` (one import + `<WorkOrganiseSlot />`); `src/features/reader/readerFixtures.ts` (`sanitizer_version`); stubs `src/features/organise/{WorkOrganiseSlot,NoteScreen}.tsx` → P5-8, `src/features/collections/{CollectionsScreen,CollectionScreen}.tsx` → P5-7, `src/features/smart/{SmartShelvesSection,SmartShelfScreen}.tsx` → P5-10, `src/features/history/HistoryScreen.tsx` → P5-11, `src/features/annotations/WorkAnnotationsScreen.tsx` → P5-9; `docs/plan/phase-5.md`; `docs/DESIGN.md` §4.2/§7/§13 phase-5 entries; `docs/ARCHITECTURE.md` phase-5 entries |
| P5-1 | `oneshelf/organise/{collections_repo,collections}.py`; `api/collections.py`; `tests/unit/organise/test_collections*.py`; `tests/integration/organise/test_collections_api.py` |
| P5-2 | `oneshelf/organise/{tags_repo,tags,notes_repo,notes}.py`; `api/{tags,notes}.py`; `tests/unit/organise/test_{tags,notes}*.py`; `tests/integration/organise/test_{tags,notes}_api.py` |
| P5-3 | `oneshelf/organise/{annotations_repo,annotations}.py`; `api/annotations.py`; `tests/unit/organise/test_annotations*.py`; `tests/integration/organise/test_annotations_api.py` |
| P5-4 | `oneshelf/history/{recorder,history_repo,service,stats}.py`; `api/history.py`; `tests/unit/history/test_{recorder,stats,history_repo}*.py`; `tests/integration/organise/test_history_api.py` |
| P5-5 | `oneshelf/organise/corrections_service.py`; `api/corrections.py`; overlay hunks in `api/works.py` (E23), `api/shelf.py` + `library/shelf_repo.py` (E13 filter/sort on the corrected title), `api/progress.py` (E39 continue only), `api/reader.py` (E29 context only); `tests/unit/organise/test_corrections_service.py`; `tests/integration/organise/test_corrections_api.py`, `test_corrections_overlay.py` |
| P5-6 | `oneshelf/organise/{smart_repo,smart}.py`; `api/smart_shelves.py`; `tests/unit/organise/test_smart*.py`; `tests/integration/organise/test_smart_shelves_api.py` |
| P5-7 | `src/features/collections/**` (incl. the two stubs); `src/i18n/strings/collections.ts`; `docs/design-review/phase-5/collections-*` |
| P5-8 | `src/features/organise/**` **except** `ShelfSectionNav.tsx` (+ its test); `src/i18n/strings/organise.ts` (keep the `shelfNav.*` keys as they are); `docs/design-review/phase-5/{work,note}-*` |
| P5-9 | `src/features/annotations/**`; `src/features/reader/{ReaderChrome,EpubReader,PagesReader,PageImage,PagedView,StripView,ReaderRoute,ReaderFrame,reader.css}.tsx/.css` (`PagesReader.tsx` ratified by the lead, review L2) and their tests; `src/i18n/strings/annotations.ts`; `docs/design-review/phase-5/reader-*` |
| P5-10 | `src/features/smart/**`; `src/i18n/strings/smart.ts`; `docs/design-review/phase-5/smart-*` |
| P5-11 | `src/features/history/**`; `src/i18n/strings/history.ts`; `docs/design-review/phase-5/history-*` |
| P5-12 | `tests/integration/organise/test_{guard_404,exit,inv23}.py` and their helper `seed.py`; `tests/unit/db/migration_versions.py` (newest migration on disk, so 0005 needs no test edit); `src/test/mockApi.ts` (phase-5 ambient routes, if any screen needs them); `docs/design-review/phase-5/README.md`; `docs/ARCHITECTURE.md` (§6 rows, §10 status); `docs/DESIGN.md` (fixes found in review); conflict resolution when rebasing on phases 3 and 4 |


**Ratified at P5-12 (2026-12-20).** The ownership above held through P5-1…P5-11 and the fix round (F5B-1…3,
F5F-1…4), with these lead-approved exceptions: P5-9 also edited `PagesReader.tsx` (L2); F5F-3 took
`ShelfSectionNav.tsx` (+ test) from P5-0 for S15; F5B-1/2/3 changed the P5-0 contract files named in the backend
review's fix-round table. P5-12, as the integrator of the phase-3 merge, also edited: `api/downloads.py` (E46 titles
through the viewer's correction, review LATER 11), `tests/unit/test_profile_scoping.py` (the phase-3 table scan
counts the phase-5 scan), `tests/unit/db/test_migrat{e,ion_0003,ion_0004,ion_0006}.py` (newest migration instead of a
fixed number) and `tests/integration/organise/test_corrections_overlay.py` (downloads in the refresh test).
Lead decisions taken in review: tags are «الوسوم»; on phones the work page's Organise section collapses to one
summary row (L1); a smart-shelf `tags_*`/`collections_any` filter whose ids are all gone matches nothing (backend
LATER 1); tag rename/delete UI is deferred (L3).

---

## 4. Contract changes (P5-0, done)

### 4.1 `settings/defaults.py` (phase-5 block; every figure is a cap)

`COLLECTIONS_MAX 200` · `COLLECTION_ITEMS_MAX 2000` · `COLLECTION_NAME_MAX_CHARS 60` ·
`COLLECTION_DESCRIPTION_MAX_CHARS 500` · `COLLECTION_COVER_IDS 4` · `TAGS_MAX 500` · `TAGS_PER_WORK_MAX 20` ·
`TAG_NAME_MAX_CHARS 40` · `NOTE_MAX_CHARS 20_000` · `OP_ID_MIN_CHARS 8` · `OP_ID_MAX_CHARS 64` ·
`BOOKMARKS_PER_UNIT_MAX 200` · `BOOKMARK_LABEL_MAX_CHARS 120` · `HIGHLIGHTS_PER_UNIT_MAX 500` ·
`HIGHLIGHT_QUOTE_MAX_CHARS 2000` · `HIGHLIGHT_CONTEXT_MAX_CHARS 64` · `HIGHLIGHT_NOTE_MAX_CHARS 2000` ·
`CORRECTION_TITLE_MAX_CHARS 300` · `SMART_SHELVES_MAX 50` · `SMART_SHELF_NAME_MAX_CHARS 60` ·
`SMART_QUERY_MAX_IDS 20` · `SMART_QUERY_TEXT_MAX_CHARS 100` · `SMART_SHELF_ITEMS_MAX 500` ·
`HISTORY_ENABLED_DEFAULT True` · `HISTORY_FLUSH_INTERVAL_S 60` · `HISTORY_SESSION_GAP_S 900` ·
`HISTORY_ACTIVE_GAP_CAP_S 180` · `HISTORY_OPEN_SESSIONS_MAX 1000` · `HISTORY_PAGE_DEFAULT 50` ·
`HISTORY_PAGE_MAX 100` · `STATS_RANGES ("7d","30d","365d","all")` · `STATS_TOP_WORKS 5`.

### 4.2 Migration `0006_organise.sql`

Ten tables, all `STRICT, WITHOUT ROWID`, `profile_id` first in the primary key with `ON DELETE CASCADE`
(ARCHITECTURE §5.4, DB-CONSTR-005): `collections` (position, name_key unique, op_id unique), `collection_items`
(composite FK `(profile_id, collection_id)` so an item can never point at another profile's collection, position),
`tags` (name_key unique, op_id unique when set — NULL for tags created by naming them on a work), `work_tags`
(composite FK), `work_notes` (one row per work, `revision ≥ 1`, an empty note is no row), `bookmarks` and
`highlights` (op_id unique, denormalised `work_id`, `sort_key` 0–1 = position in the unit, JSON locator/anchor
checked with `json_valid`, highlight `quote` = the EPUB text), `reading_history` (one row per session, `active_s`,
`fraction_start/end`, `completed`, `ended_at ≥ started_at`), `work_corrections` (at least one field, `content_type`
never `unknown`, `title_key` set exactly when `title` is), `smart_shelves` (`query_json` is the definition, never a
result). Indexes cover every FK and every order/recency read. References to shared tables are `profiles`, `works`,
`units` only. Deleting a collection or tag removes its links only; deleting a profile removes only its rows.

### 4.3 HTTP contract (`api/schemas.py` phase-5 block, mirrored in `types.ts`)

All routes need a selected profile (`current_profile`); none takes a `profile_id`. "404" = the id is unknown,
belongs to another profile, or names a work/unit the profile may not see (§0.1).

| E | Method & path | Body → answer | Rules |
|---|---|---|---|
| E80 | `GET /api/collections[?work_id=]` · `POST /api/collections` | → `CollectionList` · `CollectionCreate` → 201/200 `CollectionSummary` | list in the profile's order; `item_count` and `cover_ids` count visible members only; with `work_id` each summary has `has_work` (404 if the work is not visible); create appends at the end; NAME_TAKEN; LIMIT_REACHED at `COLLECTIONS_MAX` |
| E81 | `GET/PATCH/DELETE /api/collections/{id}` | → `CollectionDetail` · `CollectionPatch` → `CollectionSummary` · 204 | detail lists visible members in order with corrections applied, `on_shelf`, shelf-style progress, and `hidden_count`; PATCH: absent = unchanged, `description: null` clears; DELETE removes the collection and its items, never a work, shelf entry or anything else |
| E82 | `PUT /api/collections/order` | `CollectionOrder` → `CollectionList` | the ids must be exactly the profile's collections, else 409 `EDIT_CONFLICT` |
| E83 | `PUT/DELETE /api/collections/{id}/items/{work_id}` | → 204 · 204 | PUT is idempotent (appends when absent); work must be visible (404); LIMIT_REACHED at `COLLECTION_ITEMS_MAX`; DELETE of a non-member is 204; never changes the shelf (O-33) |
| E84 | `PUT /api/collections/{id}/items/order` | `CollectionItemsOrder` → `CollectionDetail` | `work_ids` must be exactly the **visible** members, else 409 `EDIT_CONFLICT`; hidden members keep their slots: the visible members are written, in the new order, into the positions visible members held |
| E85 | `GET /api/tags` · `POST /api/tags` | → `TagList` · `TagCreate` → 201/200 `Tag` | by name key; `work_count` counts visible works; NAME_TAKEN; LIMIT_REACHED at `TAGS_MAX` |
| E86 | `PATCH/DELETE /api/tags/{id}` | `TagPatch` → `Tag` · 204 | rename (NAME_TAKEN unless same tag); delete removes the links only |
| E87 | `GET/PUT /api/works/{work_id}/tags` | → `WorkTags` · `WorkTagsWrite` → `WorkTags` | PUT sets the complete set by name (deduped by key, ≤ `TAGS_PER_WORK_MAX`); known names reuse the tag, unknown names create one (op_id NULL); one transaction; LIMIT_REACHED if new tags would pass `TAGS_MAX` |
| E88 | `GET/PUT /api/works/{work_id}/note` | → `Note` · `NoteWrite` → `Note` | no note = `{text:"", revision:0, updated_at:null}`; PUT needs `base_revision` = current revision (0 when none) else 409 `EDIT_CONFLICT` (the client refetches; the problem has no `current`); blank text deletes the note |
| E89 | `GET /api/units/{unit_id}/annotations` | → `UnitAnnotations` | both lists by `sort_key`; 404 via `visibility.require_unit` |
| E90 | `GET /api/works/{work_id}/annotations` | → `WorkAnnotations` | groups per unit in track order, only units that hold one; units of hidden sources left out |
| E91 | `POST /api/units/{unit_id}/bookmarks` · `PATCH/DELETE /api/bookmarks/{id}` | `BookmarkCreate` → 201/200 `Bookmark` · `BookmarkPatch` → `Bookmark` · 204 | locator = the progress `Locator`; `sort_key` = pages `page_index / page_count`, epub `(spine_index + progression) / spine_count`; LIMIT_REACHED at `BOOKMARKS_PER_UNIT_MAX` |
| E92 | `POST /api/units/{unit_id}/highlights` · `PATCH/DELETE /api/highlights/{id}` | `HighlightCreate` → 201/200 `Highlight` · `HighlightPatch` → `Highlight` · 204 | anchors: `epub_text` (TextPosition `start/end` in the sanitized spine item's `textContent` for `sanitizer_version`, plus TextQuote `exact/prefix/suffix`) or `page_region` (fractions of one page); `sort_key` = epub `(spine_index + min(start,1e6)/1e6·0.999) / spine_count`, page `(page_index + y·0.999) / page_count`; `quote` stores `exact`; LIMIT_REACHED at `HIGHLIGHTS_PER_UNIT_MAX` |
| E93 | `GET /api/history?before=&limit=` · `DELETE /api/history[?work_id=]` · `DELETE /api/history/{id}` | → `HistoryPage` · 204 · 204 | newest first, keyset cursor `next_before` (opaque; API-PAGE-003), `limit` ≤ `HISTORY_PAGE_MAX`; stored rows merged with `snapshot`; DELETE calls `HistorySink.forget` **then** deletes `reading_history` rows only (INV-23) |
| E94 | `GET /api/history/stats?range=&tz=` | → `ReadingStats` | `range` ∈ `STATS_RANGES` (default `30d`), `tz` an IANA zone (default `UTC`; unknown → 422); days counted in `tz` |
| E95 | `GET/PUT /api/history/settings` | → `HistorySettings` · `HistorySettings` → same | stored as profile setting `history_enabled`; turning it off calls `forget(profile)` and the recorder stops keeping that profile's sessions |
| E96 | `GET/PUT/DELETE /api/works/{work_id}/correction` | → `WorkCorrection` · `WorkCorrectionWrite` → `WorkCorrection` · 204 | GET always answers (no correction = null fields, `updated_at: null`) with the source's `source_title`/`source_content_type`; PUT replaces the whole correction; writes call `CorrectionStore.invalidate(profile_id)` |
| E97 | `GET /api/smart-shelves` · `POST /api/smart-shelves` | → `SmartShelfList` · `SmartShelfCreate` → 201/200 `SmartShelf` | in the profile's order; NAME_TAKEN; LIMIT_REACHED at `SMART_SHELVES_MAX` |
| E98 | `GET/PATCH/DELETE /api/smart-shelves/{id}` · `PUT /api/smart-shelves/order` | → `SmartShelf` · `SmartShelfPatch` → `SmartShelf` · 204 · `SmartShelfOrder` → `SmartShelfList` | order as E82 |
| E99 | `GET /api/smart-shelves/{id}/items` · `POST /api/smart-shelves/preview` | → `SmartShelfItems` · `SmartQuery` → `SmartShelfItems` | evaluated now, never stored; ids of deleted tags/collections are ignored; at most `SMART_SHELF_ITEMS_MAX` (then `truncated`); preview writes nothing |

Changed phase-1 shapes (additive): `BookManifest.sanitizer_version` (default `SANITIZER_VERSION`).
Overlaid phase-1 responses (P5-5): E13 shelf list, E23 work detail (title, content type, every track's
`reading_direction`), E29 reader context (`work`, `reading_direction`), E39 continue row. Search listings (E21,
E43) are the source's data and are **not** overlaid.

### 4.4 Internal seams (backend)

- `organise.visibility`: `for_profile(conn, profile_id) -> Visibility` (`.sql(alias)` → `(fragment, params)` for
  list queries; `.allows(conn, work_id)`), `require_work(conn, profile_id, work_id) -> WorkRow` and
  `require_unit(conn, profile_id, unit_id) -> (UnitRow, work_id)` raising `ApiError(404, "NOT_FOUND")`. Repos take
  the fragment as an argument; no package writes its own filter SQL.
- `organise.corrections`: `CorrectionStore` (`app.state.corrections`, `deps.get_corrections`):
  `for_profile(conn, pid)` (one query per profile per process, then memo), `get`, `invalidate(pid | None)`.
  Helpers `overlay_summary`, `overlay_summaries(store, conn, pid, summaries)`, `corrected_content_type`,
  `corrected_direction(track_direction, source_content_type, correction)` (an explicit direction wins; a
  corrected type re-resolves an `auto` track direction). Every phase-5 list returns summaries through
  `overlay_summaries`. `corrections_repo` (`list_for_profile`, `get`, `upsert`, `delete`) is P5-0's.
- Test support: `tests/integration/organise/conftest.py` (`alice`, `bob`, `library` with a visible work of 3
  units, a book, a filtered work and a work only on a source hidden for Alice; `as_alice()`/`as_bob()` switch the
  client's session; `op(n)` makes valid distinct op ids). `tests/fakes/history.py` `RecordingSink`.

### 4.5 History seam

`history.types`: `ProgressNote(profile_id, unit_id, work_id, state, fraction, at)`, `HistorySession` (the shape of
a `reading_history` row) and the `HistorySink` protocol (`note`, `forget`, `flush`, `snapshot`, `close`).
`api/progress.py` calls `note` after E36 (PUT progress) and E37 (mark read) commit; a raising sink is logged and
never fails the request. `app.state.history` is `history.recorder.start_recorder(db_path)`, or `NullHistorySink`
while that raises `NotImplementedError` (until P5-4 merges). Shutdown calls `close()` (flushes).

### 4.6 Frontend contract

- `types.ts`: the phase-5 block mirrors §4.3 one to one; `ERROR_CODES` has the three new codes;
  `BookManifest.sanitizer_version`.
- `keys.ts` and **invalidation** (each mutation invalidates exactly these):

| Mutation | Invalidate |
|---|---|
| collection create/rename/delete/order | `collections.all` |
| collection item add/remove/order | `collections.all`, `smartShelves.all` |
| tag create/rename/delete, work tags PUT | `tags.all`, `smartShelves.all` |
| note PUT | `note(workId)`, `smartShelves.all` |
| bookmark/highlight create/patch/delete | `annotations.unit(unitId)`, `annotations.work(workId)`, `smartShelves.all` |
| history DELETE, settings PUT | `history.all` |
| correction PUT/DELETE | `correction(workId)`, `work(workId)`, `shelfAll`, `continue`, `['reader']`, `collections.all`, `smartShelves.all`, `history.all` |
| smart shelf create/patch/delete/order | `smartShelves.all` |

- Routes (inside the shell; the four shell destinations do not change): `shelf/collections`,
  `shelf/collections/:collectionId`, `shelf/smart/:shelfId`, `shelf/history`, `works/:workId/annotations`,
  `works/:workId/note`. `ShelfSectionNav` (Shelf · Collections · History) sits under the title of the shelf,
  collections, smart-shelf and history screens.
- Slots: `WorkOrganiseSlot({ workId })` at the end of the work page's inline-start column;
  `SmartShelvesSection()` on the Collections screen.
- Components (DESIGN §13 update): `Chip` (toggle with `aria-pressed`, or removable with a labelled remove button;
  selected = ink fill, never accent) and `Field` (labelled input or textarea, hint, error with icon, `dir="auto"`).
- Token: `--color-reading-highlight` in all three reading themes (text and link on it ≥ 4.5:1, tested).

### 4.7 P5-0 acceptance tests (all green)

Backend: `test_migration_0006.py` (12 tests: strict/profile-first keys, two profiles on one work, cascade,
collection/tag delete, `test_clearing_history_touches_no_other_table`, cross-profile item refused, name/op-id
uniqueness, checks, only phase-1 tables referenced, applies on a phase-2 DB); `test_phase5_schemas.py` (op id,
names, bounds, PATCH absent vs null, dedupe by Arabic-folded key, anchors, correction needs a field, smart query,
manifest sanitizer version); `test_visibility.py` (8); `test_corrections_contract.py` (memo, invalidation, overlay,
direction); `test_history_types.py`; `test_profile_scoping_phase5.py`; `test_phase5_wiring.py` (state, routers
mounted, progress PUT/mark note history, a 409 notes nothing, a raising sink never fails the PUT);
`organise/test_fixtures.py`. Frontend: `keys.test.ts` (phase-5 keys), `errors.test.tsx` (every code has text in
both languages), `tokens.test.ts` (highlight contrast), `Chip.test.tsx`, `Field.test.tsx`,
`ShelfSectionNav.test.tsx`, `routes.phase5.test.tsx`.

### 4.8 Commits and cross-phase conflicts

P5-0 commits on `phase-5`: `46b4304` migration · `00a75ef` defaults, schemas, error codes · `13f7873` seams,
stubs, fixtures · `899c156` FE types, keys, error strings · `f6d35ce` Chip/Field, token, routes, stubs, slots ·
`136db1e` history snapshot seam · `8ecc0a5` manifest sanitizer version · and this plan.

Known overlaps with phases 3 and 4 (resolved by P5-12 when rebasing; each is a small, separate hunk):
`api/schemas.py` (error codes inserted after `CANNOT_DELETE_OWNER`, block appended at the end), `app.py` (imports,
router tuple, lifespan lines), `api/deps.py` (appended), `defaults.py` (appended block), `types.ts`/`keys.ts`
(appended blocks), `strings/index.ts`, `routes.tsx` (phase 3 adds after `shelf`, phase 4 after `settings`, phase 5
after `works/:workId`), `WorkScreen.tsx` (phase 3 P3-6 owns it; phase 4 adds a FollowPanel line; phase 5 adds one
slot line before `</aside>`), `ShelfScreen.tsx` (phase 4 P4-11 wires badges into tiles; phase 5 adds one line under
the title), `api/reader.py` / `api/works.py` (phase 3 P3-3; P5-5's overlay hunks), `test_system_api.py`
(health now reads the newest migration number, so no phase edits it again).

---

## 5. Speed

| Path | Target | How it is held |
|---|---|---|
| Reader open (S-1…S-7) | unchanged from phases 1–2 | no phase-5 code on the page/spine routes; E29 overlay is a memo lookup (`test_reader_context_with_a_correction_runs_no_extra_query`, P5-5) |
| Progress PUT (E36) | ≤ 1 ms added | `HistorySink.note` is an in-memory update under a lock (`test_note_is_constant_time`, P5-4: 10 000 notes < 50 ms) |
| History flush | 1 transaction per interval | P5-4 `test_notes_do_not_write_until_flush` |
| Unit annotations (E89) | 1 indexed query | `bookmarks_unit`, `highlights_unit` indexes; P5-3 `test_unit_annotations_use_the_unit_index` (EXPLAIN QUERY PLAN) |
| Collection detail / smart shelf items | < 50 ms for 2 000 members on the test DB | P5-1 `test_detail_of_a_full_collection_is_fast`, P5-6 `test_items_of_a_large_library_are_fast` |

---

## 6. Work packages

### P5-0 — Lead: contracts, seams, stubs (done)

Everything in §4, with the tests in §4.7. Also DESIGN.md (§4.2 highlight token, §7 layouts, §13 components) and
ARCHITECTURE.md (§6 phase-5 paragraph, §15.2 decisions) entries.

### P5-1 — Backend: collections (E80–E84)

**Owns:** see §3. **Consumes:** `visibility`, `corrections`, `shelf_repo` (read), progress summary helpers.
**Skills & references:** TDD, systematic-debugging, verification, requesting-code-review · FEAT-ORG-001,
LIB-FEATURE-006, DB-MODEL-002, DB-CONSTR-002, DB-CONSTR-005, DB-INDEX-001, DB-TXN-001, API-REL-001, API-REST-003,
API-DATA-003.

- [ ] 1. `collections_repo.py`: list (with visibility fragment, counts, first `COLLECTION_COVER_IDS` cover ids),
  get, create (position = max + 1), rename/describe, delete, reorder (one transaction), item put/delete,
  ordered member ids (all and visible), slot-preserving item reorder.
- [ ] 2. `collections.py` service: op-id replay (lookup by `op_id` first), NAME_TAKEN, caps, the E84 slot rule,
  corrections overlay, `updated_at` bumps when items change.
- [ ] 3. `api/collections.py`: E80–E84 exactly as §4.3 (201 vs 200 on create; 204s). Route order: `order`
  routes before `{id}`.
- **Acceptance tests:** `test_create_replay_returns_the_first_row`, `test_name_taken_is_409_by_key`
  (e.g. "Shonen" vs "shōnen"-folded, "الأعمال" vs "الاعمال"), `test_limit_reached_is_409`,
  `test_collection_of_another_profile_is_404`, `test_invisible_work_cannot_be_added`,
  `test_hidden_members_are_counted_not_listed`, `test_reorder_keeps_hidden_members_in_their_slots`,
  `test_order_must_match_the_current_set`, `test_delete_collection_leaves_works_and_shelf`,
  `test_adding_to_a_collection_does_not_shelve` (O-33), `test_has_work_flags_membership`,
  `test_detail_applies_corrections`, `test_detail_of_a_full_collection_is_fast`.

### P5-2 — Backend: tags and notes (E85–E88)

**Owns:** see §3. **Consumes:** `visibility`. **Skills & references:** as P5-1 plus FEAT-ORG-002,
LIB-FEATURE-007, LIB-FEATURE-008, API-DATA-001, DB-TXN-005.

- [ ] 1. `tags_repo.py` + `tags.py`: list with visible `work_count`, create (op id), rename, delete, set a work's
  tags by names in one transaction (reuse by key, create missing).
- [ ] 2. `notes_repo.py` + `notes.py`: get, CAS write (`UPDATE … WHERE revision = ?` / insert when base 0),
  delete on blank text. Text is NFC; line breaks kept; never trimmed inside.
- [ ] 3. Routers `api/tags.py`, `api/notes.py`.
- **Acceptance tests:** `test_create_replay_returns_the_first_row`, `test_tag_rename_case_only_is_allowed`,
  `test_work_tags_put_reuses_by_key_and_creates_missing`, `test_work_tags_cap_is_validation_error`,
  `test_tags_max_is_limit_reached`, `test_tag_delete_removes_links_only`, `test_tag_counts_skip_invisible_works`,
  `test_tags_of_another_profile_are_404`, `test_note_cas_conflict_is_409`, `test_note_blank_deletes`,
  `test_note_of_an_invisible_work_is_404`, `test_two_profiles_keep_separate_notes`.

### P5-3 — Backend: bookmarks and highlights (E89–E92)

**Owns:** see §3. **Consumes:** `visibility.require_unit`, progress `Locator`. **Skills & references:** as P5-1
plus FEAT-MEDIA-004, FEAT-MEDIA-010, LIB-FEATURE-022, LIB-RESEARCH-016 (anchoring by position + quote),
API-REL-005, PERF-DB-006.

- [ ] 1. `annotations_repo.py`: create (op id unique), patch, delete, list per unit (by `sort_key`), list per
  work joined to units/tracks in track order (visible tracks only), counts per unit for caps.
- [ ] 2. `annotations.py`: `sort_key` rules (§4.3), caps, op-id replay, `work_id` from `require_unit`.
- [ ] 3. `api/annotations.py`: E89–E92.
- **Acceptance tests:** `test_create_replay_returns_the_first_row` (bookmark and highlight),
  `test_bookmark_sort_key_orders_by_position`, `test_highlight_sort_key_for_both_anchor_types`,
  `test_caps_are_limit_reached`, `test_annotations_of_another_profile_are_404`,
  `test_unit_of_a_hidden_source_is_404`, `test_work_annotations_group_by_unit_in_track_order`,
  `test_unit_annotations_use_the_unit_index`, `test_get_writes_nothing` (no `total_changes` on GET).

### P5-4 — Backend: reading history recorder, API and stats (E93–E95)

**Owns:** see §3. **Consumes:** `history.types`, `progress` (reads), `visibility`, `corrections`.
**Skills & references:** as P5-1 plus FEAT-PERS-008, FEAT-DATA-001, LIB-UX-011, LIB-UX-012, API-PAGE-003,
API-PAGE-005, API-PAGE-006, PERF-DB-009, PERF-CONC-002, DB-LIFE-001.

- [ ] 1. `recorder.py` — `start_recorder(db_path)` returns a started recorder (own connection, own daemon thread):
  - `note`: under a lock, find the open session for `(profile_id, unit_id)`. If it exists and
    `at − last_at ≤ HISTORY_SESSION_GAP_S`, extend it: `active_s += min(at − last_at, HISTORY_ACTIVE_GAP_CAP_S)`,
    `ended_at = at`, `fraction_end = fraction`, `completed |= state == "read"`. Otherwise start a new session
    (`id` = new uuid, `started_at = ended_at = at`, `active_s = 0`). Mark dirty. Never raises, never touches the DB.
  - More than `HISTORY_OPEN_SESSIONS_MAX` open sessions: the oldest is closed (kept dirty for the next flush).
  - `flush` (every `HISTORY_FLUSH_INTERVAL_S`, and at `close`): take the dirty set under the lock; then, under a
    separate write lock, one transaction of `INSERT … ON CONFLICT(profile_id, id) DO UPDATE`, skipping sessions of
    profiles that no longer exist or have history off (one read of `history_enabled` per flush) and sessions whose
    profile generation changed since they were taken. Sessions idle longer than the gap are dropped from memory.
  - `forget(pid, work_id=None)`: under the lock drop matching pending sessions and bump the profile's generation;
    then take and release the write lock (waits for an in-flight flush). After it returns, nothing noted before
    can be written.
  - `snapshot(pid)`: copies of the profile's pending sessions with `active_s > 0` or `completed`.
- [ ] 2. `history_repo.py`: page by `(started_at DESC, id)` keyset, delete all / by work / by id, the
  `history_enabled` profile setting (key in `profile_settings`), stats aggregates.
- [ ] 3. `service.py` + `stats.py`: merge stored rows and `snapshot` (a pending id replaces the stored row of the
  same id), visibility (sessions of works the profile may not see are left out of lists and stats), corrections
  overlay, opaque cursor (base64 of `started_at|id`), stats in the given zone (`zoneinfo`), streaks (current =
  consecutive days ending today or yesterday in `tz`), `top_works`.
- [ ] 4. `api/history.py`: E93–E95. DELETE calls `forget` first, then the repo delete (INV-23).
- **Acceptance tests:** `test_notes_extend_one_session_within_the_gap`, `test_gap_starts_a_new_session`,
  `test_active_time_caps_long_pauses`, `test_completed_marks_the_session`, `test_notes_do_not_write_until_flush`,
  `test_note_is_constant_time`, `test_flush_skips_deleted_profiles_and_paused_history`,
  `test_clear_during_flush_leaves_nothing`, `test_close_flushes`, `test_history_page_keyset_is_stable`,
  `test_pending_sessions_appear_without_a_flush`, `test_delete_one_work_keeps_the_rest`,
  `test_clearing_history_keeps_progress_and_everything_else`, `test_pausing_history_drops_pending_and_records_nothing`,
  `test_stats_days_follow_the_time_zone`, `test_stats_streaks`, `test_unknown_tz_is_422`,
  `test_history_of_another_profile_is_404`.

### P5-5 — Backend: corrections and the overlay (E96, INV-4)

**Owns:** see §3. **Consumes:** `corrections`, `corrections_repo`, `visibility`. **Skills & references:** as
P5-1 plus LIB-REQ-005, API-DATA-003, PERF-DB-006.

- [ ] 1. `corrections_service.py`: get (with source values), put (upsert + `invalidate`), delete (+ `invalidate`).
- [ ] 2. `api/corrections.py`: E96.
- [ ] 3. Overlay hunks, each as small as possible: E23 (`api/works.py`: summary fields and every track's
  `reading_direction` via `corrected_direction`), E13 (`library/shelf_repo.py`: `LEFT JOIN work_corrections` on
  `(profile_id, work_id)`, filter and `sort=title` on `COALESCE(c.title_key, w.title_key)`; `api/shelf.py`:
  `overlay_summaries`), E39 (`api/progress.py` continue handler only), E29 (`api/reader.py`: `work` and
  `reading_direction` on the returned context via `model_copy`; no change to `reader/service.py`).
- **Acceptance tests:** `test_refresh_never_overwrites_a_correction` (INV-4: change `works.title` through
  `catalog_write` as a refresh does; every overlaid endpoint keeps the corrected title; DELETE shows the new
  source title), `test_correction_is_per_profile` (O-28), `test_corrected_direction_reaches_the_reader`,
  `test_corrected_type_reresolves_auto_direction`, `test_shelf_filter_and_sort_use_the_corrected_title`,
  `test_correction_of_an_invisible_work_is_404`, `test_reader_context_with_a_correction_runs_no_extra_query`,
  `test_search_listings_are_not_overlaid`.

### P5-6 — Backend: smart shelves (E97–E99)

**Owns:** see §3. **Consumes:** `visibility`, `corrections`. **Skills & references:** as P5-1 plus
FEAT-ORG-002, LIB-FEATURE-022, DB-INDEX-007, API-REST-004.

- [ ] 1. `smart_repo.py`: CRUD + order; the library candidate set (union of shelf, collection items, work tags,
  reading state, notes, bookmarks, highlights — all `profile_id = ?`) with the visibility fragment; one query
  built only from fixed fragments per filter (never string-built from user text; `text` is a bound `LIKE`
  parameter on the folded key of the corrected title or the creator).
- [ ] 2. `smart.py`: state definitions (`unread` = no progress rows; `reading` = progress and not completed;
  `completed` = shelf `completed_at` set), sorts (`recent` = latest of progress/shelf activity; `title` = corrected
  key; `added` = earliest of shelf/collection/tag add; `progress` = read fraction), cap + `truncated`, unknown
  tag/collection ids ignored.
- [ ] 3. `api/smart_shelves.py`: E97–E99; `order` route before `{id}`.
- **Acceptance tests:** `test_create_replay_returns_the_first_row`, `test_each_filter_alone`,
  `test_filters_combine_with_and`, `test_tags_all_any_none`, `test_deleted_tag_in_a_query_is_ignored`,
  `test_text_matches_the_corrected_title_and_folds_arabic`, `test_invisible_works_never_match`,
  `test_preview_writes_nothing`, `test_items_are_capped_and_marked_truncated`,
  `test_smart_shelf_of_another_profile_is_404`, `test_items_of_a_large_library_are_fast`.

### P5-7 — Frontend: collections screens

**Owns:** see §3. **Consumes:** `Chip`, `Field`, `Sheet`, `Dialog`, `Cover`, `ProgressLine`, `EmptyState`,
`ErrorState`, `ShelfSectionNav`, `SmartShelvesSection` (render it below the collections list),
`features/shelf/WorkTile` (import only). **Skills & references:** TDD, systematic-debugging, verification,
requesting-code-review · DESIGN.md (all) · UX-CM-003, UX-ERROR-001, UX-ERROR-003, UX-FORM-013, UX-FORM-014,
LIB-UX-011.

- [ ] 1. CollectionsScreen (DESIGN §7 "Collections"): title, section nav, list of collections (name, count,
  up to 4 small covers in a row, description one line), "New collection" (secondary) opens a Sheet with `Field`s;
  an item menu: Rename, Move earlier, Move later, Delete (Dialog). Empty state sentence + action.
- [ ] 2. CollectionScreen: title = collection name, description, the shelf grid of members (WorkTile), an item
  menu per member: Move earlier/later, Remove from collection, Add to shelf when not on it; `hidden_count > 0`
  shows one muted line ("2 works are hidden for this profile"), no names.
- [ ] 3. Mutations with op ids and the invalidation table (§4.6); NAME_TAKEN / LIMIT_REACHED / EDIT_CONFLICT shown
  through `errorText` on the field or as an ErrorState; EDIT_CONFLICT refetches.
- **Acceptance tests (Vitest):** `lists collections in order with counts`, `creates with an op id and reuses it on
  retry`, `shows NAME_TAKEN on the name field`, `moves a collection with buttons and keyboard`,
  `deleting asks first and keeps the works`, `detail shows hidden count without names`,
  `member menu removes and reorders`, axe green in both languages.

### P5-8 — Frontend: work organise panel, note screen, correction editor

**Owns:** see §3. **Consumes:** `Chip`, `Field`, `Sheet`, `Dialog`, `Segmented`, `Button`. **Skills &
references:** as P5-7 plus LIB-FEATURE-007, LIB-FEATURE-008, LIB-REQ-005.

- [ ] 1. `WorkOrganiseSlot` → an "Organise" section (DESIGN §7 "Work page"): collections line + "Add to
  collection" (Sheet with toggle `Chip`s per collection from E80 `?work_id=`, and a `Field` to create one),
  tags (removable `Chip`s + `Field` with suggestions from E85; Enter adds; PUT E87 with the full set), note
  preview (first 3 lines) + "Write a note"/"Edit note" link to `/works/:id/note`, "Bookmarks and highlights (n)"
  link to `/works/:id/annotations` (count from E90), "Correct details" (quiet) opening the correction Sheet.
- [ ] 2. NoteScreen: `Field multiline` in the reading face, Save (primary), unsaved-changes guard, EDIT_CONFLICT →
  Dialog offering "Load the newer note" (keeps the draft in a copy field) or "Keep mine" (refetch then resave).
- [ ] 3. Correction Sheet: title `Field` (placeholder-free; hint shows the source title), type select (native
  `<select>` styled like `Field`), direction `Segmented` (Source's / Right to left / Left to right / Vertical),
  "Use the source's details" (DELETE). Invalidation per §4.6.
- **Acceptance tests:** `adds to and removes from collections with toggle chips`, `creates a collection from the
  sheet`, `sets tags by name and removes one`, `note saves with the base revision`, `note conflict offers both
  versions`, `correction saves and the title updates on the page`, `reset uses the source's details`, axe green.

### P5-9 — Frontend: reader bookmarks and highlights

**Owns:** see §3. **Consumes:** `BookManifest.sanitizer_version`, `Chip`, `Field`, `Sheet`, reader settings.
**Skills & references:** as P5-7 plus FEAT-MEDIA-004, FEAT-MEDIA-010, LIB-RESEARCH-016, LIB-UX-012; DESIGN §11
(reader ergonomics: tap zones follow the work's direction).

- [ ] 1. Chrome: a bookmark toggle in the top bar (filled ribbon icon in reader accent when the current position
  is bookmarked; label "Bookmark this page" / "Remove bookmark"), and "Bookmarks and highlights" opening a Sheet
  listing this unit's annotations (jump on select).
- [ ] 2. EPUB: selecting text shows a small action bar ("Highlight", "Highlight with note"); the anchor is built
  from the selection in the sanitized spine document (`start`/`end` over `body.textContent`, `exact`, 32-char
  `prefix`/`suffix`, `sanitizer_version` from the manifest). Rendering: wrap ranges in `<mark>` styled with
  `--color-reading-highlight` + underline; re-anchor by quote when offsets fail; list unplaceable ones.
- [ ] 3. Pages: "Highlight this page" (whole-page region, keyboard reachable) and, with a pointer, drag a
  rectangle in highlight mode; regions drawn as a 2 px outline in `--color-reader-chrome-accent` over the image.
- [ ] 4. `ReaderRoute` accepts `?at=` (an encoded locator) to open at a bookmark; WorkAnnotationsScreen lists
  groups per unit with quotes (reading face), labels, notes, edit/delete, and "Open" links.
- **Acceptance tests:** `bookmark toggles with one op id per action`, `highlight from a selection sends the
  anchor`, `reanchors by quote when offsets no longer match`, `lists an unplaceable highlight`,
  `page highlight works by keyboard`, `opens at a bookmark`, `tap zones unchanged in rtl and ltr works`, axe green.

### P5-10 — Frontend: smart shelves

**Owns:** see §3. **Consumes:** `Chip`, `Field`, `Segmented`, `Sheet`, `WorkTile` (import only), E85/E80 for the
filter choices. **Skills & references:** as P5-7 plus FEAT-ORG-002, LIB-FEATURE-022.

- [ ] 1. `SmartShelvesSection`: heading "Smart shelves", rows (name + match count of the first page), "New smart
  shelf"; Move earlier/later; links to `/shelf/smart/:id`.
- [ ] 2. Editor Sheet: name `Field`, filter groups as toggle `Chip`s (states, content types, sources, tags
  all/any/none, collections), tri-state switches for on shelf / favourite / has note / has annotations, text
  `Field`, sort `Segmented`; live preview count via E99 preview (debounced 300 ms; `keys.smartShelves.preview`).
- [ ] 3. SmartShelfScreen: title = shelf name, "Edit", grid of items, `truncated` line.
- **Acceptance tests:** `creates a smart shelf from the editor`, `preview updates as filters change`,
  `edits and deletes`, `shows truncated`, axe green.

### P5-11 — Frontend: history and stats

**Owns:** see §3. **Skills & references:** as P5-7 plus FEAT-PERS-008, LIB-UX-011, UX-CM-003.

- [ ] 1. HistoryScreen: stats block on top (range `Segmented` 7 days / 30 days / year / all; figures as text:
  time read, days, current and longest streak, chapters finished, top works list) — no charts, no gauges
  (DESIGN S-list); then the history list grouped by local day (heading per day), each row: cover, title, unit
  label, time range and minutes, "finished" mark; "Load more" with `next_before`.
- [ ] 2. Row menu: "Remove this entry", "Remove all of this work"; screen action: "Clear history" (danger,
  Dialog says exactly what is kept: progress, shelf, notes, bookmarks, collections stay); "Pause history" switch
  (E95) with one sentence of explanation.
- [ ] 3. Time zone: `Intl.DateTimeFormat().resolvedOptions().timeZone` passed as `tz`.
- **Acceptance tests:** `groups by local day`, `loads more with the cursor`, `clear history confirms and says
  what is kept`, `pause history toggles`, `stats range switches`, axe green.

### P5-12 — Integration and exit (after P5-1…P5-11 merge)

**Owns:** see §3. **Skills & references:** verification-before-completion, requesting-code-review ·
API-REST-003, DB-CONSTR-005.

- [x] 1. Rebase `phase-5` on `main` once phases 3 and 4 are merged; resolve the §4.8 overlaps; run both suites.
  (Done for phase 3 as a merge, not a rebase, on 2026-12-20; phase 4 follows the same way.)
- [x] 2. `test_guard_404.py`: table-driven over every E80–E99 route with Bob's session and Alice's ids → 404 and
  no row changed (compare a dump of the ten tables before/after).
- [x] 3. `test_inv23.py`: `test_clearing_history_deletes_nothing_else` — fill every phase-5 table, progress and
  shelf for Alice and Bob; Alice clears history (all, then by work); only Alice's `reading_history` rows change.
- [x] 4. `test_exit.py`: `test_two_profiles_organise_the_same_work_independently` (§0.2 item 1).
- [x] 5. Design review (DESIGN §14) of every phase-5 screen: 390×844 and 1440×900, Arabic/light and English/dark,
  reader also sepia with an RTL and an LTR work; `docs/design-review/phase-5/README.md` with the S-1…S-18 answers.
- [x] 6. Docs: ARCHITECTURE §6 rows final, §10 marks INV-4/INV-23 guarded with test names; ROADMAP status.

---

## 7. Carried items

- Phase 3/4 overlaps in §4.8 (P5-12).
- O-28…O-33 are provisional (§2); if the owner changes O-28 to household-wide corrections, only P5-5's service
  and the migration (a new `0007`) change; the overlay helpers keep their signatures.

## 8. Exit criteria (ROADMAP phase 5)

| ROADMAP exit | Proof |
|---|---|
| Two profiles organise the same work differently without seeing each other's data | P5-12 `test_two_profiles_organise_the_same_work_independently` and `test_every_phase5_endpoint_answers_404_for_another_profiles_ids`; P5-0 `test_two_profiles_hold_rows_on_the_same_work`; `test_profile_scoping_phase5.py` |
| Clearing history deletes nothing else (INV-23) | P5-0 `test_clearing_history_touches_no_other_table`; P5-4 `test_clearing_history_keeps_progress_and_everything_else`, `test_clear_during_flush_leaves_nothing`; P5-12 `test_clearing_history_deletes_nothing_else` |
| Corrections survive refresh (INV-4, scope item) | P5-5 `test_refresh_never_overwrites_a_correction` |
| Every scope item exists in both languages and passes the design review | P5-7…P5-11 tests; P5-12 design review |
| Reader speed unchanged (P-6, P-7) | phase-1/2 speed tests still green; P5-4 `test_notes_do_not_write_until_flush`; P5-5 `test_reader_context_with_a_correction_runs_no_extra_query` |
