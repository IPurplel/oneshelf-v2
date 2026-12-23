# Phase 1 — Implementation plan

Read `CLAUDE.md` and `docs/ARCHITECTURE.md` first; frontend packages (P0-FE, P4, P5) also read
`docs/DESIGN.md` in full before writing UI. This file is the contract between work packages: if something
you need is not here, or is wrong, **stop and report to the lead** instead of inventing it.

Revision 4 (2026-12-19, owner): 3asq and Noor Book join phase 1 (all nine v1 sources must exist in v2; the
other five are phase 2), PDF reading returns to phase 1 (server-side rendering), and the UI follows the new
`docs/DESIGN.md`. The old P2 is split into **P2a** (core HTTP + MangaDex + Gutenberg) and **P2b** (3asq + Noor
Book), and **P3b** (PDF) is new.

## 0. How the work runs

```
P0 scaffold + contracts (sequential; P0-BE and P0-FE may run side by side)
        │  merged to main
        ├── P1  backend: profiles, sessions, shelf ──────────────────┐
        ├── P2a backend: SourceHttp core, registry, catalogue,       │
        │                covers, MangaDex, Gutenberg ────────────────┤
        ├── P2b backend: 3asq, Noor Book (home-server checks first;  │
        │                unit tests on FakeSourceHttp; integration   │  parallel, one branch + worktree each
        │                after rebasing on P2a) ─────────────────────┤
        ├── P3  backend: reader + progress ──────────────────────────┤
        ├── P3b backend: PDF renderer + workers ─────────────────────┤
        ├── P4  frontend: shell, picker, home, search, shelf,        │
        │                work, settings (DESIGN.md) ─────────────────┤
        └── P5  frontend: reader incl. PDF and strip (DESIGN.md) ────┘
                                   │ all merged
                                   ▼
                     P6 integration, deploy, smoke, live bench (sequential)
```

- Workers: Sonnet (medium effort). Lead/advisor: Opus (high) — owns contracts, reviews every PR against
  this plan and ARCHITECTURE, decides contract changes. PR mechanics (branch, push, open PR, address review)
  are the worker's job.
- **Every agent follows CLAUDE.md "How agents work here"**: skills are invoked explicitly with the Skill tool
  (`superpowers:test-driven-development` before implementation code, `superpowers:systematic-debugging` on
  any failure, `superpowers:verification-before-completion` before claiming done,
  `superpowers:requesting-code-review` when the package is complete), and the reference library is read
  via `REFERENCE_INDEX.md` + grep, excerpts only. Each package below has a **Skills & references** line
  naming its starting set; the PR lists the IDs actually used and the skills invoked. The lead's review
  rejects a PR without them.
- **Speed is a phase-1 acceptance criterion**, not polish: ARCHITECTURE §8.6 targets S-1…S-7 are owned
  by P0 (governor incl. `exclude_prefixes`/`clamp_rate`, image check, RAM tier `MemCache`, tiered `DiskCache`,
  SessionStore memo, fake latency hooks), P2a (host-class budgets, pooled HTTP/2 clients, descriptor-based
  MangaDex pages, progressive catalogue service), P2b (3asq `site`/`uploads` split, progressive chapter list),
  P3 (fetcher/prefetch/EPUB caches, restart warm-up and the S-2…S-5 + local S-6 tests), P3b (PDF render path
  and the local S-7 test), P4 (warming from the work screen), P5 (client preload discipline) and P6 (S-1,
  S-1a, HDD S-6 and live S-7 bench). The server is **HDD-only**
  (owner answer O-2, 2026-12-19): no package may add a database write to a read path.
- **Owner answers O-1…O-3 (2026-12-19)** are in scope: the owner PIN (ARCHITECTURE §4.4) is built by P0
  (schema, `profiles/pin.py` hashing, SessionStore unlock rule, `require_owner`), P1 (PIN guard,
  setup/select/change, reset CLI) and P4 (PIN pad, first-run PIN, change PIN); the per-profile content filter (§4.5) by P0 (schema,
  read helper, contract), P1 (storage, owner endpoints, shelf), P2a (search/resolve/work), P3 (continue,
  reader context) and P4 (owner editor, read-only view).
- **Design is a phase-1 acceptance criterion** for P0-FE, P4 and P5: `docs/DESIGN.md` is binding; tokens
  come only from `src/styles/tokens.css` (owned by P0-FE, read-only for P4/P5); `npm run lint` runs
  `scripts/check-design.mjs`; each frontend PR attaches the DESIGN.md §14 screenshots and passes the lead's
  **design review against the DESIGN.md anti-slop list** (§2 S-1…S-18) before merge.
- **Source safety** (owner, 2026-12-19): the v1 rules stay — robots.txt respected, no stealth, no
  CAPTCHA/DRM/paywall bypass, host allowlists, conservative per-host budgets — and v2 adds P-10: no browser
  UA, no TLS fingerprint impersonation, no headless browser, no scraping of anti-automation tokens. Any
  step that seems to need one of these stops and goes to the lead.
- Branch `p<N>-<slug>` from `main` after P0 is merged; one PR per package (P0 may be two: `p0-backend`,
  `p0-frontend`). Merge order P1 → P2a → P2b → P3 → P3b → P4 → P5; file ownership makes conflicts impossible except in
  `uv.lock`/`package-lock.json` — only P0 and P6 add dependencies; if a package truly needs a new
  dependency, ask the lead.
- **Contract files are read-only for P1–P5**: `backend/oneshelf/api/schemas.py`,
  `backend/oneshelf/sources/base.py`, `backend/oneshelf/db/migrations/*`, `backend/oneshelf/settings/defaults.py`,
  `backend/oneshelf/library/catalog_read.py`, `backend/oneshelf/sources/{governor,fake}.py`,
  `backend/oneshelf/core/{diskcache,memcache,imagecheck}.py`, `backend/oneshelf/profiles/{session_repo,settings_repo}.py`,
  `backend/oneshelf/profiles/pin.py`, `backend/oneshelf/api/deps.py`, `backend/tests/conftest.py`, `backend/tests/factories.py`,
  `frontend/src/api/{types,keys,client}.ts`, `frontend/src/i18n/{index.tsx,errors.ts}`,
  `frontend/src/lib/readerDefaults.ts`, `frontend/src/test/*`, `frontend/src/styles/{tokens,fonts}.css`,
  `frontend/src/styles/tokens.test.ts`, `frontend/scripts/check-design.mjs`, `backend/tests/fakes/source_http.py`,
  `backend/oneshelf/reader/pdf_types.py`. A contract change is a small lead PR to `main`; affected packages rebase.
- Definition of done for every package: its acceptance tests exist and pass; the full command set in
  `CLAUDE.md` passes for its side; no file outside its ownership list changed; new UI strings exist in `en`
  and `ar`; the PR description lists what was verified and anything deferred.

---

## 1. File ownership

| Package | Owns (creates or replaces; P0 creates stubs for everything below) |
|---|---|
| P0-BE | `backend/pyproject.toml`, `uv.lock`, `.python-version`; `oneshelf/{__init__,__main__,config,app}.py`; `oneshelf/core/*` (incl. `memcache.py`); `oneshelf/db/*` incl. `migrations/0001_initial.sql`; `oneshelf/settings/*`; `oneshelf/api/{__init__,deps,middleware,schemas,system}.py`; `oneshelf/profiles/{__init__,models,session_repo,settings_repo,pin}.py`; `oneshelf/library/{__init__,catalog_read}.py`; `oneshelf/sources/{__init__,base,registry_core,sources_repo,fake,governor}.py`; `oneshelf/reader/{__init__,pdf_types}.py`; `tests/{conftest,factories}.py`; `tests/fakes/{__init__,source_http}.py`; `tests/unit/sources/test_governor.py`; `tests/unit/core/*` (incl. `test_imagecheck.py`, `test_diskcache.py`, `test_memcache.py`, `test_fake_adapter.py`), `tests/unit/db/*`, `tests/unit/profiles/{test_session_store,test_pin}.py`, `tests/unit/test_fake_source_http.py`, `tests/integration/test_system_api.py`, `tests/integration/test_guards.py`; `tests/fixtures/images/**` (valid, truncated, bomb, SVG, HTML-as-image samples); `docs/source-ledger.md` (index + template); repo root `.gitignore`, `.gitattributes`, `.editorconfig`. Creates **stubs** (replaced by their owners) for every module listed below, incl. `sources/{threeasq,noorbook,html}.py` (adapters whose `status()` is `("unavailable", "not implemented")`), `reader/{pdf,pdf_worker}.py` |
| P0-FE | `frontend/{package.json,package-lock.json,.nvmrc,index.html,vite.config.ts,tsconfig.json,biome.json}`; `frontend/scripts/*` (`check-design.mjs` + its self-test); `src/main.tsx`; `src/app/{App,routes,providers,RequireProfile}.tsx`; `src/api/*`; `src/i18n/{index.tsx,errors.ts,format.ts,strings/index.ts,strings/common.ts,strings/errors.ts}`; `src/components/*` (the DESIGN.md §13 component set); `src/lib/*` (incl. `digits.ts`); `src/styles/{tokens.css,fonts.css,base.css,tokens.test.ts}`; `src/assets/icons/*` (only if a Lucide icon is missing; none expected); `src/test/*` |
| P1 | `oneshelf/api/{profiles,shelf}.py`; `oneshelf/profiles/{repo,service,pin_guard}.py`; `oneshelf/cli.py`; `oneshelf/library/shelf_repo.py`; `tests/integration/{test_setup_session_api,test_profiles_api,test_me_api,test_shelf_api,test_isolation_p1,test_pin_api,test_content_filter_api}.py`; `tests/unit/test_profile_scoping.py`; `tests/unit/test_cli.py`; `tests/unit/profiles/*` (except `test_session_store.py`, `test_pin.py`) |
| P2a | `oneshelf/sources/{registry,http,policy,robots,mangadex,search_cache}.py`; `oneshelf/sources/gutenberg/*`; `oneshelf/library/{catalog_write,catalog}.py`; `oneshelf/api/{sources,works,covers}.py`; `tests/unit/sources/*` (except `test_governor.py` and P2b's files); `tests/unit/library/*`; `tests/integration/{test_sources_api,test_works_api,test_covers_api,test_content_filter_catalog,test_progressive_catalog}.py`; `tests/fixtures/sources/{mangadex,gutenberg,http}/**`; `tests/live/test_live_sources.py`; `docs/source-ledger/{mangadex,gutenberg}.md` |
| P2b | `oneshelf/sources/{threeasq,noorbook,html}.py`; `tests/unit/sources/{test_threeasq,test_noorbook,test_html}.py`; `tests/integration/test_arabic_sources_api.py`; `tests/fixtures/sources/{3asq,noorbook}/**` (ported from v1, provenance in the ledger); `tests/live/test_live_arabic_sources.py`; `docs/source-ledger/{3asq,noorbook}.md` |
| P3 | `oneshelf/reader/*` (except `__init__.py`, `pdf_types.py`, `pdf.py`, `pdf_worker.py`; incl. `fetcher.py`, `prefetch.py`, `verify.py`, `pages.py`, `epub.py`, `navigation.py`, `service.py`, `warm.py`, `books.py`); `oneshelf/progress/*` (except `__init__.py`); `oneshelf/api/{reader,progress}.py`; `tests/unit/reader/*` (except `test_pdf*.py`); `tests/unit/progress/*`; `tests/integration/{test_reader_api,test_progress_api,test_isolation_p3,test_reader_speed,test_content_filter_reader,test_book_preparing}.py`; `tests/fixtures/epub/**` |
| P3b | `oneshelf/reader/{pdf,pdf_worker}.py`; `tests/unit/reader/test_pdf*.py`; `tests/integration/test_pdf_reader.py`; `tests/fixtures/pdf/**` (a generator script + the small PDFs it produces, committed) |
| P4 | `src/app/Shell.tsx`; `src/features/{profiles,home,search,shelf,work,settings}/**` (incl. `features/profiles/{PinPad,PinDialog}.tsx`, `features/settings/{ChangePinSection,ContentFilterEditor}.tsx`); `src/i18n/strings/{shell,profiles,home,search,shelf,work,settings}.ts` |
| P5 | `src/features/reader/**`; `src/i18n/strings/reader.ts` |
| P6 | `deploy/**`; `README.md`; `backend/scripts/{smoke,bench_open,soak_rss}.py`; `docs/design-review/phase-1/**` (final screenshots); integration fixes anywhere, each called out in the PR |

No file has two owners. Where a package needs another package's module before it has merged, it codes
against the P0 stub/contract and a fake (`tests/fakes/source_http.py`, the fake adapter, a fake
`PdfRenderer`), and the real integration test runs after rebasing on that package (P2b after P2a, P3b after
P3), as named in each package.

---

## 2. Shared conventions (all packages)

- Backend handlers are `def` (sync), run in FastAPI's threadpool. One SQLite connection per request via
  `Depends(get_conn)`, opened lazily (a request answered from the SessionStore memo and the RAM tier never
  opens one). Writes: `with transaction(conn):` (`BEGIN IMMEDIATE`). The database is on an HDD: one user
  action = one commit; never a write on a read path (ARCHITECTURE §5.2).
- PIN values (`pin`, `current_pin`, `new_pin`) are `SecretStr`, never logged, never echoed in errors, never
  stored anywhere but as `profiles.pin_hash` (ARCHITECTURE §4.4, P-8). Tests use a random PIN per test
  (`factories.random_pin()`), never a fixed literal.
- Time: `oneshelf.core.clock.now_iso()`; ids: `oneshelf.core.ids.new_id()`. Tests freeze time with
  `monkeypatch.setattr(clock, "now", ...)`.
- Raise `ApiError(status, code, detail, **extra)`; adapters raise `SourceError`. Never return error dicts by
  hand.
- Frontend data access only via TanStack Query hooks inside your feature, using `api` from
  `src/api/client.ts` and keys from `src/api/keys.ts`. Mutations invalidate by the rules in §5.3.
- Every screen shows: loading (skeleton/spinner only on first load), error (`ErrorState` with retry),
  empty state.

---

## 3. HTTP contract

Types are written in TypeScript notation; `backend/oneshelf/api/schemas.py` defines Pydantic models with
the **same names and fields** (snake_case on the wire), `frontend/src/api/types.ts` mirrors them. `Iso` is
an ISO-8601 UTC string ending in `Z`. `Id` is an opaque string. Optional fields are always present in
responses (as `null`) unless marked `?`.

### 3.1 Shared types

```ts
type Id = string; type Iso = string;
type UiLanguage = 'ar' | 'en';
type ProfileColor = 'forest' | 'olive' | 'clay' | 'sky' | 'plum' | 'sand';
type ContentType = 'manga'|'manhwa'|'manhua'|'comic'|'book'|'novel'|'paper'|'other'|'unknown';
type Direction = 'ltr' | 'rtl' | 'vertical';
type Capability = 'search' | 'work' | 'catalog' | 'pages' | 'book_file';
type UnitType = 'chapter' | 'one_shot' | 'special' | 'other';
type Availability = 'available' | 'external' | 'unavailable' | 'unknown';
type ReadState = 'unread' | 'partial' | 'read';
type ContentRating = 'safe' | 'suggestive' | 'erotica' | 'pornographic';   // MangaDex's four ratings
type Pin = string;   // 4–8 digits; Arabic-Indic (٠-٩) / Persian (۰-۹) digits accepted and normalised to ASCII
                     // by the server (and by src/lib/digits.ts); never logged, never echoed, never returned

interface Problem {                // application/problem+json
  type: string; title: string; status: number; code: ErrorCode; detail: string;
  retry_after?: number;            // seconds; also sent as Retry-After header (SOURCE_*, CATALOG_BUILDING, PIN_LOCKED)
  errors?: { loc: (string|number)[]; msg: string }[];   // VALIDATION_FAILED only; never contains the input value
  current?: Progress;              // PROGRESS_CONFLICT only
  profile_id?: Id;                 // PIN_REQUIRED, PIN_INVALID, PIN_LOCKED: the profile whose PIN is needed
  attempts_left?: number;          // PIN_INVALID only: tries left before a lockout (min of client and profile counters)
}

interface Profile { id: Id; name: string; avatar: string; color: ProfileColor; is_owner: boolean;
                    has_pin: boolean;          // phase 1: true exactly for the owner; never the PIN or its hash
                    ui_language: UiLanguage; created_at: Iso }
interface ProfileCreate { name: string; avatar: string; color: ProfileColor; ui_language?: UiLanguage }
interface SetupRequest extends ProfileCreate { pin: Pin }      // E3 only: the owner's PIN, chosen in the first-run UI
interface ProfileUpdate { name?: string; avatar?: string; color?: ProfileColor; ui_language?: UiLanguage }
interface ProfileList { items: Profile[] }                     // owner first, then created_at
interface SessionState { profile: Profile | null; setup_required: boolean;
                         locked_profile_id: Id | null }        // the session's profile needs its PIN again (profile is null then)
interface SessionSelect { profile_id: Id; client_label?: string;   // client_label ≤ 40 chars
                          pin?: Pin }                          // required when the target has_pin; ignored otherwise
interface PinChange { current_pin: Pin; new_pin: Pin }         // E40

interface ContentFilter { mangadex: ContentRating[] }          // 1..4 distinct values, order normalised to the list above
                                                               // default for every profile: { mangadex: ['safe','suggestive'] }

interface ProfileSettings {
  content_languages: string[];     // tags like 'ar','en','pt-br'; 1..20 items; default by ui_language: ar → ['ar','en'], en → ['en']
  reader_pages: { mode: 'vertical' | 'paged'; direction: 'auto' | 'ltr' | 'rtl'; fit: 'width' | 'height' | 'original' };
  reader_book:  { theme: 'light' | 'sepia' | 'dark'; font: 'serif' | 'sans'; font_scale: number /*0.8–2.0*/; line_height: number /*1.2–2.2*/ };
  content_filter: ContentFilter;   // READ-ONLY here (set by the owner via E42); present in GET, rejected in PATCH
}
// PATCH body: any subset, nested objects merged key by key, arrays replaced (JSON merge patch semantics).
// A PATCH containing `content_filter` → 422 VALIDATION_FAILED (loc ['body','content_filter'], msg "set by the owner"), nothing written.

interface SourceInfo {
  id: string; name: string; kinds: ContentType[]; languages: string[] | null; capabilities: Capability[];
  homepage_url: string; attribution: string; enabled: boolean;
  status: 'ok' | 'disabled' | 'catalog_building' | 'unavailable';   // unavailable: cannot be reached from this server (e.g. Noor Book TLS failure, O-7)
  status_detail: string | null;        // short machine-free reason for 'unavailable', shown in Settings → Sources
  rated: boolean;                      // true only for MangaDex: the profile content filter applies; false = unrated source (O-8)
  settings: Record<string, unknown>;   // mangadex: { data_saver: boolean }; gutenberg, 3asq, noorbook: {}  (content ratings are per profile, ContentFilter)
}
interface SourceList { items: SourceInfo[] }
interface SourcePatch { enabled?: boolean; settings?: Record<string, unknown> }   // settings merged; invalid → 422

interface Listing {
  source_id: string; source_key: string; title: string; alt_titles: string[]; description: string | null;
  creator: string | null; content_type: ContentType; original_language: string | null;
  languages: string[];             // languages a track can be opened in (MangaDex: translated languages)
  content_rating: ContentRating | null;   // null = the source does not rate (Gutenberg, 3asq, Noor Book)
  cover_id: string | null; source_url: string | null;
}
interface SearchPage { source_id: string; query: string; page: number; items: Listing[]; next_page: number | null;
                       resolved_from_url: boolean }   // true when q was a work URL of this source (one item)

interface ResolveRequest { source_id: string; source_key: string; language?: string }
interface ResolveResponse { work_id: Id; track_id: Id; created: boolean }

interface CatalogStatus { fetched_at: Iso | null; complete: boolean; unit_count: number;
                          refreshing: boolean }        // a progressive refresh is running; poll E26 every 2 s until false
interface Track { id: Id; work_id: Id; source_id: string; source_key: string; language: string; title: string;
                  source_url: string | null; cover_id: string | null; reading_direction: Direction; catalog: CatalogStatus }
interface WorkSummary { id: Id; title: string; content_type: ContentType; creator: string | null; cover_id: string | null }
interface WorkDetail extends WorkSummary { original_title: string | null; description: string | null;
                                           content_rating: ContentRating | null; tracks: Track[] }
interface WorkLanguages { items: { source_id: string; source_key: string; languages: string[] }[] }
interface TrackCreate { source_id: string; language: string }

interface Unit { id: Id; track_id: Id; title: string | null; number: string | null; volume: string | null;
                 unit_type: UnitType; order: number; published_at: Iso | null; availability: Availability;
                 external_url: string | null; groups: string[]; missing: boolean }
interface UnitList { track_id: Id; units: Unit[]; catalog: CatalogStatus;
                     refresh_error: { code: ErrorCode; retry_after: number | null } | null }

interface ShelfEntry { work_id: Id; added_at: Iso; updated_at: Iso; is_favorite: boolean; completed_at: Iso | null }
interface ShelfEntryState { entry: ShelfEntry | null }
interface ShelfPatch { is_favorite?: boolean; completed?: boolean }
interface ShelfItem { work: WorkSummary; entry: ShelfEntry;
                      progress: { last_unit_id: Id | null; last_read_at: Iso | null; read_units: number; total_units: number } }
interface ShelfList { items: ShelfItem[] }

type Locator =
  | { type: 'pages'; page_index: number; page_count: number }                  // 0 ≤ page_index < page_count
  | { type: 'epub'; spine_index: number; progression: number; spine_count: number }; // 0 ≤ progression ≤ 1
interface Progress { unit_id: Id; work_id: Id; state: ReadState; locator: Locator | null; fraction: number | null;
                     revision: number /*0 = never written*/; client_id: string | null; client_label: string | null;
                     updated_at: Iso | null }
interface ProgressWrite { base_revision: number; locator: Locator; fraction: number /*0..1*/;
                          client_id: string /*≤64*/; client_label?: string /*≤40*/; state?: 'partial' | 'read' }
interface MarkRead { read: boolean }
interface WorkProgress { work_id: Id; last_unit_id: Id | null; last_read_at: Iso | null;
                         units: Record<Id, { state: ReadState; fraction: number | null }> }
interface ContinueItem { work: WorkSummary; unit: { id: Id; track_id: Id; title: string | null; number: string | null };
                         state: ReadState; fraction: number | null; updated_at: Iso; next_unit_id: Id | null }
interface ContinueList { items: ContinueItem[] }

interface ReaderContext { unit: Unit; track: Track; work: WorkSummary;
                          kind: 'pages' | 'epub' | 'external' | 'unavailable';
                          page_source: 'images' | 'pdf' | null;     // only for kind 'pages': source images or a rendered PDF
                          prev_unit_id: Id | null; next_unit_id: Id | null;
                          reading_direction: Direction; attribution: string /* e.g. "MangaDex · Group A, Group B" */ }
interface PageList { unit_id: Id; count: number; version: string;          // descriptor version + quality, e.g. "a1b2c3.data"
                     from_cache: boolean;                                   // answered from the descriptor cache (no network)
                     pages: { index: number; url: string /* …/pages/{i}?v={version} */; cached: boolean;
                              aspect: number | null /* width / height when known (PDF: always) */ }[] }
interface BookPreparing { status: 'preparing'; received_bytes: number; total_bytes: number | null }
                                                                            // 202 body of E30/E32 while the book file downloads
interface BookManifest { unit_id: Id; title: string; language: string | null; direction: 'ltr' | 'rtl';
                         spine: { index: number; url: string; linear: boolean }[];
                         toc: { label: string; spine_index: number; fragment: string | null; depth: number }[] }
```

### 3.2 Error codes

| code | status | meaning / when |
|---|---|---|
| `VALIDATION_FAILED` | 422 | body/query invalid; `errors[]` lists every field (malformed PIN → 422, not counted as an attempt; the value is never echoed) |
| `NOT_FOUND` | 404 | unknown id, unknown route under `/api`, another profile's object, or a work rated outside the caller's content filter (E22–E27, E29) |
| `SETUP_REQUIRED` | 409 | no profile exists yet (any profile-requiring route) |
| `SETUP_ALREADY_DONE` | 409 | `POST /api/setup` when a profile exists |
| `PROFILE_REQUIRED` | 401 | no session cookie, or session has no profile |
| `PIN_REQUIRED` | 401 | E5 selecting a profile that `has_pin` without `pin`; or any profile/owner route on an owner session that is not PIN-unlocked (never verified, idle > `OWNER_PIN_IDLE_S`, PIN changed/reset elsewhere); body has `profile_id` |
| `PIN_INVALID` | 401 | wrong PIN (E5 select, E40 `current_pin`); body has `profile_id`, `attempts_left`; counted by the PIN guard |
| `PIN_LOCKED` | 429 | too many wrong PINs from this client or against this profile; `retry_after` (+ header); the PIN is not checked while locked |
| `OWNER_REQUIRED` | 403 | owner-only route called by another profile |
| `PROFILE_NAME_TAKEN` | 409 | case-insensitive duplicate name |
| `PROFILE_LIMIT` | 409 | more than `defaults.MAX_PROFILES` (8) |
| `CANNOT_DELETE_OWNER` | 409 | delete/demote the owner |
| `LANGUAGE_UNAVAILABLE` | 422 | requested track language not offered by the source |
| `CAPABILITY_UNAVAILABLE` | 409 | source lacks the capability (e.g. search) |
| `PROGRESS_CONFLICT` | 409 | `base_revision` ≠ stored revision; body has `current` |
| `UNIT_NOT_READABLE` | 409 | reader asked for pages/book of an `external`/`unavailable` unit or wrong kind |
| `SOURCE_DISABLED` | 409 | source disabled by the owner |
| `ROBOTS_DISALLOWED` | 409 | the request would hit a robots-disallowed path |
| `SOURCE_RATE_LIMITED` | 429 | governor cooldown or upstream 429; `retry_after` |
| `SOURCE_UNAVAILABLE` | 503 | network error/upstream 5xx, or a source whose `status = unavailable` (TLS/connect failure, O-7); `retry_after` when known |
| `CATALOG_BUILDING` | 503 | Gutenberg index not built yet; `retry_after` |
| `SOURCE_FAILED` | 502 | unexpected upstream data (parse error, off-allowlist redirect) |
| `CONTENT_TOO_LARGE` | 502 | upstream image/book over the cap |
| `BOOK_INVALID` | 502 | EPUB or PDF failed validation (bad magic, zip/page-count limits, encrypted PDF, render timeout/crash) |
| `NETWORK_NOT_TRUSTED` | 403 | peer address outside trusted networks |
| `HOST_NOT_ALLOWED` | 421 | `Host` header not allowed |
| `ORIGIN_REJECTED` | 403 | unsafe method without same-origin proof |
| `INTERNAL` | 500 | anything else (logged with a correlation id; id returned as `detail`) |

`SourceError.code` → API code mapping (implemented once in `core/errors.py`): `disabled→SOURCE_DISABLED`,
`robots_disallowed→ROBOTS_DISALLOWED`, `rate_limited→SOURCE_RATE_LIMITED`, `unavailable→SOURCE_UNAVAILABLE`,
`not_found→NOT_FOUND`, `parse_error→SOURCE_FAILED`, `forbidden_host→SOURCE_FAILED`,
`too_large→CONTENT_TOO_LARGE`, `catalog_building→CATALOG_BUILDING`, `capability→CAPABILITY_UNAVAILABLE`.

### 3.3 Endpoints

Auth column: **open** = no profile needed; **profile** = `require_profile` (for an owner session this includes
being PIN-unlocked, else `401 PIN_REQUIRED`); **owner** = `require_owner` (owner profile **and** PIN-unlocked
session, re-checked in the dependency; a member gets `403 OWNER_REQUIRED`, a locked owner session `401 PIN_REQUIRED`).
**Filter** marks routes that apply the caller's content filter (ARCHITECTURE §4.5).

| # | Method & path | Auth | Request | 2xx response | Notable errors | Pkg |
|---|---|---|---|---|---|---|
| E1 | `GET /api/health` | open | — | `{status:"ok", version, schema_version}` | — | P0 |
| E2 | `GET /api/ready` | open | — | `200 {ready:true}` / `503 {ready:false, reason}` | — | P0 |
| E3 | `POST /api/setup` | open | `SetupRequest` (owner fields + `pin`) | `201 SessionState` (owner created with `pin_hash`, session cookie set, session PIN-unlocked) | SETUP_ALREADY_DONE, VALIDATION_FAILED (missing/malformed `pin`) | P1 |
| E4 | `GET /api/session` | open | — | `SessionState` (`profile: null, locked_profile_id: <owner>` when the owner session needs its PIN) | — | P1 |
| E5 | `PUT /api/session` | open | `SessionSelect` | `SessionState` (+ cookie if new). Owner target: `pin` verified → `pin_verified_at = now`. Other target: no PIN, `pin_verified_at` cleared. Re-selecting the owner on an already unlocked owner session needs no PIN | SETUP_REQUIRED, NOT_FOUND, PIN_REQUIRED, PIN_INVALID, PIN_LOCKED, VALIDATION_FAILED | P1 |
| E6 | `DELETE /api/session` | open | — | `204` | — | P1 |
| E7 | `GET /api/profiles` | open | — | `ProfileList` | — | P1 |
| E8 | `POST /api/profiles` | owner | `ProfileCreate` | `201 Profile` | PROFILE_NAME_TAKEN, PROFILE_LIMIT | P1 |
| E9 | `PATCH /api/profiles/{id}` | owner | `ProfileUpdate` | `Profile` | NOT_FOUND, PROFILE_NAME_TAKEN | P1 |
| E10 | `DELETE /api/profiles/{id}` | owner | — | `204` (cascades personal data; sessions → no profile) | CANNOT_DELETE_OWNER, NOT_FOUND | P1 |
| E11 | `GET /api/me` · `PATCH /api/me` | profile | — · `ProfileUpdate` | `Profile` | PROFILE_NAME_TAKEN | P1 |
| E12 | `GET /api/me/settings` · `PATCH /api/me/settings` | profile | — · partial `ProfileSettings` without `content_filter` | `ProfileSettings` (incl. read-only `content_filter`) | VALIDATION_FAILED (incl. any `content_filter` in the body) | P1 |
| E13 | `GET /api/shelf?view=&q=&sort=` | profile, filter | `view` ∈ all\|reading\|completed\|favorites (default all); `q` ≤ 100; `sort` ∈ recent\|title\|added (default recent) | `ShelfList` (works rated outside the filter are hidden, not deleted) | — | P1 |
| E14 | `GET /api/shelf/{work_id}` | profile | — | `ShelfEntryState` | NOT_FOUND (work) | P1 |
| E15 | `PUT /api/shelf/{work_id}` | profile | `{}` | `201 ShelfEntry` new / `200` existing | NOT_FOUND (work) | P1 |
| E16 | `PATCH /api/shelf/{work_id}` | profile | `ShelfPatch` | `ShelfEntry` | NOT_FOUND (not on shelf) | P1 |
| E17 | `DELETE /api/shelf/{work_id}` | profile | — | `204` (progress untouched, INV-10) | — (idempotent) | P1 |
| E18 | `GET /api/sources` | profile | — | `SourceList` | — | P2a |
| E19 | `PATCH /api/sources/{id}` | owner | `SourcePatch` | `SourceInfo` | NOT_FOUND, VALIDATION_FAILED (incl. a `content_ratings` source setting — ratings are per profile now) | P2a |
| E20 | `GET /api/sources/{id}/search?q=&page=&lang=` | profile, filter | `q` 1–200 chars (or ≤ 2 000 when it is an `https` URL); `page` 1–50 (default 1); `lang` repeatable | `SearchPage` (MangaDex: `contentRating[]` = caller's filter upstream; results outside it dropped; `next_page` unchanged). A `q` that is a work URL on one of the source's own hosts → that one work, `resolved_from_url: true`; a URL on any other host → 422. Answers are cached in memory for `SEARCH_CACHE_TTL_S` keyed by (source, normalised q, page, langs, filter) | SOURCE_*, CAPABILITY_UNAVAILABLE, CATALOG_BUILDING, ROBOTS_DISALLOWED | P2a |
| E21 | `POST /api/sources/gutenberg/catalog/rebuild` | owner | — | `202 {status:"building"}` | — | P2a |
| E22 | `POST /api/works/resolve` | profile, filter | `ResolveRequest` | `ResolveResponse` (`201` if created) | NOT_FOUND (rated outside the filter; nothing created), LANGUAGE_UNAVAILABLE, SOURCE_* | P2a |
| E23 | `GET /api/works/{id}` | profile, filter | — | `WorkDetail` | NOT_FOUND (incl. outside the filter) | P2a |
| E24 | `GET /api/works/{id}/languages` | profile, filter | — | `WorkLanguages` | NOT_FOUND (outside the filter), SOURCE_* | P2a |
| E25 | `POST /api/works/{id}/tracks` | profile, filter | `TrackCreate` | `201 Track` / `200` existing | NOT_FOUND (outside the filter), LANGUAGE_UNAVAILABLE | P2a |
| E26 | `GET /api/tracks/{id}/units` | profile, filter (work of the track) | — | `UnitList` (auto-refresh if never fetched or older than `CATALOG_STALE_AFTER_S`; on failure stored units + `refresh_error`; if nothing stored, the error as problem). A progressive source (3asq) answers as soon as the first batch is stored, with `catalog.refreshing = true`; the refresh continues at INTERACTIVE for its first `CATALOG_INTERACTIVE_PAGES` pages, then BACKGROUND; one refresh per track at a time (single-flight) | SOURCE_* | P2a |
| E27 | `POST /api/tracks/{id}/refresh` | profile, filter | — | `UnitList` | NOT_FOUND (outside the filter), SOURCE_* | P2a |
| E28 | `GET /api/covers/{cover_id}` | profile | — | image bytes | NOT_FOUND, SOURCE_* | P2a |
| E29 | `GET /api/reader/units/{id}` | profile, filter | — | `ReaderContext` (side effect: warms the unit at PREFETCH — descriptor + first 2 pages, or the EPUB + first spine item; never blocks the response) | NOT_FOUND (incl. a work outside the filter) | P3 |
| E30 | `GET /api/reader/units/{id}/pages` | profile | — | `PageList` (from the descriptor cache when present; side effect: schedules the rest of the chapter at AHEAD and the next unit at PREFETCH). For `page_source = 'pdf'`: `202 BookPreparing` until the PDF is in the `books` cache (the download is started at VIEW by the first call, single-flight), then `PageList` with `aspect` per page | UNIT_NOT_READABLE, BOOK_INVALID, SOURCE_*, CONTENT_TOO_LARGE | P3 (PDF rendering P3b) |
| E31 | `GET /api/reader/units/{id}/pages/{index}?v=&hint=` | profile | `v` = `PageList.version` (a stale `v` still serves the current version); `hint` ∈ `view`\|`near`\|`ahead` (default `view`) → VIEW/NEAR/AHEAD | image bytes (PDF: a JPEG rendered by the P3b worker pool on miss) | NOT_FOUND (index), SOURCE_*, CONTENT_TOO_LARGE, BOOK_INVALID | P3 (PDF rendering P3b) |
| E32 | `GET /api/reader/units/{id}/book` | profile | — | `BookManifest`; `202 BookPreparing` while the EPUB downloads | UNIT_NOT_READABLE, BOOK_INVALID, SOURCE_* | P3 |
| E33 | `GET /api/reader/units/{id}/book/spine/{index}` | profile | — | sanitized XHTML document (sanitized once, then served from `book_html`; side effect: neighbours sanitized at PREFETCH) | NOT_FOUND | P3 |
| E34 | `GET /api/reader/units/{id}/book/res/{path}` | profile | — | image bytes from the EPUB | NOT_FOUND | P3 |
| E35 | `GET /api/progress/units/{id}` | profile | — | `Progress` (`revision:0`, `state:"unread"` if none) | NOT_FOUND (unit) | P3 |
| E36 | `PUT /api/progress/units/{id}` | profile | `ProgressWrite` | `Progress` | PROGRESS_CONFLICT, VALIDATION_FAILED | P3 |
| E37 | `POST /api/progress/units/{id}/read` | profile | `MarkRead` | `Progress` (no CAS: explicit user action) | NOT_FOUND | P3 |
| E38 | `GET /api/progress/works/{id}` | profile | — | `WorkProgress` | NOT_FOUND (work) | P3 |
| E39 | `GET /api/progress/continue?limit=` | profile, filter | `limit` 1–50 (default 20) | `ContinueList` (works outside the filter hidden) | — | P3 |
| E40 | `PUT /api/me/pin` | owner | `PinChange` | `204`; this session stays unlocked (`pin_verified_at = now`), every other owner session is locked (`pin_verified_at = NULL`, SessionStore invalidated) | PIN_INVALID (`current_pin` wrong; counted), PIN_LOCKED, VALIDATION_FAILED | P1 |
| E41 | `GET /api/profiles/{id}/content-filter` | owner | — | `ContentFilter` (stored or default) | NOT_FOUND | P1 |
| E42 | `PUT /api/profiles/{id}/content-filter` | owner | `ContentFilter` | `ContentFilter` (normalised: deduplicated, canonical order); any profile incl. the owner's own | NOT_FOUND, VALIDATION_FAILED (empty list, unknown rating, unknown source key) | P1 |

Binary responses (E28, E31, E34): correct `Content-Type` from the validated image, `X-Content-Type-Options:
nosniff`, `Content-Security-Policy: sandbox; default-src 'none'`, `Cache-Control: private,
max-age=604800, immutable` for covers and pages (page URLs are versioned, so `immutable` is safe). E31 and E33
also send `X-OneShelf-Cache: ram|disk|miss` (which tier answered) and `Server-Timing: wait;dur=<ms>,
fetch;dur=<ms>, check;dur=<ms>, disk;dur=<ms>`. Cache hits are served from bytes (`Response`), not `FileResponse`. E33: `text/html; charset=utf-8`,
`Content-Security-Policy: sandbox allow-same-origin; default-src 'none'; img-src 'self'; style-src
'unsafe-inline'; frame-ancestors 'self'`, `X-Frame-Options: SAMEORIGIN`, `Cache-Control: private, max-age=3600`.

---

## 4. Backend internal contracts

### 4.1 Config, DB, app (P0)

```python
# oneshelf/config.py
@dataclass(frozen=True)
class Config:
    data_dir: Path
    cache_dir_override: Path | None = None     # ONESHELF_CACHE_DIR (recommended: the second HDD, ARCHITECTURE §8.4/§12)
    ram_cache_bytes: int = defaults.RAM_CACHE_MAX_BYTES   # ONESHELF_RAM_CACHE_MIB × 2**20; 0 disables the RAM tier
    bind: str = "0.0.0.0"
    port: int = 8420
    trusted_networks: tuple[IPv4Network | IPv6Network, ...] = defaults.TRUSTED_NETWORKS
    allowed_hosts: tuple[str, ...] = ()
    fake_sources: bool = False
    web_dir: Path | None = None
    http_trust_env: bool = False
    log_level: str = "INFO"
    @classmethod
    def from_env(cls, env: Mapping[str, str] = os.environ) -> "Config": ...   # ONESHELF_* (see ARCHITECTURE §12)
    # There is NO pin field and no ONESHELF_*PIN* variable (ARCHITECTURE §4.4, P-8).
    @property
    def db_path(self) -> Path: ...         # data_dir / "oneshelf.db"
    @property
    def cache_dir(self) -> Path: ...       # cache_dir_override or data_dir / "cache"
    @property
    def snapshots_dir(self) -> Path: ...   # data_dir / "snapshots"
    @property
    def sources_dir(self) -> Path: ...     # data_dir / "sources"

# oneshelf/db/connection.py
def connect(db_path: Path) -> sqlite3.Connection        # isolation_level=None, row_factory=sqlite3.Row,
                                                        # WAL, synchronous=FULL (kept on the HDD, ARCHITECTURE §5.2),
                                                        # foreign_keys=ON, busy_timeout=5000;
                                                        # reads pragmas back and raises if any did not apply
class LazyConnection:   # what get_conn yields: connects on first attribute use, so a request answered from the
                        # SessionStore memo + RAM tier opens no connection at all (P-7); closes if opened
@contextmanager
def transaction(conn: sqlite3.Connection) -> Iterator[sqlite3.Connection]   # BEGIN IMMEDIATE / COMMIT / ROLLBACK

# oneshelf/db/migrate.py
def migrate(db_path: Path, snapshots_dir: Path) -> int   # returns schema version; snapshot before applying to non-empty DB
def schema_version(conn: sqlite3.Connection) -> int

# oneshelf/app.py
def create_app(config: Config, *, registry: SourceRegistry | None = None) -> FastAPI
#  lifespan: mkdirs → migrate → registry = registry or sources.registry.build_registry(config)
#            → registry.sync_from_db(conn) → app.state.{config, registry, caches, sessions (SessionStore)}
#            → caches: one MemCache(config.ram_cache_bytes) shared by the RAM-tier namespaces; DiskCache indexes
#              rebuilt by a background thread (lookups work by path meanwhile; /api/ready does not wait)
#            → app.state.fetcher = reader.fetcher.ReaderFetcher(...)   (P0 stub; P3 implements)
#            → app.state.pin_guard = profiles.pin_guard.PinGuard()    (P0 stub; P1 implements)
#            → start cache sweeper, reader.verify, SessionStore activity flusher, reader.warm.warm_on_start (P3)
#            shutdown: sessions.flush(), fetcher.close(), registry.close() (pooled clients)
#  middleware order (outermost first): TrustedNetwork, HostGuard, OriginCheck
#  routers: system, profiles, shelf, sources, works, covers, reader, progress (all under /api)
#  then SPA from config.web_dir if set (index.html fallback for non-/api GETs); /api/* unknown → NOT_FOUND problem

# app.state.caches
@dataclass
class Caches:
    mem: MemCache           # the RAM tier, config.ram_cache_bytes (shared; written only through the DiskCaches below + book_res)
    pages: DiskCache        # cache_dir/pages,        defaults.CACHE_PAGES_MAX_BYTES,       mem=mem, ns='pages'
    descriptors: DiskCache  # cache_dir/descriptors,  defaults.CACHE_DESCRIPTORS_MAX_BYTES, mem=mem, ns='descriptors'
    books: DiskCache        # cache_dir/books,        defaults.CACHE_BOOKS_MAX_BYTES,       mem=None (disk only)
    book_html: DiskCache    # cache_dir/book_html,    defaults.CACHE_BOOK_HTML_MAX_BYTES,   mem=mem, ns='book_html'
    covers: DiskCache       # cache_dir/covers,       defaults.CACHE_COVERS_MAX_BYTES,      mem=mem, ns='covers'
    # E34 book images use mem directly with ns='book_res' (RAM only; P3 is its only writer)
```

```python
# oneshelf/core/memcache.py  (the RAM tier, ARCHITECTURE §8.4; thread-safe; OrderedDict + one lock; no I/O)
class MemCache:
    def __init__(self, max_bytes: int, *, max_item_bytes: int = defaults.RAM_CACHE_MAX_ITEM_BYTES): ...
    def get(self, ns: str, key: str) -> MemEntry | None     # move-to-end; counts hit/miss per ns; max_bytes == 0 → always None
    def put(self, ns: str, key: str, data: bytes, media_type: str) -> None   # not admitted if len(data) > max_item_bytes;
                                                            # replaces an existing entry; evicts LRU until total ≤ max_bytes
    def discard(self, ns: str, key: str) -> None
    def stats(self) -> MemStats                             # bytes, items, hits, misses, evictions — per ns and total
@dataclass(frozen=True)
class MemEntry: data: bytes; media_type: str

# oneshelf/core/diskcache.py  (the disk tier on the HDD; thread-safe; files written temp + rename, no fsync — the cache
#   is disposable; file name = sha256(key) sharded ab/cd/<hash>; lookups go by path, so they work before the
#   in-memory index (sizes + LRU order, for eviction) has been rebuilt by the background scan; last-access kept in
#   memory and flushed to file mtimes by sweep() — only touched entries, sorted by path — never one disk/DB write
#   per hit; a hit does no network and no database access, a RAM-tier hit also no disk access — P-7)
class DiskCache:
    def __init__(self, root: Path, max_bytes: int, *, mem: MemCache | None = None, ns: str = "",
                 min_age_s: int = defaults.CACHE_MIN_AGE_BEFORE_EVICT_S): ...
    def start_index_scan(self) -> threading.Thread        # background rebuild of the eviction index (directory order)
    def get(self, key: str) -> CachedFile | None          # RAM tier first (tier='ram', data set); else the file: read it
                                                          # once, promote into mem, return tier='disk' with data set;
                                                          # touches last-access in memory; key = any string
    def contains(self, key: str) -> bool                  # RAM or disk, no touch, no read (used for PageList.cached)
    def get_json(self, key: str) -> Any | None; def put_json(self, key: str, value: Any) -> CachedFile
    def evict(self, key: str) -> None                     # both tiers; used by reader.verify on a failed full decode
    def put_bytes(self, key: str, data: bytes, media_type: str) -> CachedFile   # write-through: mem + disk; returns data set
    def put_file(self, key: str, src: Path, media_type: str) -> CachedFile   # moves src into the cache (disk; mem only if
                                                          # ≤ max_item_bytes and the namespace has a mem tier)
    def path_for_new(self, key: str) -> Path              # a temp path inside root for streaming writes (then put_file)
    def sweep(self) -> int                                # disk: evict LRU until ≤ max_bytes, skipping entries younger
                                                          # than min_age; returns bytes freed (the RAM tier evicts itself)
@dataclass(frozen=True)
class CachedFile:
    path: Path; media_type: str; size: int
    tier: Literal["ram", "disk"] = "disk"                 # which tier answered (→ X-OneShelf-Cache)
    data: bytes | None = None                             # bytes in hand (RAM hit, promoted disk hit, fresh put); serve these
    disk_ms: float = 0.0                                  # time spent reading the file (→ Server-Timing disk)

# oneshelf/core/errors.py
class ApiError(Exception):
    def __init__(self, status: int, code: str, detail: str, *, headers: Mapping[str, str] | None = None, **extra: Any): ...
def install_error_handlers(app: FastAPI) -> None   # ApiError, RequestValidationError, SourceError, StarletteHTTPException, Exception

# oneshelf/core/imagecheck.py  (hot path; NO Image.verify()/load(); target < 5 ms for any allowed image)
@dataclass(frozen=True)
class ImageInfo: media_type: str; width: int; height: int
def check_image(data: bytes, *, max_bytes: int) -> ImageInfo
    # 1. len(data) ≤ max_bytes else SourceError("too_large")
    # 2. magic bytes → JPEG (FF D8 FF) / PNG (89 50 4E 47 0D 0A 1A 0A) / GIF (GIF87a|GIF89a) / WebP (RIFF....WEBP);
    #    anything else (SVG, HTML, XML, empty) → SourceError("parse_error")
    # 3. Image.open(BytesIO(data)) reads the header only; img.format must agree with the magic
    # 4. 1 ≤ width, height ≤ IMAGE_MAX_SIDE and width*height ≤ IMAGE_MAX_PIXELS else "too_large"
    #    (Image.MAX_IMAGE_PIXELS set from IMAGE_MAX_PIXELS at import; DecompressionBombWarning/Error → "too_large")
    # 5. trailer: JPEG ends FF D9 (≤ 32 trailing 0x00 allowed); PNG last chunk IEND; GIF ends 3B;
    #    WebP RIFF size + 8 == len(data) → else "parse_error" (truncated)
def full_decode_ok(path: Path) -> bool   # off the hot path only (reader/verify.py, covers sweep): open + load()

# oneshelf/core/text.py
def normalize_key(text: str) -> str   # NFKC, casefold, strip Arabic tashkeel + tatweel, unify أ/إ/آ/ٱ→ا, ى→ي,
                                      # Arabic-Indic and Persian digits → ASCII, collapse whitespace. Keys only, never display.
```

### 4.2 Profiles and request identity (P0 reads, P1 writes)

```python
# oneshelf/profiles/models.py
@dataclass(frozen=True)
class ProfileRow:
    id: str; name: str; avatar: str; color: str; is_owner: bool; has_pin: bool; ui_language: str
    created_at: str; updated_at: str                     # pin_hash is never loaded into ProfileRow (P-8)
@dataclass(frozen=True)
class SessionView:                                       # what current_profile works from
    token_hash: str; profile: ProfileRow | None; pin_verified_at: str | None
    last_seen_at: str                                    # from the DB; SessionStore overlays newer in-memory activity

# oneshelf/profiles/session_repo.py  (P0; SQL + the in-memory SessionStore, ARCHITECTURE §4.2)
def hash_token(token: str) -> str                                   # sha256 hex
def load_session(conn, token_hash: str) -> SessionView | None       # one SELECT joining profiles; no write
def count_profiles(conn) -> int
def flush_activity(conn, touches: Mapping[str, str]) -> None        # UPDATE sessions SET last_seen_at for many rows, ONE transaction
class SessionStore:
    def __init__(self, db_path: Path, *, now=clock.now,   # wall clock (UTC datetime), injectable in tests
                 memo_ttl_s=defaults.SESSION_MEMO_TTL_S, flush_every_s=defaults.SESSION_TOUCH_INTERVAL_S): ...
    def resolve(self, token: str, conn_factory) -> SessionView | None
        # memo hit (age ≤ memo_ttl_s) → no DB; miss → load_session via conn_factory(); records activity in memory
    def is_unlocked(self, view: SessionView) -> bool
        # view.profile.has_pin is False → True; else pin_verified_at set AND (now − last activity) ≤ OWNER_PIN_IDLE_S,
        # where last activity = max(in-memory activity time, view.last_seen_at). Pure; no I/O.
    def invalidate(self, token_hash: str) -> None; def invalidate_profile(self, profile_id: str) -> None
        # called by P1 after every session/profile/PIN write; a separate process (the reset CLI) relies on memo_ttl_s
    def start_flusher(self) -> threading.Thread                    # every flush_every_s: flush_activity(dirty touches)
    def flush(self) -> None                                         # also at shutdown

# oneshelf/profiles/settings_repo.py  (P0; read side of the content filter — P1 writes the row via profiles/repo.py)
def get_content_filter(conn, profile_id: str) -> ContentFilter      # stored 'content_filter' or PROFILE_CONTENT_FILTER_DEFAULT
def allowed_ratings(conn, profile_id: str, rating_scheme: str | None) -> frozenset[str] | None
    # rating_scheme from registry.info(source).rating_scheme; None scheme (e.g. gutenberg) → None → no filtering

# oneshelf/api/deps.py  (P0)
SESSION_COOKIE = "oneshelf_session"
def get_config(request: Request) -> Config
def get_conn(request: Request) -> Iterator[LazyConnection]          # connects on first use; closed after the request
def get_registry(request: Request) -> SourceRegistry
def get_caches(request: Request) -> Caches
def get_fetcher(request: Request) -> ReaderFetcher                  # app.state.fetcher (P3 implements the class)
def get_sessions(request: Request) -> SessionStore
def get_pin_guard(request: Request) -> PinGuard                     # app.state.pin_guard (P1 implements the class)
def client_address(request: Request) -> str                         # ASGI peer host (the PIN guard's per-client key)
def current_session(request, conn = Depends(get_conn)) -> SessionView | None   # never raises PIN_REQUIRED; used by
                                                    # the open routes E4–E6, which report the lock instead
def current_profile(request: Request, conn = Depends(get_conn)) -> ProfileRow | None
    # session resolved through SessionStore; an owner session that is not is_unlocked → ApiError(401, PIN_REQUIRED,
    # profile_id=owner id) — so a locked owner session can use no profile route at all
def require_profile(...) -> ProfileRow          # none exist → SETUP_REQUIRED; no/unknown session → PROFILE_REQUIRED;
                                                # locked owner session → PIN_REQUIRED
def require_owner(session = Depends(current_session), profile = Depends(require_profile)) -> ProfileRow
    # not is_owner → 403 OWNER_REQUIRED; re-checks SessionStore.is_unlocked (defence in depth) → 401 PIN_REQUIRED
def set_session_cookie(response: Response, token: str, *, secure: bool) -> None
def clear_session_cookie(response: Response) -> None
```

P0 implements `profiles/pin.py` (pure hashing, shared by factories, P1 and the CLI). P1 implements
`profiles/repo.py` (all SQL), `profiles/service.py`, `profiles/pin_guard.py` and `oneshelf/cli.py`:

```python
# repo
def list_profiles(conn) -> list[ProfileRow]
def get_profile(conn, profile_id: str) -> ProfileRow | None
def insert_profile(conn, *, name, avatar, color, ui_language, is_owner: bool,
                   pin_hash: str | None = None) -> ProfileRow  # IntegrityError on name → PROFILE_NAME_TAKEN in service
def update_profile(conn, profile_id: str, **fields) -> ProfileRow  # never pin_hash, never is_owner
def delete_profile(conn, profile_id: str) -> None
def get_pin_hash(conn, profile_id: str) -> str | None               # the only reader of pin_hash
def set_pin_hash(conn, profile_id: str, pin_hash: str) -> None      # the only writer after insert (E40, CLI)
def create_session(conn, token_hash: str, profile_id: str | None, client_label: str | None,
                   pin_verified_at: str | None) -> None
def set_session_profile(conn, token_hash: str, profile_id: str | None, client_label: str | None,
                        pin_verified_at: str | None) -> None
def lock_owner_sessions(conn, owner_id: str, *, except_token_hash: str | None) -> list[str]   # pin_verified_at = NULL; returns hashes
def get_settings(conn, profile_id: str) -> dict[str, Any]           # raw stored keys
def put_settings(conn, profile_id: str, values: Mapping[str, Any]) -> None   # incl. 'content_filter' (owner path only)
# pin.py  (P0; pure; no I/O)
def normalize_pin(raw: str) -> str             # Arabic-Indic/Persian digits → ASCII; must match ^[0-9]{4,8}$ else ValueError
                                               # (message never contains the value)
def hash_pin(pin: str) -> str                  # scrypt, 16-byte salt, params from defaults → 'scrypt$15$8$1$<salt>$<hash>'
def verify_pin(pin: str, stored: str) -> bool  # hmac.compare_digest
def needs_rehash(stored: str) -> bool          # params differ from defaults
# pin_guard.py  (in memory; thread-safe; injectable clock)
class PinGuard:
    def check(self, profile_id: str, client: str, pin_hash_now: str) -> None
        # raises ApiError(429, PIN_LOCKED, retry_after=…, profile_id=…) if the client key or the profile key is locked;
        # if pin_hash_now differs from the hash seen at the last attempt (changed/reset), first clears the profile key
    def failure(self, profile_id: str, client: str) -> int    # records; returns attempts_left; may start a lockout
                                                              # (PIN_LOCKOUT_S doubling per consecutive lockout, ≤ PIN_LOCKOUT_MAX_S)
    def success(self, profile_id: str, client: str) -> None   # clears both keys and their escalation
# service
def setup_owner(conn, data: SetupRequest) -> tuple[ProfileRow, str]   # (owner, new session token); race-safe in one
    # BEGIN IMMEDIATE: refuse if any profile exists; insert owner with hash_pin(normalize_pin(pin)); session with
    # pin_verified_at = now
def select_profile(conn, guard: PinGuard, sessions: SessionStore, token: str | None, profile_id: str,
                   client_label: str | None, pin: SecretStr | None, client: str) -> tuple[ProfileRow, str]
    # returns token (new if None/unknown). Target has_pin: already-unlocked same profile → no PIN needed; else
    # pin missing → PIN_REQUIRED; guard.check → verify (scrypt runs only after check passes) → failure → PIN_INVALID
    # (attempts_left) / success → pin_verified_at = now (+ rehash if needs_rehash). Target without PIN →
    # pin_verified_at = NULL. Always sessions.invalidate(token_hash).
def change_owner_pin(conn, guard, sessions, owner: ProfileRow, token: str, data: PinChange, client: str) -> None
    # guard.check → verify current (failure → PIN_INVALID) → set_pin_hash(new) → lock_owner_sessions(except this)
    # → this session pin_verified_at = now → sessions.invalidate_profile(owner.id)
def effective_settings(conn, profile: ProfileRow) -> ProfileSettings   # defaults (by ui_language) deep-merged with
                                                                      # stored; content_filter via settings_repo
def patch_settings(conn, profile: ProfileRow, patch: dict[str, Any]) -> ProfileSettings   # 'content_filter' → 422
def set_content_filter(conn, profile_id: str, value: ContentFilter) -> ContentFilter      # owner route only (E42)
# cli.py
def main(argv: Sequence[str] | None = None) -> int     # `python -m oneshelf.cli reset-owner-pin`; argparse with NO pin option
def reset_owner_pin(config: Config, *, read_pin: Callable[[str], str] = getpass.getpass,
                    is_tty: Callable[[], bool] = sys.stdin.isatty) -> None
    # refuses non-TTY stdin and a database without an owner; asks twice (must match, normalize_pin); one transaction:
    # set_pin_hash + lock_owner_sessions(except None); prints what happened and how lockouts clear; never prints the PIN
```

### 4.3 Catalogue rows (P0 reads, P2a writes)

```python
# oneshelf/library/catalog_read.py  (P0)
@dataclass(frozen=True)
class WorkRow:  id; title; original_title; content_type; creator; description; content_rating: str | None; created_at; updated_at
@dataclass(frozen=True)
class TrackRow: id; work_id; source_id; source_key; language; title; source_url; cover_url;
                reading_direction: str; catalog_fetched_at: str | None; catalog_complete: bool; created_at; updated_at
@dataclass(frozen=True)
class UnitRow:  id; track_id; source_key; title; number; volume; unit_type; source_order: float; published_at;
                availability; external_url; groups: tuple[str, ...]; page_count: int | None;
                first_seen_at; last_seen_at; missing_since: str | None
def get_work(conn, work_id: str) -> WorkRow | None
def list_tracks(conn, work_id: str) -> list[TrackRow]                 # created_at order
def get_track(conn, track_id: str) -> TrackRow | None
def get_unit(conn, unit_id: str) -> UnitRow | None
def list_units(conn, track_id: str) -> list[UnitRow]                  # ORDER BY source_order, id
def count_units(conn, track_id: str) -> int
def cover_id_for(source_id: str, url: str) -> str                    # sha256(f"{source_id}\n{url}")[:32]
def effective_direction(track_direction: str, content_type: str) -> Direction
    # 'auto' → manga: 'rtl'; manhwa|manhua: 'vertical'; everything else 'ltr'; explicit values pass through
def rating_allowed(rating: str | None, allowed: frozenset[str] | None) -> bool
    # None rating (unrated) or None allowed (source not filtered) → True; else rating in allowed (ARCHITECTURE §4.5)
def rating_sql(allowed: frozenset[str] | None, alias: str = 'w') -> tuple[str, list[str]]
    # SQL fragment + params for list queries, e.g. "(w.content_rating IS NULL OR w.content_rating IN (?,?))";
    # ('1=1', []) when allowed is None. Used by shelf_repo (P1) and progress continue (P3).

# oneshelf/api/schemas.py also provides converters (P0):
def work_summary(row: WorkRow, cover_id: str | None) -> WorkSummary
def track_schema(row: TrackRow, content_type: str, unit_count: int) -> Track
def unit_schema(row: UnitRow) -> Unit
def profile_schema(row: ProfileRow) -> Profile
```

A work's `cover_id` is the cover of its first track that has one.

P2a implements `library/catalog_write.py`:

```python
def find_track(conn, source_id: str, source_key: str, language: str) -> TrackRow | None
def find_work_for_source_key(conn, source_id: str, source_key: str) -> str | None   # work_id of any track with that key
def insert_work(conn, meta: WorkMeta) -> WorkRow                     # search_key = normalize_key(title + ' ' + original_title);
                                                                     # content_rating = meta.content_rating
def update_work_from_meta(conn, work_id: str, meta: WorkMeta) -> None   # also refreshes content_rating
def insert_track(conn, work_id: str, source_id: str, meta: WorkMeta, language: str) -> TrackRow
def apply_catalog(conn, track_id: str, result: CatalogResult, *, fetched_at: str) -> ApplyStats
    # upsert by (track_id, source_key); source_order = position in result.units (0, 1, 2, …)
    # result.complete: units absent from result get missing_since = fetched_at (if NULL); present ones get NULL;
    #                  track.catalog_complete = 1
    # not complete:    upsert only; NEVER sets missing_since; catalog_complete = 0         (INV-1, INV-5)
    # stopped_early:   upsert only; NEVER sets missing_since; catalog_complete unchanged; existing units keep
    #                  their source_order; units of result.units not stored before (still holding a provisional
    #                  negative order from upsert_batch) get max(stored order) + 1, + 2, … in result order —
    #                  new chapters go at the reading-order end
    # always: catalog_fetched_at = fetched_at, last_seen_at for present units
def upsert_batch(conn, track_id: str, batch: Sequence[UnitMeta], *, first_position: int, newest_first: bool,
                 seen_at: str) -> int
    # progressive refresh: upsert one listing page; source_order = -(first_position + i) when newest_first
    # (provisional, renumbered by the final apply_catalog), else first_position + i; never touches missing_since
    # or catalog_complete; returns the number of source_keys not seen before
def register_cover(conn, source_id: str, url: str) -> str            # INSERT OR IGNORE covers row; returns cover id
def get_cover(conn, cover_id: str) -> CoverRow | None
def touch_cover(conn, cover_id: str, *, fetched: CachedFile) -> None   # only after a (re)fetch; a cover cache hit writes nothing (HDD, P-7)
```

### 4.4 Sources (P0 contract, P2a/P2b implementation)

```python
# oneshelf/sources/base.py  (P0, verbatim contract)
class Priority(IntEnum):          # lower value = served first (ARCHITECTURE §7.2)
    VIEW = 0          # the page / spine item on screen
    NEAR = 1          # next 2–3 pages and the previous one
    INTERACTIVE = 2   # user waiting on search, work, catalogue, cover
    AHEAD = 3         # rest of the open chapter
    PREFETCH = 4      # next chapter, unit behind the work screen's Start/Continue, neighbouring spine items
    BACKGROUND = 5    # catalogue builds, at-home reports, sweeps

RESERVED_FOR = Priority.INTERACTIVE   # priorities <= this may use the reserved last slot/token of a class

class Ticket:
    """Thread-safe holder of a request's current priority; may only be raised (lower value), never lowered."""
    def __init__(self, priority: Priority): ...
    @property
    def priority(self) -> Priority: ...
    def raise_to(self, priority: Priority) -> None: ...   # no-op if already higher; wakes governor waiters to re-sort
    @staticmethod
    def of(p: "Priority | Ticket") -> "Ticket": ...

@dataclass(frozen=True)
class HostClass:
    name: str                          # 'api', 'athome', 'nodes', 'uploads', 'report', 'gutenberg', ...
    hosts: tuple[str, ...]             # exact host or '*.suffix' (same matching as the egress allowlist)
    path_prefix: str | None = None     # e.g. '/at-home/server/'; a request is charged to EVERY matching class
    exclude_prefixes: tuple[str, ...] = ()   # paths that do NOT match this class (3asq 'site' excludes '/wp-content/uploads/')
    rate_per_s: float = 1.0; burst: int = 1; concurrency: int = 1
    per_host: bool = False             # True: each concrete host gets its own bucket + semaphore
    min_priority: Priority = Priority.VIEW   # e.g. 'report' declares BACKGROUND: nothing more urgent may use it

Capability = Literal["search", "work", "catalog", "pages", "book_file"]
SourceErrorCode = Literal["disabled", "robots_disallowed", "rate_limited", "unavailable", "not_found",
                          "parse_error", "too_large", "forbidden_host", "catalog_building", "capability"]

class SourceError(Exception):
    def __init__(self, code: SourceErrorCode, detail: str = "", *, retry_after: float | None = None): ...
    code: SourceErrorCode; detail: str; retry_after: float | None

@dataclass(frozen=True)
class SourceInfo:
    id: str; name: str; kinds: tuple[str, ...]; languages: tuple[str, ...] | None
    capabilities: frozenset[Capability]; homepage_url: str; attribution: str
    default_settings: Mapping[str, Any]
    rating_scheme: str | None = None     # key into ContentFilter: 'mangadex' (MangaDex and FakeAdapter); None = unrated (Gutenberg, 3asq, Noor Book)
    progressive_catalog: bool = False    # True: list_units reports batches through `progress` (3asq)

@dataclass(frozen=True)
class Listing:
    source_key: str; title: str
    alt_titles: tuple[str, ...] = (); description: str | None = None; creator: str | None = None
    content_type: str = "unknown"; original_language: str | None = None
    languages: tuple[str, ...] = (); cover_url: str | None = None; source_url: str | None = None
    content_rating: str | None = None    # 'safe'|'suggestive'|'erotica'|'pornographic' as the source rates it; None = unrated

@dataclass(frozen=True)
class SearchResult:
    items: tuple[Listing, ...]; next_page: int | None

@dataclass(frozen=True)
class WorkMeta(Listing):
    reading_direction: Literal["auto", "ltr", "rtl", "vertical"] = "auto"

@dataclass(frozen=True)
class UnitMeta:
    source_key: str
    title: str | None = None; number: str | None = None; volume: str | None = None
    unit_type: Literal["chapter", "one_shot", "special", "other"] = "chapter"
    published_at: str | None = None
    availability: Literal["available", "external", "unavailable", "unknown"] = "unknown"
    external_url: str | None = None; groups: tuple[str, ...] = (); page_count: int | None = None

@dataclass(frozen=True)
class CatalogResult:
    units: tuple[UnitMeta, ...]          # in the source's reading order
    complete: bool                       # True only if every page of the listing was read successfully
    stopped_early: bool = False          # the catalogue service asked a progressive listing to stop (nothing failed)

@dataclass(frozen=True)
class PageDescriptor:                  # persistable; NO expiring URLs (those stay inside the adapter)
    unit_key: str
    version: str                       # changes when the source re-uploads the unit (MangaDex: chapter hash)
    quality: str                       # 'data' | 'data-saver' for MangaDex; 'orig' elsewhere
    items: tuple[str, ...]             # opaque per-page keys in reading order (MangaDex: file names)
    fetched_at: str
    @property
    def count(self) -> int: ...
    def to_json(self) -> dict[str, Any]: ...; @classmethod
    def from_json(cls, d: Mapping[str, Any]) -> "PageDescriptor": ...

@dataclass(frozen=True)
class FileRef:
    url: str; format: Literal["epub", "pdf"]; size_hint: int | None = None

@dataclass(frozen=True)
class FetchedImage:
    data: bytes; media_type: str         # adapter does not validate pixels; the reader/cover services do

class SourceAdapter(Protocol):
    info: SourceInfo
    host_classes: tuple[HostClass, ...]                                       # checked against defaults caps at startup
    def configure(self, settings: Mapping[str, Any]) -> None: ...            # ValueError on invalid settings
    def search(self, query: str, page: int, *, languages: Sequence[str],
               content_ratings: Sequence[str] | None = None) -> SearchResult: ...
        # content_ratings = the caller's filter for this source (None → adapter default; unrated sources ignore it)
    def get_work(self, source_key: str) -> WorkMeta: ...
    def list_units(self, source_key: str, language: str, *, ticket: Ticket | None = None,
                   progress: Callable[[Sequence[UnitMeta]], bool] | None = None) -> CatalogResult: ...
        # progressive adapters call progress(batch) after each listing page; a False return means "stop now"
        # (the adapter returns what it has with stopped_early=True, complete=False), in the source's order (3asq: newest
        # page first); the final CatalogResult still holds every unit in reading order. The adapter uses `ticket`
        # (INTERACTIVE) for the first CATALOG_INTERACTIVE_PAGES listing pages and its own Ticket(BACKGROUND) for
        # the rest (tickets are never lowered)
    def resolve_url(self, url: str) -> str | None: ...
        # pure parsing, no network: a work URL on one of this adapter's own hosts → source_key; anything else → None
    def page_descriptor(self, unit_key: str, *, ticket: Ticket) -> PageDescriptor: ...   # uses configured data_saver
    def fetch_page(self, unit_key: str, desc: PageDescriptor, index: int, *, ticket: Ticket) -> FetchedImage: ...
        # may refresh its own expiring URLs; raises SourceError("not_found") if desc.version is gone upstream
    def book_file(self, unit_key: str) -> FileRef: ...
    def fetch_book(self, ref: FileRef, dest: Path, *, max_bytes: int, ticket: Ticket) -> int: ...
    def fetch_cover(self, url: str, *, ticket: Ticket) -> FetchedImage: ...
    def close(self) -> None: ...                                              # release pooled clients
    def status(self) -> tuple[Literal["ok", "unavailable"], str | None]: ...  # last reachability verdict + short reason
    # Methods for capabilities not in info.capabilities raise SourceError("capability").

class HttpClientLike(Protocol):
    # The only network surface an adapter sees. sources/http.py SourceHttp implements it for real;
    # tests/fakes/source_http.py FakeSourceHttp implements it from recorded fixtures (no network, records calls).
    def get_json(self, url: str, *, priority: Priority | Ticket) -> Any: ...
    def get_text(self, url: str, *, priority: Priority | Ticket, accept: str,
                 headers: Mapping[str, str] = ...) -> str: ...
    def get_bytes(self, url: str, *, priority: Priority | Ticket, max_bytes: int,
                  headers: Mapping[str, str] = ...) -> FetchResult: ...
    def post_form(self, url: str, data: Mapping[str, str], *, priority: Priority | Ticket, accept: str,
                  headers: Mapping[str, str] = ..., idempotent: bool = False) -> str: ...
    def post_json(self, url: str, body: Any, *, priority: Priority | Ticket) -> None: ...
    def download(self, url: str, dest: Path, *, priority: Priority | Ticket, max_bytes: int,
                 on_progress: Callable[[int, int | None], None] | None = None) -> int: ...
    def last_transport_error(self) -> str | None: ...   # e.g. "tls" / "connect" / None — feeds adapter.status()
    # Non-fetch methods (search, get_work, list_units, book_file) run at INTERACTIVE unless told otherwise.

class SourceRegistry(Protocol):
    def ids(self) -> list[str]: ...
    def info(self, source_id: str) -> SourceInfo: ...                 # KeyError if unknown
    def is_enabled(self, source_id: str) -> bool: ...
    def settings(self, source_id: str) -> Mapping[str, Any]: ...      # defaults merged with stored
    def get(self, source_id: str) -> SourceAdapter: ...               # SourceError("disabled") if disabled; KeyError if unknown
    def sync_from_db(self, conn: sqlite3.Connection) -> None: ...     # insert missing `sources` rows; load enabled + settings; configure adapters
    def apply(self, conn: sqlite3.Connection, source_id: str, *, enabled: bool | None,
              settings: Mapping[str, Any] | None) -> None: ...        # validate via configure(), persist, update memory
    def close(self) -> None: ...                                      # closes every adapter
```

- `sources/registry_core.py` (P0): `class SimpleRegistry(SourceRegistry)` over a list of adapters — the only
  registry implementation; P2a/P2b do not write another. Its SQL lives in `sources/sources_repo.py` (P0):
  `list_sources(conn)`, `ensure_source(conn, source_id, default_settings)`, `update_source(conn, source_id, *,
  enabled, settings)`.
- `sources/fake.py` (P0): `class FakeAdapter` — id `fake`, all capabilities, no network. Data:
  - Content ratings (for filter tests; `rating_scheme = 'mangadex'`): `fake-manga` is `safe`; `fake-ecchi` "Fake Ecchi" (manga, `en`, rating
    `erotica`, one available chapter of 3 pages) exists only to be filtered out by default; books are unrated (`None`).
    `search(..., content_ratings=…)` drops listings whose rating is not in the list and records the list it got.
  - `fake-manga` "Fake Manga / مانغا تجريبية" (manga, languages `ar`,`en`): chapters `1`, `2`, `2` (second
    upload, group "Group B"), `3` (`external`, `external_url`), `4`; groups "Group A" on 1, 2, 4. Each available
    chapter has 6 pages, generated with Pillow as 600×900 PNGs showing chapter and page number (generated once
    and memoised, so generation cost never shows up in speed tests). Descriptor version = `"v1"`.
  - Speed hooks: `FakeAdapter(latency_s: float = 0.0, host_classes=…)` sleeps `latency_s` inside every fetch
    *while holding its governor slot* (a real `sources.governor.Governor` built from its `host_classes`;
    real clock by default, clock/sleep injectable);
    `calls: list[tuple[str, str, int | None, Priority]]` records (method, unit_key, index, priority at start);
    `started: threading.Event` per call for ordering assertions; `offline()` makes every method raise
    `SourceError("unavailable")` (used to prove cache hits need no network).
  - `fake-book` "A Fake Book" (book, `en`, one `one_shot` unit, EPUB with 3 spine items, nav TOC, one PNG image).
  - `fake-kitab` "كتاب تجريبي" (book, `ar`, one unit, RTL EPUB with 2 spine items).
  - Search is case-insensitive substring over titles via `normalize_key`, 2 results per page.
  - Test hook `fail_next(method: str, error: SourceError)` makes the next call of that method raise.
  - `fake-long` "Fake Long Series" (manga, `ar`, 120 chapters; `progressive_catalog = True`): `list_units` reports
    3 batches (50, 50, 20, newest first, like 3asq) through `progress`, sleeping `catalog_latency_s` between
    batches; `fail_catalog_after(n)` makes batch n+1 raise (incomplete catalogue → INV-1 tests).
  - `fake-pdf` "كتاب PDF تجريبي" (book, `ar`, one `one_shot` unit; `book_file` → `FileRef(format="pdf")`): a
    12-page PDF generated with Pillow (`Image.save(..., "PDF", save_all=True)`, pages of alternating
    portrait/landscape size so `aspect` differs) — no extra dependency; `fetch_book` reports progress through
    a fake download that can be paused (`hold_download()`/`release_download()`) to test `202 preparing`.
  - `set_status("unavailable", "tls")` makes `status()` report unreachable and every method raise
    `SourceError("unavailable")` (Noor Book O-7 path in the UI and API).
  - `resolve_url` accepts `https://fake.test/works/{source_key}`.
- Covers keep using `fetch_cover` at INTERACTIVE (search results) or PREFETCH (shelf thumbnails not yet
  visible).
- `sources/registry.py`: `def build_registry(config: Config) -> SourceRegistry`. P0 stub returns
  `SimpleRegistry([FakeAdapter()] if config.fake_sources else [])`; P2a replaces it to add
  `MangaDexAdapter`, `GutenbergAdapter`, `ThreeAsqAdapter` and `NoorBookAdapter` (the last two imported from
  P0's stubs until P2b replaces them; the stubs report `status() = ("unavailable", "not implemented")` and
  raise `SourceError("disabled")`), plus `FakeAdapter` when `fake_sources`. Registration order =
  `SOURCE_ORDER` (E18 lists in it; the search screen re-orders per DESIGN.md §7).
- `tests/fakes/source_http.py` (P0): `FakeSourceHttp(routes: Mapping[tuple[str, str], FakeResponse], *,
  classes: Sequence[HostClass] = ())` implements `HttpClientLike`. Routes are keyed by (method, URL with
  query, exact match); a `FakeResponse` is a fixture path or bytes + status + media type + optional headers;
  an unmatched request raises `AssertionError` naming the URL (so a test can never silently hit the
  network). It records `calls: list[FakeCall(method, url, data, headers, priority, host_classes)]`, where
  `host_classes` are the names `Governor.classes_for` would charge — adapter tests assert budgets and
  priorities without a real governor. `fail(url, SourceError | "tls")` simulates errors incl. a TLS failure
  for `last_transport_error()`.

The governor is shared by every adapter and by the fake used in P3's speed tests, so P0 implements it
(logic + tests); P2a/P2b only declare budgets and call it:

```python
# sources/governor.py  (P0)
class Governor:   # one per adapter; built from adapter.host_classes
    def __init__(self, classes: Sequence[HostClass], *, clock=time.monotonic, sleep=time.sleep): ...
    def classes_for(self, url: httpx.URL) -> list[str]          # every matching class (host + path_prefix, minus exclude_prefixes)
    @contextmanager
    def slot(self, url: httpx.URL, ticket: Ticket) -> Iterator[None]
        # acquires, for EVERY matching class (per concrete host when per_host): one token + one concurrency slot.
        # Waiters are ordered by ticket.priority (re-read on every wake-up, so Ticket.raise_to re-sorts) then age.
        # Reservation: a ticket with priority > RESERVED_FOR (AHEAD, PREFETCH, BACKGROUND) may not take the last
        # free slot nor the last token of a class (classes with concurrency 1 / burst 1 reserve nothing but still
        # order by priority). A class with min_priority rejects more urgent tickets (programming error → assert).
        # Waiting longer than GOVERNOR_MAX_WAIT_S[priority] → SourceError("rate_limited", retry_after=…).
    def cool_down(self, url: httpx.URL, seconds: float) -> None   # applies to the class(es) the URL matched
    def clamp_rate(self, host: str, min_interval_s: float) -> None
        # robots Crawl-delay: every class matching `host` gets rate_per_s = min(declared, 1/min_interval_s) and
        # burst 1 until cleared; never raises a declared budget; clamp_rate(host, 0) clears
    def snapshot(self) -> dict[str, ClassState]                    # tokens, in_use, waiters by priority (tests, logs)
def check_caps(adapter_id: str, classes: Sequence[HostClass]) -> None   # declared budget > defaults cap → ValueError at startup
```

P2a internal design (required; P2b uses `SourceHttp` exactly as written here):

```python
# sources/policy.py
@dataclass(frozen=True)
class EgressPolicy:
    allowed_hosts: tuple[str, ...]        # 'api.mangadex.org', '*.mangadex.network' (suffix match, not apex)
    def check_url(self, url: str) -> httpx.URL          # raises SourceError("forbidden_host")
    def check_resolved(self, host: str) -> None         # getaddrinfo; any non-global address → forbidden_host;
                                                        # a passing result is cached per host for DNS_CHECK_TTL_S
                                                        # (failures are not cached)

# sources/robots.py
class RobotsGate:
    def __init__(self, pool: ClientPool, *, ua_token: str, ttl_s: int, clock=...): ...
    def check(self, url: httpx.URL, ticket: Ticket) -> None   # raises SourceError("robots_disallowed"); cached → no I/O
    # 2xx text/plain: parse with protego; 404/410: allow all; 401/403/429, non-text body (challenge HTML),
    # other 4xx, 5xx, network/timeout: disallow all, retry after ROBOTS_FAILURE_RETRY_S (stricter than RFC 9309
    # for 401/403/429 on purpose, ARCHITECTURE §7.2). Fetching robots.txt itself uses the URL's class budgets.
    # Crawl-delay for our token (else '*') → governor.clamp_rate(host, delay) whenever the file is (re)parsed.
    # The check is by path and applies to every method (a POST to a disallowed path is refused like a GET).

# sources/http.py
class ClientPool:   # one long-lived httpx.Client per host; created lazily; thread-safe
    def __init__(self, config: Config, *, transport: httpx.BaseTransport | None = None): ...
    def client_for(self, host: str, *, max_connections: int) -> httpx.Client
        # http2=defaults.HTTP2_ENABLED (h2 installed; HTTP/1.1 keep-alive when the server does not offer h2 in ALPN),
        # limits=httpx.Limits(max_connections=max_connections, max_keepalive_connections=max_connections,
        # keepalive_expiry=HTTP_KEEPALIVE_EXPIRY_S), timeouts from defaults, trust_env=config.http_trust_env,
        # no cookies, follow_redirects=False, User-Agent=USER_AGENT
    def close(self) -> None

class SourceHttp(HttpClientLike):
    def __init__(self, *, source_id: str, pool: ClientPool, policy: EgressPolicy, robots: RobotsGate, governor: Governor): ...
    def get_json(self, url: str, *, priority: Priority | Ticket) -> Any
    def get_text(self, url: str, *, priority: Priority | Ticket, accept: str) -> str
    def get_bytes(self, url: str, *, priority: Priority | Ticket, max_bytes: int,
                  headers: Mapping[str, str] = {}) -> FetchResult   # bytes, media_type, http_version, elapsed_ms, x_cache
    def post_json(self, url: str, body: Any, *, priority: Priority | Ticket) -> None   # only for at-home reports
    def post_form(self, url: str, data: Mapping[str, str], *, priority: Priority | Ticket, accept: str,
                  headers: Mapping[str, str] = {}, idempotent: bool = False) -> str
        # application/x-www-form-urlencoded; same checks as GET incl. robots by path; retried like a GET only
        # when idempotent=True (3asq ajax/chapters is a read: idempotent)
    def download(self, url: str, dest: Path, *, priority: Priority | Ticket, max_bytes: int,
                 on_progress: Callable[[int, int | None], None] | None = None) -> int
    def last_transport_error(self) -> str | None   # 'tls' | 'connect' | 'timeout' | None (last request's failure class)
    # Allowed extra headers are a fixed allowlist: Accept, Accept-Language, Referer (must be on the adapter's own
    # allowlist), X-Requested-With. User-Agent, Cookie, Sec-*, and any client-hint header are rejected (P-10).
    # every call: policy.check_url → policy.check_resolved (cached) → robots.check (cached) → governor.slot(url,
    # ticket) → pooled client request with follow_redirects=False; manual redirects (≤5) re-run the whole check
    # per hop; 429/503 → cool_down(Retry-After) and SourceError rate_limited/unavailable; 404 → not_found; other
    # 4xx/5xx → unavailable; retries: up to HTTP_RETRY_ATTEMPTS with full-jitter backoff for network errors and
    # 5xx on GETs only, each retry re-acquiring a governor slot. Response bodies are read with the size cap
    # enforced while streaming.
```

Tests inject `httpx.MockTransport` through `ClientPool(transport=…)`; robots fixtures included.

### 4.5 Reader and progress (P3)

```python
# reader/navigation.py
def neighbours(units: Sequence[UnitRow], current_id: str) -> tuple[str | None, str | None]
    # Only units with availability in (available, unknown, external) and missing_since IS NULL are candidates.
    # next: scan forward in order; skip units with the same non-null `number` as the current unit (duplicate
    # uploads of one chapter); among consecutive candidates sharing the next distinct number, prefer one whose
    # groups intersect the current unit's groups, else the first. prev: symmetric, scanning backward.
    # Never compares numbers numerically (INV-24).

# reader/fetcher.py  — the only path from the reader to adapters for pages, descriptors and EPUB files
@dataclass(frozen=True)
class UnitRef: unit_id: str; source_id: str; unit_key: str; quality: str   # resolved once from the DB by service.py
class ReaderFetcher:
    def __init__(self, registry: SourceRegistry, caches: Caches, *, workers: int = defaults.READER_FETCH_WORKERS,
                 clock=time.monotonic): ...
    def descriptor(self, unit: UnitRef, priority: Priority) -> PageDescriptor
        # descriptors cache hit → return (no adapter call); else single-flight adapter.page_descriptor; store
    def page(self, unit: UnitRef, desc: PageDescriptor, index: int, priority: Priority, *, timeout_s: float) -> CachedFile
        # cache hit (RAM tier, else disk tier promoted to RAM) → return at once with data set. Else join the in-flight task for the key and ticket.raise_to(priority), or enqueue;
        # wait ≤ timeout_s. Task: adapter.fetch_page → core.imagecheck.check_image → caches.pages.put_bytes
        # (write-through RAM + disk) → verify.enqueue(key); the waiter is answered with the bytes in hand. If the
        # adapter says the version is gone: drop the descriptor, refetch it once.
    def book(self, unit: UnitRef, priority: Priority, *, timeout_s: float) -> CachedFile   # EPUB or PDF file, single-flight
    def book_state(self, unit: UnitRef) -> BookState   # 'cached' | 'downloading'(received, total) | 'absent' | 'failed'(code)
        # never blocks; E30/E32 use it to answer 202 BookPreparing while the single-flight download runs at VIEW
    def schedule(self, unit: UnitRef, jobs: Sequence[Job]) -> None   # fire-and-forget prefetch jobs (planner)
    def forget(self, unit_id: str) -> int                            # drop queued (not started) AHEAD/PREFETCH jobs
    def stats(self) -> FetcherStats                                  # queue depth by priority, in-flight, hits/misses
    def close(self) -> None
    # Workers take the highest-priority, oldest task; a queued job older than PREFETCH_TASK_TTL_S is dropped
    # unprompted; the queue holds ≤ PREFETCH_QUEUE_MAX jobs (oldest lowest-priority dropped first). A VIEW/NEAR
    # task never waits for a *worker*: workers > the largest class concurrency, and one worker is reserved for
    # priorities ≤ RESERVED_FOR (same rule as the governor).

# reader/pdf_types.py  (P0, contract; P3 consumes, P3b implements)
@dataclass(frozen=True)
class PdfInfo: version: str; page_count: int; aspects: tuple[float, ...]   # width/height per page
class PdfError(Exception): code: Literal["encrypted", "invalid", "too_many_pages", "timeout", "crashed"]
class PdfRenderer(Protocol):
    def info(self, path: Path) -> PdfInfo: ...                     # one worker call; raises PdfError
    def render(self, path: Path, index: int, *, width_px: int, priority: Priority) -> bytes: ...
        # JPEG bytes; raises PdfError; the caller still runs core.imagecheck on them
    def close(self) -> None: ...
# P0 provides `FakePdfRenderer` in the same module: info from Pillow-generated fixture metadata, render returns
# a generated JPEG after an injectable delay, records calls (P3's tests use it; P3b's tests use the real one).

# reader/pdf.py  (P3b)  class PoolPdfRenderer(PdfRenderer): a bounded pool of PDF_RENDER_WORKERS spawned
#   processes running reader/pdf_worker.py; a job queue ordered by Priority (VIEW/NEAR first, one worker
#   reserved for priority <= RESERVED_FOR like the fetcher); per-job wall timeout PDF_PAGE_TIMEOUT_S → kill +
#   respawn + PdfError("timeout"); a worker exiting abnormally → PdfError("crashed") and respawn.
# reader/pdf_worker.py  (P3b)  the child: applies RLIMIT_AS = PDF_WORKER_MEM_BYTES and RLIMIT_CPU before
#   importing pypdfium2; reads jobs (path, index, width) from a pipe; opens the file read-only; refuses a PDF
#   that needs a password (PdfError("encrypted")) or has > PDF_MAX_PAGES pages; renders with pypdfium2 at the
#   scale that gives width_px (height capped at PDF_MAX_HEIGHT_PX), converts with Pillow to RGB JPEG quality
#   PDF_JPEG_QUALITY; never opens a socket, never writes a file.

# reader/prefetch.py  — pure planning, no I/O (unit-testable)
def on_context(unit: UnitRef, kind: str) -> list[Job]               # E29: descriptor + first 2 pages, or book + spine 0, at PREFETCH
def on_page_list(unit: UnitRef, desc: PageDescriptor, cached: Set[int], next_unit: UnitRef | None) -> list[Job]
    # rest of the chapter at AHEAD (reading order, skipping cached); next unit's descriptor + first
    # NEXT_UNIT_WARM_PAGES pages at PREFETCH
def on_view(unit: UnitRef, desc: PageDescriptor, index: int, cached: Set[int]) -> list[Job]
    # k+1..k+READER_NEAR_PAGES and k-1 at NEAR; AHEAD re-ordered to start at k
def on_spine(unit: UnitRef, index: int, spine_count: int) -> list[Job]   # i+1, i-1 sanitize at PREFETCH

# reader/warm.py  — one-shot RAM warm-up after a restart (ARCHITECTURE §8.2); disk → RAM only, never the network
def warm_on_start(db_path: Path, caches: Caches) -> threading.Thread
    # BACKGROUND thread: for each profile, its first RAM_WARM_ON_START_UNITS continue targets (progress repo read);
    # promote descriptor + saved page ±2 (pages) or manifest + saved spine item (EPUB) if present on disk;
    # reads sorted by cache path; skips anything absent; stops after RAM_WARM_MAX_BYTES

# reader/verify.py  — off the hot path
class Verifier:   # one BACKGROUND thread, os.nice(10), ≤ VERIFY_PER_S images per second
    def enqueue(self, cache_key: str) -> None; def close(self) -> None
    # reads the bytes from the RAM tier when present (no extra HDD read), else the file;
    # core.imagecheck.full_decode_ok false → caches.pages.evict(key) (both tiers) + log (WARNING, no URL query strings)

# reader/service.py
def context(conn, registry, fetcher, profile: ProfileRow, unit_id: str) -> ReaderContext   # + fetcher.schedule(on_context(...));
    # NOT_FOUND if the unit's work is outside the profile's content filter (settings_repo.allowed_ratings + rating_allowed)
def page_list(conn, registry, fetcher, caches, unit_id: str) -> PageList | BookPreparing   # + schedule(on_page_list(...))
    # page_source 'pdf': book_state → 202 BookPreparing until cached; then renderer.info (cached in descriptors as
    # desc:{unit_id}:pdf) → PageList with aspects; pages are then fetched like images except that the "fetch" is
    # renderer.render on the cached file (key page:{unit_id}:{version}:pdf{PDF_RENDER_WIDTH}:{index})
def page(conn, fetcher, unit_id: str, index: int, hint: Literal["view","near","ahead"]) -> tuple[CachedFile, PageTiming]
def book_manifest(conn, registry, fetcher, caches, unit_id: str) -> BookManifest     # manifest JSON cached in book_html
def book_spine(conn, registry, fetcher, caches, unit_id: str, index: int) -> CachedFile   # sanitized once, then RAM/disk
def book_resource(conn, registry, fetcher, caches, unit_id: str, path: str) -> CachedFile  # RAM tier ns 'book_res'
# The unit row lookup (one indexed SELECT) is the only DB access on the page path; it is memoised per unit
# for PAGE_UNIT_MEMO_TTL_S, and the session lookup is memoised by SessionStore, so a cache-hit page request
# opens no database connection at all (P-7). Routers serve CachedFile.data with Response(...), never FileResponse.

# progress/service.py
class ProgressConflict(Exception): current: Progress
def get(conn, profile_id: str, unit_id: str) -> Progress
def write(conn, profile_id: str, unit_id: str, data: ProgressWrite) -> Progress
def mark(conn, profile_id: str, unit_id: str, read: bool) -> Progress
def work_progress(conn, profile_id: str, work_id: str) -> WorkProgress
def continue_items(conn, profile_id: str, limit: int, *, allowed: frozenset[str] | None) -> list[ContinueItem]
    # works outside `allowed` (catalog_read.rating_sql) are skipped; the router passes allowed_ratings(conn, profile.id,
    # 'mangadex') — the only rating scheme in phase 1, so every non-NULL works.content_rating belongs to it
```

### 4.6 Defaults (P0, `settings/defaults.py`; nothing else may hard-code these)

```
MAX_PROFILES = 8
SESSION_COOKIE_MAX_AGE_S = 400 * 86400
SESSION_TOUCH_INTERVAL_S = 600   # activity flush period (one background transaction); never a write per request
SESSION_MEMO_TTL_S = 30          # SessionStore memo; bounds how long another process's session change (reset CLI) takes to apply
# owner PIN (ARCHITECTURE §4.4, owner answer O-3). There is NO default PIN anywhere.
PIN_MIN_DIGITS = 4; PIN_MAX_DIGITS = 8
PIN_SCRYPT_LOG2_N = 15; PIN_SCRYPT_R = 8; PIN_SCRYPT_P = 1; PIN_SCRYPT_DKLEN = 32; PIN_SALT_BYTES = 16
PIN_SCRYPT_MAXMEM = 64 MiB
OWNER_PIN_IDLE_S = 12 * 3600     # owner session re-prompts after 12 h without activity
PIN_MAX_FAILURES_PER_CLIENT = 5; PIN_MAX_FAILURES_PER_PROFILE = 10; PIN_FAILURE_WINDOW_S = 900
PIN_LOCKOUT_S = 300; PIN_LOCKOUT_MAX_S = 3600   # doubles per consecutive lockout of the same key, capped
# content filter (ARCHITECTURE §4.5, owner answer O-1)
CONTENT_RATINGS = ("safe", "suggestive", "erotica", "pornographic")   # canonical order
PROFILE_CONTENT_FILTER_DEFAULT = {"mangadex": ["safe", "suggestive"]}  # every profile, the owner included
TRUSTED_NETWORKS = 127.0.0.0/8, ::1/128, 10.0.0.0/8, 172.16.0.0/12, 192.168.0.0/16, fc00::/7, fe80::/10
    (Tailscale's 100.64.0.0/10 is deliberately NOT included; it is added by configuration in phase 8)
CATALOG_STALE_AFTER_S = 3600; WORK_LANGUAGES_TTL_S = 3600
CATALOG_INTERACTIVE_PAGES = 2     # progressive refresh: first N listing pages at INTERACTIVE, the rest at BACKGROUND
CATALOG_FULL_REFRESH_S = 7 * 86400   # progressive sources: a full listing at least weekly; otherwise stop early
CATALOG_POLL_INTERVAL_MS = 2000   # mirrored in the SPA: re-poll E26 while catalog.refreshing
SEARCH_CACHE_TTL_S = 600; SEARCH_CACHE_MAX_ENTRIES = 500   # in-memory only; never persisted
# RAM tier (ARCHITECTURE §8.4, owner answer O-2: HDD only, 64 GB RAM)
RAM_CACHE_MAX_BYTES = 2 GiB      # overridden by ONESHELF_RAM_CACHE_MIB; 0 disables
RAM_CACHE_MAX_ITEM_BYTES = 16 MiB
RAM_WARM_ON_START_UNITS = 3; RAM_WARM_MAX_BYTES = 256 MiB
# disk tier (HDD)
CACHE_PAGES_MAX_BYTES = 20 GiB; CACHE_DESCRIPTORS_MAX_BYTES = 64 MiB; CACHE_BOOKS_MAX_BYTES = 10 GiB   # 2 TB of HDD; PDFs are large
CACHE_BOOK_HTML_MAX_BYTES = 512 MiB; CACHE_COVERS_MAX_BYTES = 500 MiB
CACHE_MIN_AGE_BEFORE_EVICT_S = 600; CACHE_SWEEP_INTERVAL_S = 900
PAGE_MAX_BYTES = 25 MiB; COVER_MAX_BYTES = 5 MiB; IMAGE_MAX_PIXELS = 60_000_000; IMAGE_MAX_SIDE = 20_000
# reader speed (ARCHITECTURE §8.2, §8.6)
READER_FETCH_WORKERS = 8; READER_NEAR_PAGES = 3; NEXT_UNIT_WARM_PAGES = 3; CONTEXT_WARM_PAGES = 2
PREFETCH_TASK_TTL_S = 120; PREFETCH_QUEUE_MAX = 300; PAGE_UNIT_MEMO_TTL_S = 300; VERIFY_PER_S = 4
READER_CLIENT_PRELOAD_AHEAD = 3; READER_CLIENT_PRELOAD_BEHIND = 1; READER_CLIENT_MAX_INFLIGHT = 3   # mirrored in the SPA
SANITIZER_VERSION = 1; EPUB_OPEN_HANDLES = 4
TARGET_FIRST_PAGE_COLD_S = 2.0; TARGET_CACHED_OPEN_MS = 150; TARGET_DISK_OPEN_MS = 400            # S-1, S-2/S-3 (RAM), S-6 (HDD); tests/bench
TARGET_FIRST_PAGE_COLD_3ASQ_S = 2.5                                                                # S-1a (median)
TARGET_PDF_DISK_OPEN_MS = 400; TARGET_PDF_RAM_OPEN_MS = 150; TARGET_PDF_RENDER_OVERHEAD_S = 1.0    # S-7
BOOK_MAX_BYTES = 200 MiB; EPUB_MAX_ENTRIES = 10_000; EPUB_MAX_UNCOMPRESSED = 1 GiB; EPUB_MAX_RATIO = 100
# PDF (ARCHITECTURE §8.3a)
PDF_MAX_BYTES = 300 MiB; PDF_MAX_PAGES = 3000; PDF_RENDER_WORKERS = 2   # ONESHELF_PDF_RENDER_WORKERS overrides
PDF_RENDER_WIDTH = 1600; PDF_MAX_HEIGHT_PX = 4800; PDF_JPEG_QUALITY = 82; PDF_AHEAD_PAGES = 10
PDF_PAGE_TIMEOUT_S = 20; PDF_WORKER_MEM_BYTES = 1 GiB; PDF_WORKER_CPU_S = 60; PDF_RENDERER_VERSION = 1
READ_THRESHOLD = 0.97; CONTINUE_LIMIT = 20
HTTP_CONNECT_TIMEOUT_S = 10; HTTP_READ_TIMEOUT_S = 30; HTTP_MAX_REDIRECTS = 5; HTTP_MAX_JSON_BYTES = 10 MiB
HTTP_RETRY_ATTEMPTS = 3; HTTP_KEEPALIVE_EXPIRY_S = 90; DNS_CHECK_TTL_S = 60
HTTP2_ENABLED = True   # kill switch: False → HTTP/1.1 keep-alive only (if h2 misbehaves with a host)
GOVERNOR_MAX_WAIT_S = {VIEW: 20, NEAR: 30, INTERACTIVE: 15, AHEAD: 120, PREFETCH: 120, BACKGROUND: 300}
ROBOTS_TTL_S = 86400; ROBOTS_FAILURE_RETRY_S = 3600
USER_AGENT = "OneShelf/2.0 (self-hosted personal reader; +https://github.com/IPurplel/oneshelf-v2)"
ROBOTS_UA_TOKEN = "OneShelf"
# host-class budgets (ARCHITECTURE §7.3). Each is also the CAP: an adapter declaring more fails at startup.
# MangaDex figures are believed, not yet verified (open item O-4); P2a/P2b may lower them, raising needs the lead.
# A robots Crawl-delay clamps them further at runtime (Governor.clamp_rate).
MANGADEX_CLASSES = {
  "api":     {rate_per_s: 4,     burst: 4, concurrency: 3},                       # api.mangadex.org (docs: ~5 req/s/IP)
  "athome":  {rate_per_s: 40/60, burst: 3, concurrency: 2},                       # /at-home/server/ (docs: 40/min); also charged to "api"
  "nodes":   {rate_per_s: 8,     burst: 8, concurrency: 4, per_host: True},       # *.mangadex.network, per node
  "uploads": {rate_per_s: 8,     burst: 8, concurrency: 4},                       # uploads.mangadex.org
  "report":  {rate_per_s: 2,     burst: 2, concurrency: 1, min_priority: BACKGROUND},  # api.mangadex.network, if required
}
MANGADEX_FEED_PAGE = 500; ATHOME_BASEURL_TTL_S = 600; ATHOME_REPORT_QUEUE_MAX = 200
GUTENBERG_CLASSES = {"gutenberg": {rate_per_s: 0.5, burst: 1, concurrency: 1}}   # www.gutenberg.org
GUTENBERG_CATALOG_MAX_AGE_S = 7 * 86400
# 3asq (ARCHITECTURE §7.3; v1 used 20/min, concurrency 1 for everything; verify robots/Crawl-delay first, O-9)
THREEASQ_HOSTS = ("3asq.online",)
THREEASQ_CLASSES = {
  "site":    {rate_per_s: 1/3, burst: 3, concurrency: 2, exclude_prefixes: ("/wp-content/uploads/",)},  # HTML, search, ajax/chapters
  "uploads": {rate_per_s: 2,   burst: 4, concurrency: 2, path_prefix: "/wp-content/uploads/"},        # page images, covers
}
THREEASQ_CHAPTERS_PER_PAGE = 50; THREEASQ_MAX_LIST_PAGES = 100   # safety stop (5 000 chapters)
# Noor Book (ARCHITECTURE §7.3; transport O-7, PDF path O-10, robots O-9)
NOORBOOK_HOSTS = ("www.noor-book.com",)          # + the PDF file host once O-10 names it (lead PR)
NOORBOOK_CLASSES = {
  "site":   {rate_per_s: 0.5, burst: 2, concurrency: 2, exclude_prefixes: ("/publice/",)},
  "covers": {rate_per_s: 2,   burst: 4, concurrency: 2, path_prefix: "/publice/"},
  "files":  {rate_per_s: 0.2, burst: 1, concurrency: 1},           # hosts filled in by the O-10 lead PR; empty = no PDF reading
}
FAKE_CLASSES = {"fake": {rate_per_s: 1000, burst: 1000, concurrency: 2}}          # tests override
SOURCE_DEFAULT_SETTINGS = {"mangadex": {"data_saver": False}, "gutenberg": {}, "3asq": {}, "noorbook": {}, "fake": {}}   # ratings are per profile now (O-1)
SOURCE_ORDER = ("mangadex", "3asq", "noorbook", "gutenberg")   # registration / Settings → Sources order; the search
                                                                 # screen orders sections by the profile's first content language (DESIGN.md §7)
PROFILE_SETTINGS_DEFAULTS = {content_languages by ui_language, reader_pages {vertical, auto, width}, reader_book {light, serif, 1.0, 1.6},
                             content_filter = PROFILE_CONTENT_FILTER_DEFAULT}
```

---

## 5. Frontend internal contracts (P0-FE)

### 5.1 API client

```ts
// src/api/client.ts
export class ApiError extends Error {
  constructor(public status: number, public code: ErrorCode | 'NETWORK', public detail: string, public body: Problem | null) {}
}
export const api = {
  get<T>(path: string, opts?: { query?: Record<string, string | number | string[] | undefined>; signal?: AbortSignal }): Promise<T>;
  post<T>(path: string, body?: unknown): Promise<T>;
  put<T>(path: string, body?: unknown): Promise<T>;
  patch<T>(path: string, body?: unknown): Promise<T>;
  del(path: string): Promise<void>;
  beacon(path: string, method: 'PUT', body: unknown): void;   // fetch keepalive, errors swallowed (progress on hide)
};
// same origin, credentials: 'same-origin', JSON; non-2xx → parse problem JSON → throw ApiError; fetch failure → ApiError(0,'NETWORK')
export const coverUrl = (coverId: string) => `/api/covers/${coverId}`;
```

### 5.2 Query keys (`src/api/keys.ts`)

```ts
export const keys = {
  session: ['session'] as const,
  profiles: ['profiles'] as const,
  contentFilter: (profileId: string) => ['profiles', profileId, 'content-filter'] as const,
  me: ['me'] as const,
  meSettings: ['me', 'settings'] as const,
  sources: ['sources'] as const,
  search: (sourceId: string, q: string, page: number, langs: string[]) => ['search', sourceId, q, page, langs] as const,
  work: (workId: string) => ['work', workId] as const,
  workLanguages: (workId: string) => ['work', workId, 'languages'] as const,
  units: (trackId: string) => ['track', trackId, 'units'] as const,
  shelfAll: ['shelf'] as const,
  shelf: (view: string, q: string, sort: string) => ['shelf', 'list', view, q, sort] as const,
  shelfEntry: (workId: string) => ['shelf', 'entry', workId] as const,
  progressAll: ['progress'] as const,
  progressUnit: (unitId: string) => ['progress', 'unit', unitId] as const,
  progressWork: (workId: string) => ['progress', 'work', workId] as const,
  continue: ['progress', 'continue'] as const,
  reader: (unitId: string) => ['reader', unitId] as const,
  pages: (unitId: string) => ['reader', unitId, 'pages'] as const,
  book: (unitId: string) => ['reader', unitId, 'book'] as const,
};
```

### 5.3 Invalidation rules

| After | Invalidate |
|---|---|
| setup / session change / profile switch | `queryClient.clear()` then refetch `session` (never show one profile's cache to another) |
| profile create/update/delete | `profiles`, `me` |
| `PATCH /api/me/settings` | `meSettings` (set data from response) |
| content filter PUT (E42) | `contentFilter(id)` (set from response); if `id` is the caller's own profile also `meSettings`, every `['search']`, `shelfAll`, `continue`, `['work']` |
| owner PIN change (E40) | nothing cached changes (no PIN data is ever cached); show a confirmation |
| shelf add/patch/remove | `shelfAll` (covers lists and entries), `continue` |
| progress write/mark | `progressWork(workId)`, `continue`, `shelfAll`; set `progressUnit` from response |
| resolve / add track | `work(workId)` |
| track refresh | `units(trackId)`, `work(workId)` |
| source patch | `sources` and every `['search']` |
| select owner with PIN / unlock | as "profile switch" above (`queryClient.clear()`) |

### 5.4 i18n

```ts
// src/i18n/strings/<area>.ts — each area file:
export const en = { 'shelf.title': 'My shelf', /* ... */ } as const;
export const ar: { [K in keyof typeof en]: string } = { 'shelf.title': 'رفّي', /* ... */ };
// src/i18n/strings/index.ts merges all area files (P0 creates every area file with empty objects).
// src/i18n/index.tsx
export function I18nProvider(props: { language: UiLanguage; children: ReactNode }): JSX.Element  // sets <html lang dir>
export function useT(): {
  t(key: StringKey, vars?: Record<string, string | number>): string;   // '{name}' placeholders
  tn(base: string, count: number, vars?: Record<string, string | number>): string;  // keys base.zero|one|two|few|many|other
  lang: UiLanguage; dir: 'rtl' | 'ltr';
  formatDate(iso: Iso, style?: 'short' | 'relative'): string; formatNumber(n: number): string;
  formatBytes(n: number): string; formatPercent(fraction: number): string;
};
// All number/date formatting goes through these; Arabic uses the locale 'ar-u-nu-latn' (Western digits,
// DESIGN.md §8.3), English 'en'. Mixed-direction values (titles, numbers in Arabic sentences) are wrapped in <bdi>.
// src/i18n/errors.ts
export function errorText(error: unknown, t: ReturnType<typeof useT>['t']): string   // ApiError.code → 'errors.<CODE>'
```

Language before a profile is chosen: the last profile's language stored in `localStorage['oneshelf.ui_language']`,
else the browser language if it starts with `ar`, else `en`.

### 5.5 App shell, routes, components, test utilities

- `src/app/routes.tsx` (P0): `createBrowserRouter` with lazy routes — `/setup` → `features/profiles/SetupScreen`,
  `/profiles` → `features/profiles/ProfilePickerScreen`; inside `<RequireProfile><Shell/></RequireProfile>`:
  `/` HomeScreen, `/search` SearchScreen, `/shelf` ShelfScreen, `/works/:workId` WorkScreen, `/settings`
  SettingsScreen; `/read/:unitId` → `<RequireProfile><features/reader/ReaderRoute/></RequireProfile>` (no shell).
  Every screen file exists as a stub (`export default function X() { return <h1>X</h1> }`).
- `RequireProfile` (P0): reads `keys.session`; `setup_required` → `/setup`; `locked_profile_id` set →
  `/profiles?unlock=<locked_profile_id>&next=<path>`; no profile → `/profiles?next=<path>`; also installs a
  QueryCache/MutationCache `onError` that redirects on `PROFILE_REQUIRED`/`SETUP_REQUIRED`, and on `PIN_REQUIRED`
  to `/profiles?unlock=<body.profile_id>&next=<path>` (never for E5 itself, whose PIN errors the dialog handles).
- `src/lib/digits.ts` (P0): `normalizeDigits(s)` maps Arabic-Indic (٠-٩) and Persian (۰-۹) digits to ASCII
  (same rule as the server's `normalize_pin`); `isValidPin(s)` = 4–8 ASCII digits after normalising.
- `src/i18n/strings/errors.ts` (P0) has `PIN_REQUIRED`, `PIN_INVALID` (with `{attempts}`), `PIN_LOCKED` (with
  `{minutes}`) in `en` and `ar`.
- `Shell` (P4): stub renders `<Outlet/>`.
- Components (P0, small and accessible, built to DESIGN.md §13 with the full state matrix): `Button` (variants
  primary/secondary/quiet/danger, sizes md 44 px / sm 36 px, `loading`), `IconButton` (required `label`, Lucide
  icon at stroke 1.75), `Spinner` (only after 400 ms, DESIGN §9), `Skeleton` (static, no shimmer),
  `ErrorState({error, onRetry})`, `EmptyState({title, body, action})` (no illustration), `Cover({coverId, title,
  size: 'sm'|'md'|'lg'})` (lazy img, 2:3 box, fallback = the title in the reading face on `surface-sunk`),
  `Avatar({profile, size})`, `Dialog({open, onClose, title, description, children, initialFocus})` (focus trap,
  Esc, restores focus, `aria-describedby`), `Sheet` (bottom sheet on phones, dialog on desktop, same API as
  Dialog), `Segmented({options, value, onChange, label})`, `ProgressLine({value | null, label})` (determinate or
  indeterminate 2 px line). Nothing else is added to `src/components/` without the lead.
- `src/lib/clientId.ts` (P0): `getClientId(): string` (random UUID persisted in `localStorage['oneshelf.client_id']`),
  `getClientLabel(): string` ("Phone"/"Tablet"/"Desktop" from `navigator.userAgentData`/UA, translated at display time).
- `src/test/` (P0): `renderWithProviders(ui, { route?, path?, language?, session?: SessionState })` (QueryClient
  with retries off, router, i18n), `mockApi(routes: MockRoute[]): { calls: Call[]; restore(): void }` where
  `MockRoute = { method: 'GET'|'POST'|'PUT'|'PATCH'|'DELETE'; path: string | RegExp; status?: number; body?: unknown;
  handler?: (req: { body: unknown; url: URL }) => { status?: number; body?: unknown } }`; unmatched requests
  fail the test. `setup.ts` loads jest-dom matchers and a fake `IntersectionObserver`/`ResizeObserver`.

### 5.6 Design system files (P0-FE; binding spec: `docs/DESIGN.md`)

- `src/styles/tokens.css` — every token of DESIGN.md §3–§6 (primitives → semantic light/dark → reading themes
  paper/sepia/night → reader canvas/chrome → profile colours → type scale with `:lang(ar)` overrides → spacing,
  radius, elevation, layers → motion with the reduced-motion block). Tailwind 4 `@theme` maps utilities onto
  these variables; no other file defines a colour, size, radius, shadow or duration. Read-only for P4/P5.
- `src/styles/fonts.css` — `@font-face` from `@fontsource/ibm-plex-sans-arabic`, `@fontsource/ibm-plex-sans`,
  `@fontsource-variable/noto-naskh-arabic`, `@fontsource-variable/literata`, `arabic` + `latin` subsets only,
  `font-display: swap`; `index.html` preloads the two UI files (Plex Arabic 400 + Plex 400). Total first-load
  font bytes ≤ 350 KB (checked by a P0-FE build test).
- `src/styles/base.css` — element defaults only (body background/text from tokens, focus-visible ring,
  `::selection`, `[dir]` handling); no component styles.
- `src/styles/tokens.test.ts` — DESIGN.md §13 token test (presence per theme, WCAG contrast of every listed
  pair, reduced-motion durations, Arabic sizes ≥ Latin and ≥ 13 px).
- `frontend/scripts/check-design.mjs` — DESIGN.md §13 lint, run by `npm run lint` after Biome; each failure
  names the DESIGN.md rule. P0-FE ships it with a self-test (`scripts/check-design.test.mjs` fixtures that
  must fail and must pass).
- Theme bootstrap: an inline script in `index.html` sets `data-theme` from `localStorage` before first paint;
  `src/lib/theme.ts` (P0) exposes `useTheme()` (`system | light | dark`).

---

## 6. Work packages

### P0 — Scaffold and contracts (sequential; P0-BE ∥ P0-FE)

**Goal:** a repo where every later package only fills in files it owns, against contracts that already
compile and are already tested where they have logic.

**Skills & references:** skills `superpowers:test-driven-development` (diskcache, memcache, imagecheck,
governor, SessionStore, migrate, middleware are logic — tests first), `superpowers:verification-before-completion`,
`superpowers:requesting-code-review`; `superpowers:systematic-debugging` on any red test. References: DB
(DB-CONSTR-002/004/007, DB-TXN-007/008, DB-MIGRATION-001, DB-SEC-002), API (API-ERROR-001/002/003,
API-SEC-005/008, API-PROVIDER-001), ARCH (ARCH-APP-003, ARCH-SELFHOST-001/002/011), PERF (PERF-API-001
token bucket, PERF-CACHE-007 eviction, PERF-CACHE-008 in-process L1, PERF-MEDIA-007 avoid full decode,
PERF-CONC-002 bounded queues, PERF-DISK-002/003/010 HDD seeks, fsync cost, many small files, PERF-DB-009 group
commits); DB-STORAGE-003 (`synchronous` stays FULL);
P0-FE: **`docs/DESIGN.md` in full** (it cites its own IDs: DS-TOKEN-013, DS-PATTERN-056 token test, DS-ANTI-001/
012/018, DS-A11Y-002/003, MOT-A11Y-001, BRAND §8 Arabic/bilingual, GD-ARABIC-004/021), UX (UX-A11Y-001/003,
UX-NAV-013), PERF-FRONTEND-005 (code splitting), PERF-FRONTEND-009 (fonts).

**P0-BE deliverables**
1. `backend/pyproject.toml` (Python ≥ 3.13): runtime deps `fastapi>=0.168`, `uvicorn[standard]>=0.58`,
   `pydantic>=2.14`, `httpx[http2]>=0.29` (pulls `h2`), `protego>=0.7`, `nh3>=0.3.8`, `defusedxml>=0.7.1`,
   `pillow>=13.0`, `selectolax>=1.0.2` (3asq/Noor Book HTML, P2b), `pypdfium2>=5.15` (PDF rendering, P3b; record
   its licence in the PR — PDFium is BSD-3/Apache-2.0);
   dev group `pytest>=9.2`, `ruff>=0.17`, `mypy>=2.5`. Ruff: line length 110, rules `E,F,W,I,B,UP,SIM,S`
   (`S101` ignored in tests). Mypy: `disallow_untyped_defs`, `warn_unused_ignores`, pydantic plugin. Pytest:
   `testpaths=["tests"]`, `addopts="-q --strict-markers -m 'not live'"`, `filterwarnings=["error"]`, marker `live`.
   Commit `uv.lock`.
2. Everything in §4.1 (incl. `core/imagecheck.py`, `core/memcache.py` and the tiered `DiskCache`, `LazyConnection`),
   §4.2 (P0 parts: `ProfileRow.has_pin`, `SessionView`, `session_repo` + `SessionStore`, `settings_repo`,
   `deps.py` with the PIN-unlock rule in `current_profile`/`require_owner`, a `PinGuard` stub), §4.3 (P0
   parts, incl. `rating_allowed`/`rating_sql`), §4.4 (`base.py` with `Priority`/`Ticket`/`HostClass` incl.
   `exclude_prefixes`/`PageDescriptor`/`HttpClientLike`, `governor.py` fully implemented incl. `clamp_rate`,
   `registry_core.py`, `fake.py` with the speed hooks and `fake-long`/`fake-pdf`/`set_status`, stub
   `registry.py`, stub `threeasq.py`/`noorbook.py`/`html.py`), `tests/fakes/source_http.py` `FakeSourceHttp`,
   §4.5 `reader/pdf_types.py` with `FakePdfRenderer`, §4.6, and `api/schemas.py` with every model in §3.1 plus
   converters.
   Also `docs/source-ledger.md`: an index table (source, ledger file, robots verdict, verified-on date) and the
   per-source template (sections: identity & hosts; robots per path with the date and the exact file; limits
   and budgets; required headers; capabilities verified with bytes opened; fixture provenance; live bench
   numbers; open items).
3. Migration `0001_initial.sql` = ARCHITECTURE §5.3 verbatim (rev 3: `pin_hash` checks, `sessions.pin_verified_at`,
   `works.content_rating`).
4. Middleware (`api/middleware.py`): `TrustedNetwork`, `HostGuard`, `OriginCheck` per ARCHITECTURE §4.3.
   Peer address from the ASGI `client` only; `X-Forwarded-For` ignored in phase 1.
5. `api/system.py`: E1, E2. Static SPA serving in `app.py`.
6. Stub modules for every file owned by P1–P3 (§1): routers as `router = APIRouter()`, functions with the §4
   signatures raising `NotImplementedError`. `app.py` includes all routers.
7. `tests/conftest.py` fixtures: `config` (tmp data dir), `app` (`create_app(config,
   registry=SimpleRegistry([FakeAdapter()]))`), `client` (`TestClient` with `base_url="http://127.0.0.1"`,
   `client=("127.0.0.1", 50000)`), `conn`, `owner` / `member` (`ProfileRow`s created through factories),
   `as_profile(client, profile)` (creates a session row and sets the cookie — no dependency on P1 routes),
   `fake_registry`, `owner_pin` (random per test), `as_owner(client)` (session row with `pin_verified_at = now`).
   `tests/factories.py`: `random_pin()`, `make_profile` (owner rows get `pin.hash_pin(random_pin())`; the PIN is
   returned to the test, never stored elsewhere), `make_work(content_rating=…)`, `make_track`, `make_units`, `make_session(pin_verified_at=…)`.
   A `fast_scrypt` fixture lowers the scrypt cost for tests only (monkeypatched defaults), never in app code.
8. `__main__.py`: `python -m oneshelf` runs uvicorn with `Config.from_env()`.

**P0-BE acceptance tests**
- `tests/unit/db/test_migrate.py`: fresh DB reaches version 1; pragmas read back (`journal_mode=wal`,
  `foreign_keys=1`, `synchronous=2`); running twice is a no-op; DB with a higher version is refused; snapshot
  written before migrating a non-empty DB; owner partial unique index rejects a second owner; an owner row
  without `pin_hash` and a `pin_hash` not starting `scrypt$` are rejected by the CHECKs; a member row with
  `pin_hash NULL` is accepted; `works.content_rating` rejects values outside the four.
- `tests/unit/db/test_commit_timing.py`: records (prints, does not assert) the median time of 50 single-row
  commits with `synchronous=FULL` in the test's temp dir; P6 runs the same script on the home server's HDD and
  records the number in the ledger (ARCHITECTURE §5.2) `[PERF-DISK-001/003]`.
- `tests/unit/core/test_errors.py`: problem JSON shape and content type for ApiError, validation (all fields
  listed), SourceError mapping table §3.2 (every code), unknown `/api/x` → `NOT_FOUND` JSON, uncaught
  exception → `INTERNAL` without traceback text.
- `tests/unit/core/test_text.py`: Arabic normalisation cases (hamza forms, ى/ي, tashkeel, tatweel, digits),
  casefold, whitespace.
- `tests/unit/core/test_memcache.py`: byte cap respected after many puts (total ≤ max_bytes); LRU order (a `get`
  protects an entry); item over `max_item_bytes` not admitted; replace updates size accounting; `max_bytes=0`
  always misses; per-namespace stats; thread-safety (8 threads × 1 000 mixed ops, totals consistent); `get`
  median < 50 µs.
- `tests/unit/core/test_diskcache.py`: put/get, LRU eviction order, `min_age` protection, background index
  rebuild from disk (and `get` by path works *before* the scan finishes), sharded layout `ab/cd/<hash>`,
  concurrent puts of the same key; with a `MemCache`: put is write-through (RAM + file), a RAM hit returns
  `tier='ram'` and opens no file (patch `open`/`Path.read_bytes` to raise), a disk hit returns `tier='disk'`,
  sets `data` and promotes (second get is `ram`), `evict` removes from both tiers, `mem=None` namespaces never
  touch the RAM tier; `get` performs no write I/O (patch `os.utime`/`open` for write → not called); `sweep`
  flushes mtimes only for touched entries, in path order; `contains` does not touch or read; json round-trip;
  `cache_dir_override` respected.
- `tests/unit/profiles/test_session_store.py` (fake clocks, temp DB): memo hit does no DB access (trace
  callback); memo expires after `SESSION_MEMO_TTL_S`; `invalidate`/`invalidate_profile` force a reload;
  activity is recorded in memory and `flush` writes all dirty `last_seen_at` values in ONE transaction; no
  UPDATE happens during `resolve`; `is_unlocked`: member always true; owner false without `pin_verified_at`,
  true within `OWNER_PIN_IDLE_S` of the last activity, false after it, and activity after a restart is taken
  from `last_seen_at`.
- `tests/unit/profiles/test_pin.py`: `normalize_pin` accepts 4–8 digits and Arabic-Indic/Persian digits,
  rejects 3 and 9 digits, letters, spaces, empty, and its error message never contains the input; `hash_pin`
  format `scrypt$15$8$1$…`; two hashes of the same PIN differ (salt); `verify_pin` true/false;
  `hmac.compare_digest` used (spy); `needs_rehash` after a parameter change.
- `tests/unit/core/test_imagecheck.py` (fixtures in `tests/fixtures/images/`): JPEG/PNG/GIF/WebP accepted with
  correct size; SVG, HTML, XML, empty, PNG-with-JPEG-magic mismatch → `parse_error`; truncated JPEG and PNG →
  `parse_error`; 70 MP header (tiny file, huge declared size) and a side > `IMAGE_MAX_SIDE` → `too_large`;
  over `max_bytes` → `too_large`; `Image.Image.load` and `Image.Image.verify` are never called on the hot path
  (patched to raise); a 4 000 × 6 000 JPEG checks in < 5 ms (median of 20).
- `tests/unit/sources/test_governor.py` (fake clock): token bucket timing per class; a request charged to two
  classes (api + athome) consumes from both; `exclude_prefixes`: a 3asq `/wp-content/uploads/…` URL is charged
  to `uploads` only and `/manga/x/` to `site` only; `clamp_rate(host, 10)` limits every class on that host to one
  request per 10 s and never raises a budget; `clamp_rate(host, 0)` restores the declared budget; `per_host` buckets independent per node; priority ordering of
  waiters; `Ticket.raise_to` re-sorts a waiting ticket ahead of older lower-priority waiters; AHEAD/PREFETCH/
  BACKGROUND never take the last slot or token of a class (a VIEW ticket arriving while 30 PREFETCH tickets wait
  and all-but-one slots are busy is granted immediately); cooldown after `cool_down` honours seconds; max wait →
  `rate_limited` with `retry_after`; `check_caps` rejects a budget above the defaults; `min_priority` enforced.
- `tests/integration/test_guards.py`: peer outside trusted networks → 403 `NETWORK_NOT_TRUSTED`; bad Host →
  421; POST with foreign `Origin` → 403; POST with same `Origin` → passes; POST without Origin from loopback →
  passes, from LAN IP → 403; `require_profile` → `SETUP_REQUIRED` on empty DB, `PROFILE_REQUIRED` without
  cookie; `require_owner` → `OWNER_REQUIRED` for member (use a test-only router mounted in the test); an owner
  session row with `pin_verified_at NULL` → `401 PIN_REQUIRED` with `profile_id` on both a test-only profile
  route and a test-only owner route; the same session after `OWNER_PIN_IDLE_S` of inactivity (fake clock) →
  `PIN_REQUIRED`; an unlocked owner session passes; a request answered from the SessionStore memo opens no DB
  connection (`LazyConnection` never connects).
- `tests/integration/test_system_api.py`: E1/E2; SPA fallback serves `index.html` for `/shelf` but not for
  `/api/nope`.
- `tests/unit/core/test_fake_adapter.py`: fake data as specified; generated pages pass `check_image`; EPUB
  opens with `zipfile` and has `META-INF/container.xml`; `fail_next` works; `latency_s` is spent while holding
  a governor slot; `calls` records priority at start; `offline()` makes every method raise; descriptor
  `to_json`/`from_json` round-trip; `SimpleRegistry` enable/disable and settings persistence round-trip;
  `search(content_ratings=['safe','suggestive'])` omits `fake-ecchi`, `['erotica']` returns it; `rating_scheme`
  is `'mangadex'`; `fake-long` reports 3 batches in order and `fail_catalog_after(1)` yields `complete=False`;
  the `fake-pdf` file starts with `%PDF-` and has 12 pages; `set_status("unavailable","tls")` makes `status()` and
  every method report it; `resolve_url` parses its own URL form and rejects others.
- `tests/unit/test_fake_source_http.py`: a matched route returns the fixture; an unmatched URL raises naming
  it; `calls` records method, data, headers, priority and the class names `classes_for` charges; `fail(url,
  "tls")` sets `last_transport_error()`; a `User-Agent`/`Cookie`/`Sec-*` header passed by an adapter is
  rejected exactly like `SourceHttp` (P-10).
- `tests/unit/reader/test_pdf_types.py` (P0): `FakePdfRenderer` returns valid JPEGs that pass `check_image`,
  honours its delay, records calls.

**P0-FE deliverables**: everything in §5 (incl. §5.6 design system files, built from `docs/DESIGN.md` — the
tokens, fonts, components and lint are P0-FE's, so P4/P5 never invent a colour, size or component);
`src/lib/readerDefaults.ts` mirroring the `READER_CLIENT_*` values and `CATALOG_POLL_INTERVAL_MS` of §4.6 (one
place in the SPA); `package.json` with exact current majors: `react@^19.3`,
`react-dom@^19.3`, `react-router@^8.5`, `@tanstack/react-query@^5.108`, `lucide-react`,
`@fontsource/ibm-plex-sans-arabic@^5.3`, `@fontsource/ibm-plex-sans@^5.3`,
`@fontsource-variable/noto-naskh-arabic@^5.3`, `@fontsource-variable/literata@^5.3` (versions verified on npm
2026-12-19); dev: `vite@^8.4`,
`@vitejs/plugin-react@^6.3`, `tailwindcss@^4.3`, `@tailwindcss/vite@^4.3`, `typescript@^7.1` (if TS 7 breaks any
tool, pin `~6` and tell the lead), `@biomejs/biome@^2.6`, `vitest@^5.1`, `jsdom@^31`,
`@testing-library/{react,dom,user-event,jest-dom}`, `axe-core`. Scripts: `dev`, `build` (`tsc --noEmit &&
vite build`), `typecheck`, `lint` (`biome check .`), `format`, `test` (`vitest run`). Node ≥ 22.22
(`.nvmrc` 22). Vite dev proxy `/api` → `http://127.0.0.1:8420`. `lint` = `biome check . && node
scripts/check-design.mjs`. `styles/tokens.css` = DESIGN.md §3–§6 exactly (light/dark UI themes, paper/sepia/night
reading themes, reader canvas/chrome, six profile colours, type scale with Arabic one step larger and ≥ 13 px,
4-px spacing, radius, two elevations, motion + reduced motion, focus ring); Tailwind 4 theme reads the tokens.
A `/dev/design` route (dev builds only, excluded from production by `import.meta.env.DEV`) renders every
component in every state in both languages and themes — the screenshot source for the design review.

**P0-FE acceptance tests**: `client.test.ts` (problem parsing → ApiError fields incl. `attempts_left`,
`profile_id`; network failure → `NETWORK`; query arrays encoded as repeated params); `i18n.test.tsx`
(`dir`/`lang` on `<html>` switch with language; `tn` picks Arabic plural forms for 0, 1, 2, 3, 11, 100;
placeholders); `RequireProfile.test.tsx` (setup redirect, picker redirect with `next`, `locked_profile_id` →
`/profiles?unlock=…&next=…`, a `PIN_REQUIRED` query error → same redirect, renders children with a profile);
`digits.test.ts` (Arabic-Indic/Persian → ASCII, `isValidPin` bounds); `Dialog.test.tsx` (focus moves in,
Esc closes, focus restored, axe clean); `clientId.test.ts`; `tokens.test.ts` (DESIGN.md §13); `format.test.ts`
(Arabic numbers/dates use Western digits via `ar-u-nu-latn`; `formatBytes`/`formatPercent`); `check-design`
self-test (every banned pattern fails with its DESIGN rule number; a clean fixture passes); a component state
test per component (focus-visible, disabled, loading render and pass axe in `ar` and `en`).
**P0-FE design review** (acceptance step): the `/dev/design` screenshots (390×844 and 1440×900, Arabic/light and
English/dark) reviewed by the lead against the **DESIGN.md anti-slop list** (§2 S-1…S-18) and the §14
checklist; the PR is not merged until every row is "pass".

**Commands:** `cd backend && uv sync && uv run ruff check . && uv run ruff format --check . && uv run mypy
oneshelf && uv run pytest` · `cd frontend && npm ci && npm run lint && npm run typecheck && npm test && npm
run build`.

---

### P1 — Backend: profiles, sessions, shelf

**Owns:** see §1. **Consumes:** §4.1, §4.2 deps/models, §4.3 `catalog_read`, schemas, factories.

**Skills & references:** `superpowers:test-driven-development` before each endpoint/repo function,
`superpowers:systematic-debugging`, `superpowers:verification-before-completion`,
`superpowers:requesting-code-review`. References: DB (DB-MODEL-003 per-user data, DB-CONSTR-002/005,
DB-TXN-007, DB-SEC-001/002), API (API-AUTH-009 deny by default, API-SEC-001 object-level authorization,
API-ERROR-008, API-TEST-005 authorization matrix tests, API-SEC-002 explicit DTOs, API-SEC-003 rate limiting per
identity, API-SEC-011 no secrets in logs), DB-SEC-005 (no secrets in code/config), FEAT-PERS-006 (profile
picker), FEAT-SEC-002 (recovery path = attack surface), FEAT-SEC-008 (per-profile content restrictions),
LIB-FEATURE-010 (multi-user, independent progress). The owner PIN and the content filter are in scope (owner
answers O-1/O-3, 2026-12-19; ARCHITECTURE §4.4/§4.5). Write the PIN guard and the CLI test-first.

**Behaviour**
- E3 setup: body `SetupRequest`; `pin` normalised and validated (422 if missing/malformed, value never echoed);
  inside one `BEGIN IMMEDIATE`, refuse if any profile exists; create the owner with `hash_pin(pin)`; create the
  session with `pin_verified_at = now`; set cookie (`Secure` iff request scheme is https). `ui_language`
  default `ar`. No other path creates an owner.
- E5 select: reuse the caller's session token if the cookie maps to a row, else mint a new token
  (`secrets.token_urlsafe(32)`). `client_label` trimmed to 40 chars. PIN rules per §4.2 `select_profile`: the
  guard is consulted *before* scrypt runs; a wrong PIN → `401 PIN_INVALID` with `attempts_left`; lockout →
  `429 PIN_LOCKED` + `Retry-After`; success → `pin_verified_at = now`; switching to a member clears it. The
  per-client key is `deps.client_address` (peer IP; `X-Forwarded-For` ignored).
- E7 list is open (picker) and returns only public profile fields (`has_pin`, never `pin_hash`).
- E40 change PIN (owner): `change_owner_pin` per §4.2; `204`.
- E41/E42 content filter (owner, any profile id incl. its own): stored as `profile_settings` key
  `content_filter`; normalised (dedupe, canonical order of `CONTENT_RATINGS`); `[]`, unknown ratings or unknown
  scheme keys → 422; a profile with no stored row reads `PROFILE_CONTENT_FILTER_DEFAULT`.
- `reset-owner-pin` CLI per §4.2 `cli.py`; `python -m oneshelf.cli --help` lists the command; there is no
  `--pin` option and no environment variable for it.
- Logging: no handler logs request bodies; PIN-bearing routes log at most `profile_id`, outcome and client
  address; `SecretStr` everywhere a PIN travels inside the backend.
- E8–E10 owner management; E10 refuses the owner (`CANNOT_DELETE_OWNER`) and the caller's own profile is the
  owner, so self-delete is impossible. Deleting cascades shelf/progress/settings (FK), sessions keep
  existing with `profile_id = NULL`.
- E11 `PATCH /api/me` cannot change `is_owner` (field not in `ProfileUpdate`).
- E12 settings: validation per §3.1 ranges; unknown keys → 422; `content_languages` items match
  `^[a-z]{2,3}(-[a-z0-9]{2,8})*$`, deduplicated, order kept; `content_filter` is returned (read-only) and
  any PATCH containing it → 422 with nothing written.
- E13 views: `all` = entries; `reading` = entries with `completed_at IS NULL` and at least one `reading_state`
  row for that work; `completed` = `completed_at IS NOT NULL`; `favorites` = `is_favorite = 1`. `q` filters on
  `works.search_key LIKE '%' || normalize_key(q) || '%'` (escape `%`/`_`). Sort `recent` = greatest of
  `shelf_entries.updated_at` and last `reading_state.updated_at` desc; `title` = `search_key` asc; `added` =
  `added_at` desc. `progress.total_units` = units of the work's tracks with `missing_since IS NULL` and
  availability ≠ `unavailable`; `read_units` = this profile's `state='read'` rows for the work. Every view
  applies the profile's content filter with `catalog_read.rating_sql` (hidden, not deleted).
- E15 `PUT` is idempotent; E16 `completed: true` sets `completed_at = now` (unchanged if already set),
  `false` clears it; E17 never touches `reading_state` (INV-10).

**Acceptance tests**
- Setup race: two concurrent `POST /api/setup` → exactly one 201, one 409.
- Session: select → cookie set, `GET /api/session` returns the profile; switch to another profile on the same
  cookie; `DELETE` → `profile: null`; deleted profile's sessions → `PROFILE_REQUIRED`.
- Owner rules: member gets `OWNER_REQUIRED` on E8/E9/E10/E40/E41/E42; owner cannot delete itself; name
  uniqueness is case-insensitive; profile limit; profiles created by E8 have `has_pin: false`.
- Settings: defaults by `ui_language`; deep merge; arrays replaced; invalid ranges → 422 with all errors.
- Shelf: each view and sort with seeded `reading_state` rows (insert via SQL in the test); `q` with Arabic
  variants (`أ`/`ا`); remove keeps progress.
- `test_isolation_p1.py`: profile B on A's shelf entries → 404/empty; B cannot read A's settings.
- `test_pin_api.py` (owner PIN, ARCHITECTURE §4.4; fake clock injected into `PinGuard`/`SessionStore`; random
  PIN per test; `fast_scrypt`):
  - Setup: missing `pin`, `"123"`, `"123456789"`, `"12a4"` → 422 with no value echoed; `"١٢٣٤٥٦"` (Arabic-Indic)
    accepted and later verifies as `"123456"`; the stored `pin_hash` starts `scrypt$` and is not the PIN.
  - Select owner: no `pin` → 401 `PIN_REQUIRED` (`profile_id` = owner); wrong → 401 `PIN_INVALID` with
    `attempts_left` 4, 3, 2, 1; the 5th wrong from the same client → 429 `PIN_LOCKED`, `Retry-After: 300`;
    during the lockout the **correct** PIN also gets 429 and scrypt is not called (spy); after 300 s (fake
    clock) the correct PIN works and resets the counters; a second consecutive lockout lasts 600 s, capped at
    `PIN_LOCKOUT_MAX_S`.
  - Per client vs per profile: client A (peer `192.168.1.10`) locked after 5; client B (`192.168.1.11`) can
    still try; after 5 more failures from B (10 total against the owner) the profile is locked for every
    client, including a third address.
  - The brother cannot reach admin without the PIN: as a member, every owner route (E8, E9, E10, E19, E21,
    E40, E41, E42) → 403 `OWNER_REQUIRED`; with an owner session whose `pin_verified_at` is NULL (a session row
    selected without PIN, or locked by a PIN change), every owner route **and** every profile route → 401
    `PIN_REQUIRED`, and `GET /api/session` → `profile: null, locked_profile_id: <owner>`.
  - Idle: owner session unlocked → requests keep it unlocked; after `OWNER_PIN_IDLE_S` + 1 s with no request →
    `PIN_REQUIRED`; re-entering the PIN (E5) unlocks it; no `UPDATE sessions` statement runs during any of these
    GETs (trace callback) — activity is flushed by `SessionStore.flush` only.
  - Switching the session to a member clears `pin_verified_at`; switching back needs the PIN; selecting a
    member with a `pin` field ignores it.
  - Change (E40): wrong `current_pin` → 401 `PIN_INVALID` and counts toward the lockout; success → 204, the
    old PIN fails and the new works, another device's owner session → `PIN_REQUIRED`, this session stays
    unlocked; a member → 403.
  - **PIN never leaks**: run setup, 3 wrong attempts, a change and a 422 with `caplog` at DEBUG (root logger,
    uvicorn and app loggers) → no log record and no response body contains any PIN used; no table/column other
    than `profiles.pin_hash` contains it (scan every TEXT column of every table for the PIN as a whole value or
    as a JSON string value); `GET /api/profiles` and `/api/me` bodies have `has_pin` and no `pin`/`pin_hash`
    keys; `repr()` of the request models shows `**********`.
  - Never hardcoded: `Config` has no attribute containing `pin`; `Config.from_env` ignores/does not read any
    `ONESHELF_*PIN*` variable (set one → still no PIN, owner still created only by E3); `defaults` has no
    attribute named like a PIN value (`OWNER_PIN`, `DEFAULT_PIN`).
- `test_content_filter_api.py` (ARCHITECTURE §4.5): a new profile and the owner both read
  `{mangadex: ['safe','suggestive']}` (E41 and in their own E12); the owner sets B's filter to
  `['suggestive','safe','safe','erotica']` → stored/returned `['safe','suggestive','erotica']`; `[]`,
  `['nsfw']`, `{gutenberg: [...]}` → 422; member B: E41/E42 on its own id → 403 `OWNER_REQUIRED`, `PATCH
  /api/me/settings {content_filter: …}` → 422 and unchanged; changing A's filter leaves B's alone; deleting a
  profile removes its filter row (cascade). Shelf: works seeded with ratings `safe`, `erotica`, `NULL` on B's
  shelf → E13 shows `safe` and `NULL` only under the default filter, all three after the owner adds `erotica`;
  `shelf_entries` rows are never deleted by a filter change.
- `test_cli.py`: `reset_owner_pin` with an injected `read_pin` (two matching PINs) sets a new hash, locks every
  owner session (`pin_verified_at NULL`), old PIN fails and new works via E5 (after `SESSION_MEMO_TTL_S`, fake
  clock); mismatched confirmation → exit code 1, nothing changed; non-TTY stdin → refused; no owner → refused;
  `main(["reset-owner-pin", "--pin", "1234"])` → argparse error (no such option); output never contains the
  PIN; the running app's `PinGuard` clears the owner's profile lockout on the next attempt after a reset
  (hash changed).
- `test_profile_scoping.py`: scans every `*repo*.py`, `catalog_*.py`, `progress/*.py` module for SQL string
  literals; any statement mentioning `shelf_entries`, `reading_state`, `profile_settings` without
  `profile_id` fails; any SQL mentioning `pin_hash` outside `profiles/repo.py` and `db/migrations/` fails (with an explicit allowlist for the FK-cascade-only cases, which should be empty).

---

### P2a — Backend: SourceHttp core, registry, catalogue, covers, MangaDex, Gutenberg

**Owns:** see §1. **Consumes:** `base.py`, `governor.py`, `registry_core.SimpleRegistry`, `catalog_read`,
`DiskCache`, `imagecheck`, schemas, defaults, P0's stubs of `threeasq.py`/`noorbook.py` (registered, not
implemented here). P2b builds on this package's `SourceHttp`, robots, registry and catalogue service, so P2a
merges first and keeps those interfaces exactly as §4.4 states.

**Skills & references:** `superpowers:test-driven-development` (policy, robots, pool, each adapter mapping
from fixtures first), `superpowers:systematic-debugging` (any fixture or live mismatch),
`superpowers:verification-before-completion` (incl. the live check output on the home server),
`superpowers:requesting-code-review`. References: API (API-PROVIDER-001/003/004 adapters, capabilities,
per-provider limits; API-SEC-005/008 SSRF/egress; API-REL-002 backoff; API-PERF-006 HTTP/2; API-MEDIA-007
OPDS), PERF (PERF-API-001/002 token bucket + jitter, PERF-BACKEND-010 keep-alive, PERF-NET-003/008
connection reuse + DNS delay, PERF-CACHE-004/011 single-flight, negative caching), DB (DB-SEARCH-002
FTS5), ARCH-PERF-004 (rate limiting), FEAT-SEC-008 (per-profile content restrictions). Read the official
MangaDex docs and both robots files first (open items O-4/O-5).

**Deliverables**
1. `policy.py` (with the DNS-check cache), `robots.py` (stricter failure rules, Crawl-delay → `clamp_rate`, the
   check applies to POST paths too), `http.py` (`ClientPool` + `SourceHttp` incl. `post_form`, `download` with
   progress, the extra-header allowlist and `last_transport_error`) per §4.4; adapters build their `Governor`
   from `host_classes` (P0) and register their pool with the registry so `close()` releases connections.
   `SourceInfo` → API: `status` from `adapter.status()` (or `disabled`/`catalog_building`), `rated` from
   `rating_scheme is not None`.
2. `MangaDexAdapter` (`mangadex.py`), id `mangadex`, capabilities `search, work, catalog, pages`;
   allowlist `api.mangadex.org`, `uploads.mangadex.org`, `*.mangadex.network` (plus `api.mangadex.network` only if
   reporting is required). `host_classes` exactly as `defaults.MANGADEX_CLASSES` (ARCHITECTURE §7.3).
   **First step, on the home server** (the cloud environment could not reach them): read MangaDex's official
   API docs ("limitations"/acceptable use, "retrieving a chapter"/at-home) and the robots.txt of
   `api.mangadex.org`, `uploads.mangadex.org`, one `*.mangadex.network` node and `api.mangadex.network`; record
   the verified limits, required headers, the image-report rule and each robots verdict in
   `docs/source-ledger/mangadex.md` (open items O-4/O-5). Budgets may be lowered to match; raising one needs the lead.
   If a robots.txt is unreadable (challenge page), stop and report — do not work around it. Mapping:
   - search → `GET /manga?title=&limit=20&offset=(page-1)*20&includes[]=cover_art&includes[]=author&contentRating[]=<caller's filter>&availableTranslatedLanguage[]=<langs>&order[relevance]=desc`
     (`contentRating[]` repeated once per allowed rating from the `content_ratings` argument; default when the
     argument is `None`: `PROFILE_CONTENT_FILTER_DEFAULT['mangadex']`); `content_rating = attributes.contentRating`
     on every listing, and any listing whose rating is not in the argument is dropped (defence if the API ignores
     the parameter);
     title = `attributes.title` (first value; prefer `en`, else the original-language romanization), `alt_titles`
     from `altTitles` (keep Arabic titles), `languages = availableTranslatedLanguages`, cover
     `https://uploads.mangadex.org/covers/{id}/{fileName}.512.jpg`, `content_type` from `originalLanguage`
     (`ja`→manga, `ko`→manhwa, `zh`/`zh-hk`→manhua, else comic), `source_url = https://mangadex.org/title/{id}`.
     `next_page` while `offset+limit < total` and `page < 50`. Verify in the docs whether
     `availableTranslatedLanguage[]` with several values means "any" or "all"; if "all", send no language filter
     and drop results whose `languages` do not intersect the requested ones.
   - work → `GET /manga/{id}?includes[]=cover_art&includes[]=author` (`content_rating` from `attributes.contentRating`).
   - catalog → `GET /manga/{id}/feed?translatedLanguage[]={lang}&limit=500&offset=…&order[volume]=asc&order[chapter]=asc&includes[]=scanlation_group&contentRating[]=safe&contentRating[]=suggestive&contentRating[]=erotica&contentRating[]=pornographic&includeExternalUrl=1`
     (all four: the shared catalogue is complete, the per-profile filter acts on works — ARCHITECTURE §4.5;
     confirm in the docs how the feed treats `contentRating[]` and record it in the ledger, O-4)
     until `total`; `complete = True` only if every page succeeded. Unit: `source_key` chapter id, number/volume/
     title as given, `published_at = publishAt`, groups from `scanlation_group` relationships, `external_url`
     → `availability='external'`, else `pages>0` → `available` with `page_count`, else `unknown`.
   - page_descriptor → `GET /at-home/server/{chapterId}` (charged to `athome` + `api`); returns
     `PageDescriptor(version=chapter.hash, quality='data-saver' if data_saver else 'data', items=files of that
     quality)`; the response's `baseUrl` is kept in memory per chapter for `ATHOME_BASEURL_TTL_S` (single-flight).
   - fetch_page(unit_key, desc, i, ticket) → `{baseUrl}/{quality}/{desc.version}/{desc.items[i]}` (class `nodes`
     per node host, or `uploads` when the baseUrl is the uploads host), using the ticket as given (VIEW/NEAR/
     AHEAD/PREFETCH). No baseUrl in memory → one at-home call first (same ticket). A node 403/404/timeout → drop
     the baseUrl, one at-home call (refreshes the hash: if it differs from `desc.version`, raise
     `SourceError("not_found")` so the reader refetches the descriptor), retry the page once on the new node.
   - Reports (only if O-4 confirms the rule): for each image from a non-`mangadex.org` baseUrl, queue `{url,
     success, bytes, duration (ms), cached (X-Cache starts with HIT)}` and POST it at BACKGROUND in class
     `report`; queue bounded by `ATHOME_REPORT_QUEUE_MAX`, overflow dropped; reporting never runs on the request
     thread.
   - Settings: `data_saver: bool` only. Content ratings are **not** a source setting any more (per profile,
     owner answer O-1): `configure()` raises `ValueError` on a `content_ratings` key → E19 answers 422.
   - `SourceInfo.rating_scheme = 'mangadex'`; Gutenberg's is `None` (unrated; ignores `content_ratings`).
3. `GutenbergAdapter` (`gutenberg/`), id `gutenberg`, capabilities `search, work, catalog, book_file`; allowlist
   `www.gutenberg.org`. `catalog_index.py` downloads `https://www.gutenberg.org/cache/epub/feeds/pg_catalog.csv.gz`
   (BACKGROUND, robots-checked) when missing or older than `GUTENBERG_CATALOG_MAX_AGE_S`, keeps only `Type ==
   "Text"`, builds `books` + FTS5 `books_fts(title, authors, subjects, tokenize='unicode61 remove_diacritics 2')`
   in a temp file, swaps atomically; single-flight builder thread; search before first build raises
   `SourceError("catalog_building", retry_after=30)` and starts the build. Search: digits or a
   `gutenberg.org/ebooks/{n}` URL → that book; else FTS match (prefix terms), filtered by `languages` when
   given, 20 per page. Robots facts (verified 2026-12-19): gutenberg.org disallows only `/ebooks/search`, so the
   catalogue feed, `/ebooks/{n}.opds` and file downloads are allowed; the RobotsGate still checks every path at
   runtime and the ledger records the verdict. `host_classes = GUTENBERG_CLASSES`. Gutendex is never used
   (its robots.txt disallows `/books/`). work/catalog from the index row (one `one_shot` unit, key = book number,
   `content_type='book'`). book_file: `GET /ebooks/{n}.opds`, pick the `application/epub+zip` link whose href
   contains `.epub3.images`, else any EPUB link. Cover `https://www.gutenberg.org/cache/epub/{n}/pg{n}.cover.medium.jpg`
   (unknown until fetched; a 404 just means no cover).
4. `registry.build_registry(config)` replacing the stub: MangaDex, 3asq, Noor Book, Gutenberg in
   `SOURCE_ORDER` (+ fake); 3asq and Noor Book come from P0's stubs until P2b merges.
4a. `sources/search_cache.py`: `SearchCache` — in-memory TTL LRU (`SEARCH_CACHE_TTL_S`, `SEARCH_CACHE_MAX_ENTRIES`)
   keyed by (source, `normalize_key(q)`, page, sorted langs, sorted allowed ratings); cleared per source on
   E19; never persisted; never consulted for a URL query. Search service: if `q` parses as an `https` URL →
   `adapter.resolve_url(q)` → `get_work` → a one-item `SearchPage` with `resolved_from_url = true` (URL on a
   foreign host → 422 `VALIDATION_FAILED`); else cache → adapter.
5. `library/catalog.py` service: `resolve(conn, registry, req) -> ResolveResponse`, `add_track`, `work_detail`,
   `work_languages` (memo `WORK_LANGUAGES_TTL_S`), `units(conn, registry, track_id, *, force: bool) -> UnitList`
   (**progressive** for adapters with `info.progressive_catalog`: one refresh thread per track (single-flight;
   a second E26 joins it); each `progress(batch)` is upserted in its own short transaction by
   `catalog_write.upsert_batch` — never sets `missing_since` — with provisional `source_order = -(position in
   the newest-first listing)`, so ascending order is reading order before the total is known; the final
   complete `CatalogResult` is applied by the normal `apply_catalog` in one transaction, which renumbers
   `source_order` 0…N-1 and may set `missing_since`; an incomplete final result keeps every unit (INV-1).
   E26 returns as soon as stored units exist (or after the first batch for a never-fetched track) with
   `catalog.refreshing = true` while the thread runs; a re-refresh of a complete list stops early when a
   batch brings no unseen `source_key` (the callback returns False): that result is applied as an incremental
   update — new units upserted, nothing marked missing, the track keeps its stored `complete` flag; a full
   listing runs on E27 (force) or when the last full listing is older than `CATALOG_FULL_REFRESH_S`),
   `search(conn, registry, source_id, q, page, langs, *, allowed: frozenset[str] | None) -> SearchPage` (registers
   covers; passes `allowed` as `content_ratings` to the adapter and re-filters with `rating_allowed`),
   `cover(conn, registry, caches, cover_id) -> CachedFile` (hot-path `core.imagecheck.check_image`, ≤
   `COVER_MAX_BYTES`; single-flight per cover id; fetched at INTERACTIVE).
   Resolve rules: existing track (source, key, language) → return it; else reuse the work of any track with the
   same (source, key); language = requested (must be in `meta.languages` when that list is non-empty →
   else `LANGUAGE_UNAVAILABLE`), or `meta.languages[0]`, or `meta.original_language`, or `'und'`.
   **Content filter** (every catalogue entry point takes the caller's `allowed` from
   `settings_repo.allowed_ratings(conn, profile.id, info.rating_scheme)`): resolve checks the existing work's
   `content_rating`, or `meta.content_rating` before creating anything → outside the filter → 404 `NOT_FOUND`,
   no rows written; `work_detail`, `work_languages`, `add_track`, `units` (E26/E27 via the track's work) answer
   404 for a work outside the filter. `WorkDetail.content_rating` is returned.
6. Routers E18–E28 and `docs/source-ledger/{mangadex,gutenberg}.md` on P0's template (format of v1's ledger:
   per capability, state verified/unverified/unsupported with evidence and date).

**Acceptance tests (all offline with fixtures)**
- Policy: http URL, IP literal, userinfo, lookalike host (`api.mangadex.org.evil.test`), apex vs wildcard,
  private/loopback/link-local/CGNAT DNS answers (stub resolver), redirect to off-allowlist host, too many
  redirects.
- Policy: DNS check cached for `DNS_CHECK_TTL_S` (stub resolver called once for two requests), failures not
  cached.
- Robots: Crawl-delay 10 → `clamp_rate(host, 10)` called (spy) and two requests 10 s apart on the fake clock;
  a POST to a disallowed path is refused without a request; allow, disallow (incl. wildcard rules), 404/410 → allow, 401/403/429 → disallow, 200 with an HTML
  challenge body → disallow, 500 → disallow then retry after `ROBOTS_FAILURE_RETRY_S`, cache TTL, UA token
  matching; a disallowed URL is never requested (MockTransport records calls); the Gutenberg robots.txt
  fixture (exact text of 2026-12-19) allows `/cache/epub/feeds/pg_catalog.csv.gz`, `/ebooks/84.opds`,
  `/ebooks/84.epub3.images` and blocks `/ebooks/search/?query=x`; a Gutendex fixture blocks `/books/`.
- ClientPool: one client per host (same object on repeated `client_for`); `http2=True` and limits equal to the
  class concurrency; `close()` closes all; the User-Agent header is exactly `USER_AGENT`.
- SourceHttp extras: `post_form` sends `application/x-www-form-urlencoded` with the allowed headers, is retried
  only when `idempotent=True`; a `User-Agent`, `Cookie`, `Sec-CH-UA` or `Sec-Fetch-*` header from an adapter →
  `ValueError` (P-10); a `Referer` off the allowlist → `ValueError`; `download` streams to the path, enforces
  `max_bytes` mid-stream (partial file removed) and calls `on_progress`; a TLS handshake failure from the
  transport sets `last_transport_error() == "tls"`.
- SourceHttp under the governor: a request to `/at-home/server/x` is charged to `athome` and `api`; node
  hosts `a.mangadex.network` and `b.mangadex.network` have independent buckets; a 429 cools down only the
  matched classes; no budget in `MANGADEX_CLASSES` exceeds its cap (`check_caps`), and 200 simulated requests
  with a fake clock never exceed any class's rate (count per sliding second/minute).
- MangaDex fixtures: search page mapping (Arabic alt titles kept, cover URL, languages, `next_page`), feed
  pagination across 2 pages, a failing second page → `complete=False`, external chapters, groups; at-home →
  descriptor (data and data-saver; version = hash); `fetch_page` builds the node URL from desc + memoised
  baseUrl with **no** at-home call when the baseUrl is fresh; baseUrl expiry → exactly one at-home call; node
  403 → one at-home call + one retry; changed hash → `not_found`; reports (if implemented) are queued at
  BACKGROUND and a full queue drops them without blocking `fetch_page`.
- Gutenberg: building the index from a 20-row CSV fixture; search by title/author/number/URL; language filter;
  `catalog_building` before build; OPDS link selection.
- Catalogue service: resolve idempotency (same response twice, `created` false second time); second language
  → same work, new track; `LANGUAGE_UNAVAILABLE`; `apply_catalog` complete vs incomplete (incomplete never
  sets `missing_since` — INV-1); units stale → refresh attempted; refresh failure returns stored units with
  `refresh_error`.
- `test_progressive_catalog.py` (`fake-long`, `catalog_latency_s` 0.2): the first E26 returns after the first
  batch with 50 units in reading order and `refreshing: true`; a second E26 during the refresh joins it (one
  adapter call); polling ends with 120 units, `refreshing: false`, `complete: true`, `source_order` 0…119 in
  reading order; `fail_catalog_after(1)` ends with 100 units kept, `complete: false`, no `missing_since`; the
  first `CATALOG_INTERACTIVE_PAGES` listing calls ran at INTERACTIVE and the rest at BACKGROUND (fake `calls`).
- Search: a cached query makes no second adapter call within the TTL and does after it (fake clock); a
  different profile filter is a different key; a URL on the source's host resolves to one work; a URL on
  another host → 422; E19 clears that source's entries.
- Source status: a fake with `set_status("unavailable","tls")` lists as `status: "unavailable"`,
  `status_detail: "tls"` in E18, and its search → 503 `SOURCE_UNAVAILABLE`; `rated` is true only for `mangadex`/`fake`.
- API: E18–E28 happy paths with `FakeAdapter`; owner guard on E19/E21; disabled source → `SOURCE_DISABLED`;
  cover served with the §3.3 headers; unknown cover → 404; a cover cache hit writes nothing to the DB
  (`covers.last_used_at` changes only on a (re)fetch; trace callback) and is answered from the RAM tier.
- `test_content_filter_catalog.py` (ARCHITECTURE §4.5, with `FakeAdapter` `fake-manga` = safe, `fake-ecchi` =
  erotica): a member with the default filter searching "fake" gets `fake-manga` and not `fake-ecchi`, and the
  fake records `content_ratings == ['safe','suggestive']`; after the owner adds `erotica` to that member's filter
  the same search returns both (and the owner's own results are unaffected by the member's filter); resolve of
  `fake-ecchi` under the default filter → 404 and no `works`/`tracks` rows; an existing erotica work (resolved by a
  profile allowed to) → E23/E24/E25/E26/E27 → 404 for the member, 200 for the allowed profile; Gutenberg (unrated)
  is never filtered. MangaDex fixtures: the search URL carries exactly the caller's `contentRating[]` values
  (MockTransport records), a fixture result rated outside them is dropped; the feed URL carries all four
  ratings; `configure({'content_ratings': [...]})` → `ValueError`, E19 → 422.
- `tests/live/test_live_sources.py` (`@pytest.mark.live`, skipped without `ONESHELF_LIVE=1`; run on the home
  server only): robots verdicts for every MangaDex host and gutenberg.org (recorded); one search, work, feed
  page and one page image (fully decoded by Pillow — live tests may decode) for MangaDex, recording
  `http_version` and elapsed ms of the at-home call and the image fetch in `docs/source-ledger/mangadex.md`;
  index build + one EPUB opened for Gutenberg (`docs/source-ledger/gutenberg.md`).

---

### P2b — Backend: 3asq and Noor Book

**Owns:** see §1. **Consumes:** everything P2a consumes, plus `HttpClientLike` (unit tests use P0's
`FakeSourceHttp`), `html.py` is this package's own helper. **Depends on P2a only for integration:** the
adapters and their unit tests are written against §4.4 and `FakeSourceHttp` from day one; P2b rebases on
P2a before writing `test_arabic_sources_api.py` and before the live tests, and merges after P2a.

**Skills & references:** `superpowers:test-driven-development` (each selector and mapping from a fixture
first), `superpowers:systematic-debugging` (any fixture/live mismatch), `superpowers:verification-before-completion`
(incl. the home-server record), `superpowers:requesting-code-review`. References: API-PROVIDER-001/003/004,
API-SEC-005/008 (egress; HTML and PDFs are untrusted), PERF-API-001 (token bucket), PERF-CACHE-004
(single-flight), LIB-EBOOK-006 (Arabic book site patterns), v1 material: `OneShelf-Adapters/adapters/official/
oneshelf.3asq/{source,manifest}.yaml`, `recipes/*.yaml`, `tests/{tests.yaml,fixtures/*.html}`,
`OneShelf-Adapters/tests/test_official_3asq_numbering.py`, `oneshelf.noorbook/{source,manifest,rights}.yaml`,
`tests/fixtures/book.html`, v1 `backend/oneshelf/plugins/native/noorbook.py` (search/book parsing only),
`backend/tests/unit/plugins/native/test_noorbook*.py`, `docs/source-capability-ledger.md`.
**Never port:** `net/ech.py`'s `impersonate=`, anything Playwright, the `read_book`/`read_modal_load_pages_from_to`
flow, `csrf_token`/`crypto_token`/localStorage handling (P-10).

**Step 0 — on the home server, before coding against live behaviour** (the cloud environment could not reach
either site; record everything in `docs/source-ledger/{3asq,noorbook}.md` with date and exact file contents):
1. Fetch `https://3asq.online/robots.txt` and `https://www.noor-book.com/robots.txt` with the OneShelf UA
   (plain httpx). Record the verdict for every path this package uses (search, work page, `ajax/chapters`
   POST path, chapter page, `/wp-content/uploads/`, Noor search, book page, `/publice/`, any PDF link) and any
   `Crawl-delay` (O-9). A disallowed path → apply ARCHITECTURE §7.3's fallback for it and tell the lead.
   An unreadable robots.txt (challenge page, 403) → the RobotsGate disallows everything for that host; stop
   and report — never work around it.
2. Noor Book transport (O-7): one plain `SourceHttp` GET of the home page and of one book page. Record
   success, or the failure class (`last_transport_error`). On a TLS/connect failure: the adapter reports
   `status() = ("unavailable", "tls"|"connect")` and P2b continues with fixtures only; the lead takes O-7 to
   the owner. **Do not** add curl_cffi, ECH, a browser UA, or any other transport in this package.
3. Noor Book PDF path (O-10): on three book pages, look for a download link to a PDF that a plain GET reaches
   without CAPTCHA, login, cookies or a JavaScript-computed token, and that robots allows. Record the link
   pattern and the file host. Found → a lead PR adds the host to `NOORBOOK_HOSTS`/`NOORBOOK_CLASSES["files"]`
   (contract files); not found → `book_file` is absent and units are `external`.
4. 3asq: one search, one work, the first two `ajax/chapters` pages, one chapter page and its first image,
   with timings; confirm the selectors below still match; note whether any image is off-host.

**Deliverables**
1. `sources/html.py` — shared helpers on `selectolax`: `parse(html) -> HTMLParser` (size-capped by the caller),
   `text(node)` (whitespace-collapsed), `attr_url(node, name, base) -> str | None` (resolves relative URLs,
   strips whitespace incl. the leading space v1 saw in `data-src`, returns only `https` URLs on the adapter's
   allowlist, else None), `og(doc, prop)`, `json_ld(doc, type_) -> dict | None` (`defusedxml` is not needed;
   `json.loads` with a size cap, ignores invalid blocks), `normalize_title(s)`. No network, no script
   execution, no `eval`.
2. `ThreeAsqAdapter` (`sources/threeasq.py`), id `3asq`, name "العاشق · 3asq", kinds manga/manhwa/manhua,
   languages `("ar",)`, capabilities `search, work, catalog, pages`, `rating_scheme = None`,
   `progressive_catalog = True`, allowlist `THREEASQ_HOSTS`, `host_classes = THREEASQ_CLASSES`. Mapping
   (ARCHITECTURE §7.3; selectors from v1's recipes, re-confirmed in step 0):
   - search(q, page) → `GET /?s={q}&post_type=wp-manga` (page 1) or `/page/{p}/?s=…` → result cards → `Listing`
     (title, `source_key` = slug from `/manga/{slug}/`, cover URL, `languages = ("ar",)`, `content_type` from
     the card's type label when present, `source_url`); `next_page` when a next-page link exists, capped at 50.
   - resolve_url → `https://3asq.online/manga/{slug}/` (with or without trailing slash, chapter URLs map to their
     work) → slug.
   - get_work(slug) → `GET /manga/{slug}/` → `og:title`, `og:image`, `og:description`, Madara summary fields
     (alternative names → `alt_titles`, type → `content_type` (مانهوا/manhwa → manhwa, مانها/manhua → manhua,
     else manga), genres ignored in phase 1); `reading_direction = 'auto'` (resolves rtl/vertical by type).
   - list_units(slug, 'ar', ticket, progress) → `POST /manga/{slug}/ajax/chapters/?t={n}` via `post_form`
     (`idempotent=True`, headers `X-Requested-With: XMLHttpRequest`, `Referer` = the work URL, `Accept:
     text/html`), n = 1, 2, …; parse `li.wp-manga-chapter` (link → chapter slug as `source_key`, title text,
     number parsed for display only — v1's lettered units "0a" keep `number = None`, release date when
     present); call `progress(batch)` per page (newest first), stop on an empty page, on `progress` returning
     False, or at `THREEASQ_MAX_LIST_PAGES`; return all units reversed into reading order, `complete` only
     when the empty terminating page was reached. Pages 1…`CATALOG_INTERACTIVE_PAGES` use `ticket`, later ones
     `Ticket(BACKGROUND)`. Every unit `available`.
   - page_descriptor(unit_key) → `GET /manga/{slug}/{chapter}/` (VIEW/PREFETCH ticket as given) →
     `div.reading-content img.wp-manga-chapter-img`, URL from `data-src` else `src` (trimmed); `items` = the
     image paths (on-host, under `/wp-content/uploads/`), `version` = first 12 hex of SHA-256 over the joined
     items, `quality = 'orig'`. An off-host or non-`https` image → `SourceError("forbidden_host")` for that
     page only (the descriptor still lists it so numbering stays right; E31 answers the error for it).
   - fetch_page → `get_bytes(https://3asq.online{item}, max_bytes=PAGE_MAX_BYTES, headers={"Referer": chapter
     URL})` on the `uploads` class with the given ticket. fetch_cover the same at INTERACTIVE/PREFETCH.
   - `unit_key` encodes both slugs (`{slug}/{chapter}`) so the adapter needs no DB lookup.
3. `NoorBookAdapter` (`sources/noorbook.py`), id `noorbook`, name "نور بوك · Noor Book" (step 0 records the
   site's own Arabic name; if it differs, the lead updates the name here and in DESIGN.md §10), kinds `book`,
   languages None (mostly `ar`), capabilities `search, work, catalog` + `book_file` **only when** O-10 found a
   reachable PDF host (a constructor flag from `NOORBOOK_CLASSES["files"]` having hosts), `rating_scheme =
   None`, allowlist `NOORBOOK_HOSTS`, `host_classes = NOORBOOK_CLASSES`. Mapping:
   - search(q, page) → `GET /?search_for={q}` (Arabic) — v1 selectors: `div.book-restult` cards, `a.img-a@href`
     (book page path → `source_key`, percent-decoded), `h3[itemprop='name']` title, `[itemprop='author']
     [itemprop='name']` creator, `img[itemprop='image']@src` cover (`/publice/…`); `content_type = 'book'`;
     `next_page` only if the page shows a next link (v1 read one page; keep that if there is none).
   - resolve_url → a `www.noor-book.com` book page URL (`/كتاب-…-pdf` or `/en/ebook-…-pdf`, percent-encoded or
     not) → its path.
   - get_work(path) → the book page → JSON-LD `Book` (`name`, `author.name`, `inLanguage`, `numberOfPages`,
     `image`), else `og:*`; description from the page's description block when present.
   - list_units → one `one_shot` unit (`source_key` = the path): `available` when `book_file` is supported and
     the page has the O-10 download link, else `external` with `external_url` = the book page URL.
   - book_file / fetch_book (only with O-10): the download link → `FileRef(url, format="pdf")`; `fetch_book`
     downloads with `PDF_MAX_BYTES` on the `files` class, reporting progress; a response that is not `%PDF-`
     (HTML, a CAPTCHA page, a login page) → `SourceError("unavailable", "not a PDF")` and the adapter stops
     offering `book_file` for that book until the next catalogue refresh — never retried with other headers.
   - status(): `("unavailable", reason)` after a TLS/connect failure (from `last_transport_error`), re-checked at
     most every 10 minutes by the next real request; `("ok", None)` otherwise.
   - Rights (v1 `rights.yaml`: `free_to_read`, `local_copy: reader_cache_only`): the PDF only ever lives in the
     `books` cache; the ledger records that Noor Book is excluded from permanent downloads (phase 3).
4. Fixtures under `tests/fixtures/sources/3asq/` (v1's `search.html`, `series.html`, `chapters.html`,
   `chapters-lettered.html`, `chapter.html`, `latest.html`, copied unchanged, plus an empty `chapters-end.html`)
   and `tests/fixtures/sources/noorbook/` (v1's `book.html`; `search.html` and a book page with a download
   link rebuilt from the markup in v1's `test_noorbook.py` and, after step 0, real pages saved on the home
   server with personal data removed); robots fixtures for both hosts (allow-all, one disallowing `/?s=`, one
   disallowing `/manga/*/ajax/`, one with `Crawl-delay: 5`). Every file's origin is listed in the ledger.
5. `docs/source-ledger/{3asq,noorbook}.md` on P0's template, incl. step 0's results.

**Acceptance tests (offline; `FakeSourceHttp` for unit tests, the P2a stack with `MockTransport` for integration)**
- `test_html.py`: relative/absolute/whitespace URLs, off-allowlist and `http:` URLs → None, JSON-LD with
  invalid blocks, oversize input refused, `normalize_title` on Arabic.
- `test_threeasq.py`: search page 1 and 2 URLs exactly as above; card mapping from `search.html` (Arabic
  titles intact, slug, cover, next page); work mapping from `series.html` (type → content_type; manhwa →
  `vertical` once resolved); chapter list from `chapters.html` + `chapters-lettered.html` + the empty page:
  reading order reversed, lettered "0a" has `number = None`, `complete = True`; `progress` called once per
  non-empty page, newest first; `progress` returning False stops after that page with `stopped_early=True`;
  a failing second page → `complete = False` with the first page's units; every `ajax/chapters` call is a POST
  with `X-Requested-With` and the work `Referer`, charged to `site` (from `FakeCall.host_classes`), the first
  two at INTERACTIVE and the third at BACKGROUND; descriptor from `chapter.html` (data-src preferred, leading
  space trimmed, version stable for the same list and different when the list changes); `fetch_page` hits
  `uploads` only, with the chapter `Referer`, at the given priority; an off-host image → `forbidden_host` for
  that index only; `resolve_url` cases; no request carries `User-Agent`/`Cookie` from the adapter.
- `test_noorbook.py`: search mapping (`div.book-restult`, percent-decoded paths, author, `/publice/` cover
  charged to `covers`, page HTML charged to `site`); work from JSON-LD and from `og:*` fallback; one unit,
  `external` without O-10 and `available` with a configured files host and a download link; `fetch_book`
  refuses an HTML body with `unavailable` and records no file; a PDF body over `PDF_MAX_BYTES` → `too_large`;
  `status()` turns `unavailable` after a `tls` failure and every capability then raises `unavailable`;
  `resolve_url` for Arabic and English page forms.
- `test_arabic_sources_api.py` (after rebasing on P2a; `SourceHttp` over `MockTransport` serving the
  fixtures + robots fixtures): E20 for `3asq` and `noorbook` (Arabic query); E22 resolve; E26 progressive on 3asq
  (first answer after page 1 with `refreshing: true`, final list complete and in order); a robots fixture that
  disallows `/manga/*/ajax/` → no POST is sent and the work shows the fallback (ARCHITECTURE §7.3);
  `Crawl-delay: 5` → requests 5 s apart on the fake clock; Noor Book `unavailable` → E18 shows it and E20 → 503
  while the other sources answer; profiles with any content filter see both sources (unrated, O-8).
- `tests/live/test_live_arabic_sources.py` (`@pytest.mark.live`, home server only): robots verdicts recorded;
  3asq search/work/chapter list page 1/one chapter's first image (decoded by Pillow) with timings; Noor Book
  search and one book page (or the recorded transport failure); if O-10 found a host, one PDF downloaded and
  its first page rendered by P3b's renderer (skipped until P3b merges). Results go to the two ledgers.

---

### P3 — Backend: reader and progress

**Owns:** see §1. **Consumes:** `base.py` (`Priority`, `Ticket`, `PageDescriptor`), `governor.py`,
`FakeAdapter`/`SimpleRegistry` (with `latency_s`, `calls`, `offline()`), `catalog_read` (incl. `rating_allowed`,
`rating_sql`), `settings_repo.allowed_ratings`, `DiskCache` + `MemCache`, `imagecheck`, schemas, defaults, factories,
`reader/pdf_types.py` (`PdfRenderer` protocol + `FakePdfRenderer`; P3b supplies the real renderer, injected in
`app.py` as `app.state.pdf_renderer`).

**Skills & references:** `superpowers:test-driven-development` (fetcher, planner, navigation, sanitizer, CAS
— tests first, especially S-2…S-5 and local S-6), `superpowers:systematic-debugging` (any flaky timing test: find the cause,
never just widen the margin), `superpowers:verification-before-completion` (paste the speed-test output with
the measured numbers), `superpowers:requesting-code-review`. References: PERF (PERF-CACHE-004/006/007/010,
PERF-CONC-002/010, PERF-MEDIA-007, PERF-CACHE-008 RAM tier, PERF-DISK-002 ordered reads for the warm-up,
PERF-BACKEND-011, PERF-BENCH-004/005), LIB (LIB-FEATURE-002,
LIB-UX-002/004, LIB-COMM-007, LIB-EBOOK-015, LIB §11), API (API-MEDIA-008/009, API-REL-005), DB (DB-TXN-003/007,
DB §6 monotonic upsert), UX-MEDIA-002 (scrubber semantics shared with P5).

**Behaviour**
- E29 context: `kind` and `page_source` per ARCHITECTURE §8.1 from `registry.info(source).capabilities`, unit
  availability and `book_file(...).format` (memoised per unit; `pdf` → `kind 'pages'`, `page_source 'pdf'`);
  `reading_direction` for a PDF: the work's direction, else `rtl` when the work language is Arabic, else `ltr`;
  neighbours via `navigation.neighbours`; `attribution` = source name + `groups` joined; direction via
  `effective_direction`. A unit whose work is rated outside the caller's content filter → 404 `NOT_FOUND`
  (ARCHITECTURE §4.5). Then `fetcher.schedule(prefetch.on_context(...))` — returns without waiting.
- E30 page list per ARCHITECTURE §8.2: `fetcher.descriptor(unit, VIEW)` (descriptor cache first; offline OK);
  `version` = `{desc.version}.{desc.quality}`; `cached` per page via `caches.pages.contains`; then
  `fetcher.schedule(prefetch.on_page_list(...))` with the next unit from `navigation.neighbours`.
- E31: `hint` → VIEW/NEAR/AHEAD; `fetcher.page(..., timeout_s=GOVERNOR_MAX_WAIT_S[priority])`; on `hint=view`
  also `schedule(prefetch.on_view(...))`. Cache key `page:{unit_id}:{version}:{quality}:{index}`. Serve
  `CachedFile.data` with `Response` (RAM tier → `ram`, promoted disk hit → `disk`, fresh fetch → `miss`);
  headers per §3.3 incl. `X-OneShelf-Cache` and `Server-Timing` (with `disk;dur`). Validation is
  `core.imagecheck.check_image` only; `reader/verify.py` does the full decode later. A stale `v` (older
  version) serves the current version's page (URLs are hints, not identity).
- **Book download state** (EPUB and PDF): the first E30/E32 for a unit whose file is not cached starts
  `fetcher.book(unit, VIEW)` in the background (single-flight) and answers `202 BookPreparing` with
  `received_bytes`/`total_bytes` from `fetcher.book_state`; later calls answer 202 until the file is cached,
  then the normal response. A failed download answers its error once and the next call retries.
- **PDF pages** (`page_source = 'pdf'`): E30 = `renderer.info(path)` once, cached as JSON in `descriptors`
  (`desc:{unit_id}:pdf`) → `PageList` with `aspect`; E31 = the same fetcher path as images, but the task runs
  `renderer.render(path, index, width_px=PDF_RENDER_WIDTH, priority)` → `check_image` → `pages` cache; prefetch
  plans at most `PDF_AHEAD_PAGES` ahead instead of the rest of the chapter. `PdfError` → `BOOK_INVALID`.
- Opening a different unit on the same session calls `fetcher.forget(previous_unit_id)` (tracked per session
  token in memory; best effort).
- E32–E34 EPUB per ARCHITECTURE §8.3: fetch once into `caches.books` (key `book:{unit_id}`) via
  `adapter.book_file` + `fetcher.book(...)`; validation as listed (once, when the file enters the cache); parse
  `container.xml` → OPF (manifest, spine, `page-progression-direction`, `dc:language`) → TOC from EPUB3 nav
  (`epub:type="toc"`) or NCX. Parsed manifest stored as JSON in `book_html` (`manifest:{unit_id}:{SANITIZER_VERSION}`);
  sanitized spine items stored in `book_html` (`spine:{unit_id}:{SANITIZER_VERSION}:{index}`) and served from the
  RAM tier (else disk, promoted); after serving item i, `schedule(prefetch.on_spine(...))`; zip handles in an LRU
  of `EPUB_OPEN_HANDLES`; E34 images read from the zip, checked with `check_image` and kept in the RAM tier
  (`caches.mem`, ns `book_res`, key `res:{unit_id}:{path}`). Spine XHTML: `nh3.clean` with the allowlist below, `clean_content_tags = {script, style,
  title, head, svg, math, object, embed, iframe, noscript, template, form}`, `link_rel=None`, url_schemes
  `{}`; `attribute_filter` rewrites `img src` to E34 URLs (only paths present in the OPF manifest with an
  image media type) and internal `a href` to `#os:{spine_index}:{fragment}`; external links lose `href` and get
  `data-href` text shown after the link text. Allowed tags: `a abbr article aside b bdi bdo blockquote br caption
  cite code col colgroup dd del details dfn div dl dt em figcaption figure footer h1 h2 h3 h4 h5 h6 header hr i img
  ins kbd li mark ol p pre q rp rt ruby s samp section small span strong sub summary sup table tbody td tfoot th
  thead time tr u ul`; attributes `id lang dir title` on all, `alt width height src` on `img`, `colspan rowspan`
  on cells, `href` on `a`. Document wrapper: `<!doctype html><html lang="{lang}" dir="{dir}"><head><meta
  charset="utf-8"></head><body>…</body></html>`.
- E35–E39 progress per ARCHITECTURE §8.5:
  - Write in one `BEGIN IMMEDIATE`: `base_revision == 0` → `INSERT … ON CONFLICT DO NOTHING`; else `UPDATE … WHERE
    profile_id=? AND unit_id=? AND revision=?`; 0 rows → `PROGRESS_CONFLICT` with the current row.
  - New state: `read` if `data.state == 'read'` or `fraction ≥ READ_THRESHOLD` or current state is `read`; else
    `partial`. Locator validated against its type (indices in range, `page_count`/`spine_count` ≥ 1).
    `work_id` filled from the unit's track.
  - E37 `read:false` → state `unread`, locator/fraction NULL; both directions bump revision.
  - E38 `last_unit_id` = most recently updated row for the work.
  - E39: latest row per work (window function), skip works whose shelf entry is completed and works rated
    outside the caller's content filter (`rating_sql`), compute `next_unit_id` with `neighbours` when the latest
    unit is `read`; drop items that are `read` with no next unit.
- Restart warm-up `reader/warm.py` per §4.5, started by `app.py`; never touches the network; never blocks
  readiness.

**Acceptance tests**
- Navigation: duplicate uploads skipped; group preference; external units included; missing units skipped;
  never numeric (units numbered "10", "9", "Extra" stay in source order).
- Pages: cache miss → one upstream call (`X-OneShelf-Cache: miss`); parallel requests for the same page → one
  upstream call; RAM hit → `ram`, zero adapter calls, zero DB queries (count with `sqlite3` trace callback, with the
  SessionStore memo and unit memo warm) and zero disk reads; with the RAM tier emptied, a disk hit → `disk`, zero
  adapter calls, zero DB queries, and the next request is `ram` (promotion); invalid image bytes (HTML, SVG,
  truncated PNG, 70 MP header) → `SOURCE_FAILED`/`CONTENT_TOO_LARGE` and nothing cached; `external` unit →
  `UNIT_NOT_READABLE`; headers per §3.3; versioned URLs change when the fake's descriptor version changes;
  `verify.py` evicts a cached page whose full decode fails (fixture: valid header + corrupt body) from both tiers,
  and reads it from the RAM tier (no file open) when present.
- Warm-up: with pages/descriptors on disk and an empty RAM tier, `warm_on_start` promotes the continue targets'
  descriptor and saved page ±2 into RAM, makes zero adapter calls (`offline()` fake), reads files in path order,
  and stops at `RAM_WARM_MAX_BYTES`.
- Prefetch planner (pure unit tests): E30 schedules the rest of the chapter at AHEAD in reading order skipping
  cached pages, next unit's descriptor + first 3 pages at PREFETCH; `on_view(k)` raises k+1..k+3 and k−1 to NEAR;
  next unit chosen by `neighbours` (duplicate upload skipped), never by number; `forget` drops queued jobs only.
- Fetcher: queue bounded (`PREFETCH_QUEUE_MAX`, lowest-priority oldest dropped); expired jobs dropped after
  `PREFETCH_TASK_TTL_S` (fake clock); a VIEW task is never starved of a worker (all other workers busy with
  PREFETCH → VIEW still starts).
- **Speed (`tests/integration/test_reader_speed.py`, ARCHITECTURE §8.6):**
  - S-2 (RAM tier): warm caches for a fake chapter (E29+E30+E31 once), then switch the fake to `offline()`, drop
    the in-process unit memo and patch disk-tier file reads to raise; E29 + E30 + E31(0) through `TestClient`,
    20 runs, p95 ≤ `TARGET_CACHED_OPEN_MS`; every E31 says `X-OneShelf-Cache: ram`; adapter `calls` unchanged;
    E31 alone p95 ≤ 20 ms.
  - S-3 (RAM tier): same for EPUB: E32 + E33(0) from warmed `books`/`book_html` caches, offline, p95 ≤ 150 ms;
    the sanitizer is called once per spine item across 20 runs (spy).
  - S-6 local (disk tier): same as S-2 with `ram_cache_bytes=0` (RAM tier disabled): every E31 says `disk`,
    zero adapter calls, p95 ≤ `TARGET_DISK_OPEN_MS` (this proves the code path on CI disks; the HDD number is
    P6's live `bench_open.py --cached --cold-ram`).
  - S-4: fake with `latency_s=0.2`, class concurrency 2; E30 queues the rest of a 30-page chapter at AHEAD and
    the next chapter at PREFETCH; then E31(index 20, `hint=view`) completes in ≤ 0.25 s and the fake's `calls`
    show its fetch started before any AHEAD/PREFETCH fetch queued after it; repeat with 30 PREFETCH tasks only.
  - S-5: E30, then immediately E31(index 5, `hint=view`) while page 5 is queued at AHEAD → exactly one
    upstream call for page 5, recorded with priority VIEW at start.
  - Hot path never decodes: `PIL.Image.Image.load`/`verify` patched to raise during E31 → still 200.
- EPUB (fixtures in `tests/fixtures/epub/`): valid book → manifest/TOC/direction; RTL book → `dir="rtl"`;
  hostile book (script, `onload`, `javascript:` href, `<form>`, `<iframe>`, `style` attribute, remote image) →
  none survive; zip bomb, too many entries, `../` entry, missing container → `BOOK_INVALID`; resource path not
  in manifest → 404.
- Progress: first write with `base_revision 0`; second write with stale revision → 409 with `current`; two
  threads writing with the same base → exactly one succeeds; `read` is sticky; mark unread; threshold
  auto-read; invalid locator → 422; work progress; continue ordering, one item per work, next-unit
  suggestion, completed works excluded.
- `test_isolation_p3.py`: profile B reading A's progress gets B's own (empty) state, never A's; B's writes never
  change A's rows; continue lists are disjoint. (Caches are shared content, not personal data: B opening a
  chapter A warmed is a cache hit, by design.)
- `test_book_preparing.py` (`fake-book` and `fake-pdf` with `hold_download()`): E32 / E30 → 202 with growing
  `received_bytes`; one download only for parallel calls; `release_download()` → 200 manifest / `PageList` with 12
  `aspect` values; with `FakePdfRenderer` E31 serves JPEGs through the normal cache (second request `ram`);
  `PdfError("encrypted")` → `BOOK_INVALID`; planner schedules ≤ `PDF_AHEAD_PAGES`; `reading_direction` `rtl` for
  the Arabic fake PDF.
- `test_content_filter_reader.py`: an `erotica` work with progress rows for member B (seeded) → B's E39 omits it
  under the default filter and shows it after the owner allows `erotica`; B's E29 for its unit → 404 under the
  default filter; the progress rows are never deleted by a filter change; unrated (book) works always appear.

---

### P3b — Backend: PDF renderer (server-side, sandboxed)

**Owns:** see §1. **Consumes:** `reader/pdf_types.py` (implements `PdfRenderer`), `core.imagecheck`, defaults.
Written in parallel with P3 against the protocol; `test_pdf_reader.py` is written after rebasing on P3; merges
after P3.

**Skills & references:** `superpowers:test-driven-development`, `superpowers:systematic-debugging` (worker
crashes/timeouts), `superpowers:verification-before-completion` (paste the S-7 local numbers),
`superpowers:requesting-code-review`. References: ARCHITECTURE §8.3a (why server-side; the v1 pdf.js advisory),
API-SEC-008 (untrusted files), API-MEDIA-009 (safe media handling), PERF-FRONTEND-007 (right-sized images),
PERF-CONC-002 (bounded queues), LIB-MANGA-006 / LIB-EBOOK-016 (PDF read as pages).

**Deliverables**
1. `reader/pdf_worker.py`: the child process per §4.5 — RLIMITs first (`RLIMIT_AS = PDF_WORKER_MEM_BYTES`,
   `RLIMIT_CPU = PDF_WORKER_CPU_S`, `RLIMIT_NOFILE` small, `RLIMIT_CORE = 0`), then import pypdfium2; a
   length-prefixed request/response loop on stdin/stdout (no pickle of untrusted data; requests are
   `{op, path, index, width}` JSON, responses a status line + JPEG bytes); `info` = page count + aspect ratios
   (refuses > `PDF_MAX_PAGES` and password-protected files); `render` = one page to RGB JPEG
   (`PDF_JPEG_QUALITY`, height ≤ `PDF_MAX_HEIGHT_PX`); no annotation/form/JavaScript processing beyond what
   PDFium's rasteriser draws; no network import, no file writes.
2. `reader/pdf.py`: `PoolPdfRenderer` — `PDF_RENDER_WORKERS` workers started with `subprocess.Popen([sys.executable,
   "-I", "-m", "oneshelf.reader.pdf_worker"])` (isolated mode, minimal environment, cwd = a temp dir), a
   priority queue with one worker reserved for priorities ≤ `RESERVED_FOR`, per-job wall timeout
   `PDF_PAGE_TIMEOUT_S` (kill, respawn, `PdfError("timeout")`), crash → `PdfError("crashed")` + respawn, an
   `info` LRU in memory keyed by (path, size, mtime), `close()` terminates all workers. `app.py` (P0 stub) wires it
   as `app.state.pdf_renderer`; with `ONESHELF_FAKE_SOURCES=1` it is still the real renderer (the fake PDF is real).
3. `tests/fixtures/pdf/make_fixtures.py` + committed outputs: text-only (Latin + Arabic), image-only (scan-like),
   mixed page sizes, 0 pages, a 50-page file for S-7, encrypted (user password), truncated, a page with a
   JavaScript action and a form field, a huge media box (e.g. 200 × 200 in), a deliberately expensive page
   (thousands of vector paths) for the timeout test. Generated with Pillow and pypdfium2's own writing API at
   test-dev time; each file < 2 MB.

**Acceptance tests**
- `test_pdf_worker.py`: info/render on the fixtures; JPEG passes `check_image`; width = `PDF_RENDER_WIDTH`;
  height cap; encrypted → `encrypted`; truncated/0-page → `invalid`; the JavaScript action is never executed
  (render output identical with and without it; no subprocess/network call — `socket` and `subprocess`
  patched to raise inside the worker in a test mode); RLIMITs read back inside the worker equal the defaults.
- `test_pdf_pool.py`: VIEW job overtakes 10 queued AHEAD jobs; the reserved worker serves VIEW while others are
  busy; timeout kills and respawns (pid changes) and the next job succeeds; a worker killed externally →
  `crashed` once, then recovery; `close()` leaves no child processes.
- `test_pdf_reader.py` (after rebasing on P3; real renderer, `fake-pdf` and the 50-page fixture served by a
  fake adapter): E30 202 → `PageList` with aspects; E31 renders, caches, second request `ram`; **S-7 local**:
  file cached, RAM tier empty → first page (E29 + E30 + E31(0)) p95 ≤ `TARGET_PDF_DISK_OPEN_MS` (render
  included, worker pool warm); from the RAM tier ≤ `TARGET_PDF_RAM_OPEN_MS`; render overhead of a cold first page
  recorded (≤ `TARGET_PDF_RENDER_OVERHEAD_S`).

---

### P4 — Frontend: shell, profiles, home, search, shelf, work, settings

**Owns:** see §1. **Consumes:** §5 entirely (incl. §5.6 tokens and components — read-only), HTTP contract §3,
**`docs/DESIGN.md`** (binding: §1 character, §2 anti-slop list, §3 type, §4 colour, §5 spacing, §6 motion,
§7 the layout of each of these screens on phone and desktop, §8 icons and digits, §9 states, §10 copy in both
languages, §12 accessibility). Where this package text and DESIGN.md differ on looks or copy, DESIGN.md wins;
on behaviour or API, this plan wins; a real conflict goes to the lead.

**Skills & references:** `superpowers:test-driven-development` (each screen's behaviour test first),
`superpowers:systematic-debugging`, `superpowers:verification-before-completion`,
`superpowers:requesting-code-review`. References: UX (UX-NAV-001/006/013, UX-SEARCH-009/010/012,
UX-ERROR-002/003, UX-A11Y-001/003/006/009, UX-PERF-002/005, UX-FORM-004/011/012 inline validation, password
entry, one-time code input — the PIN pad), FEAT (FEAT-PERS-006, FEAT-MEDIA-001/002/003/005, FEAT-SEC-008),
LIB (LIB-UX-001/017/024/029), PERF (PERF-UX-005 likely-next preloading, PERF-FRONTEND-004/005/006).
Arabic/RTL: route via REFERENCE_INDEX §3 "Bilingual Arabic–English interface" (DS, UX) and grep only. Design:
the IDs DESIGN.md cites for these screens (§7, §16).

**Screens and behaviour** (layouts, copy and states exactly as DESIGN.md §7/§9/§10; no new colours, sizes,
shadows or components — ask the lead if one is missing)
- `SetupScreen` (`/setup`): two steps ("1 من 2"); name, avatar picker (the 24 emoji of
  `features/profiles/avatars.ts` + "two letters" — the only emoji in the app, DESIGN S-3), colour (6 swatches),
  language (العربية / English), then **owner PIN**: choose 4–8 digits and confirm (`PinPad` twice; mismatch
  shown inline; hint "6 or more digits is safer"; one sentence on what it protects — the owner profile and
  household settings — and that a forgotten PIN is reset on the server, with the command); creates owner (E3,
  `SetupRequest`) → `/`. There is no default PIN and no "skip".
- `PinPad` / `PinDialog` (`features/profiles/`): ARCHITECTURE §9 "PIN pad" — digit buttons ≥ 44 px plus a
  real `<input type="password" inputmode="numeric" autocomplete="off" maxLength=8>` (paste allowed, Arabic-Indic
  digits normalised by `normalizeDigits`), masked dots, the digit row inside `<bdi dir="ltr">` in both
  languages, submit on Enter; `PIN_INVALID` → "Wrong PIN — {attempts} tries left" and the field cleared;
  `PIN_LOCKED` → disabled with a live countdown from `retry_after` (`aria-live="polite"`); "Forgot PIN?"
  disclosure with `python -m oneshelf.cli reset-owner-pin` (in a copyable `<code dir="ltr">`). The PIN lives only
  in component state, is cleared after every submit and on unmount, never in a URL, query cache, `localStorage`
  or console output.
- `ProfilePickerScreen` (`/profiles`): "Who's reading? / مين يقرأ؟" grid of avatars (large targets, keyboard
  arrows move focus, Enter selects); profiles with `has_pin` show a lock badge and open `PinDialog` (E5 with
  `pin`); others select directly → E5 → `queryClient.clear()` → `next` or `/`. `?unlock=<id>` (from
  `RequireProfile`) opens that profile's `PinDialog` at once, with "Switch profile" to close it. Owner sees
  "Manage profiles" (link to settings section). Remembers UI language of the chosen profile in localStorage.
- `Shell`: desktop sidebar (Home, Search, My shelf, Settings), mobile bottom bar with the same four; skip link;
  avatar menu (profile name, "Switch profile" → E6 then `/profiles`). Applies the profile's `ui_language`
  to `I18nProvider`.
- `HomeScreen`: "Continue reading" row (E39) — card opens `/read/{unit.id}` (or `next_unit_id` when read) with a
  progress bar; the first card's target unit is warmed like the work screen's (below), once per visit; "Recently on your shelf" (E13 `sort=recent`, first 12); empty state links to Search.
- `SearchScreen`: query in the URL (`?q=`), **submitted, not search-as-you-type** (four sources, polite budgets);
  one section per enabled source with `search` capability, ordered as DESIGN.md §7 says (profile's first content
  language `ar`: 3asq, MangaDex, Noor Book, Gutenberg; otherwise MangaDex, Gutenberg, 3asq, Noor Book), each its own query (E20) with `lang` = profile `content_languages`, each filling in as it answers
  (a slow 3asq never holds back MangaDex); per-section loading, error with retry, `CATALOG_BUILDING` shown as
  "Preparing the Gutenberg catalogue…" and auto-retry after `retry_after`; a source with `status: unavailable`
  shows its one-line reason (DESIGN §10 `search.source.unavailable`) instead of a request; "More" loads the next
  page. A pasted `https` URL is sent to every source whose `resolve_url` might accept it — in practice the client
  matches the URL host against each `SourceInfo.homepage_url` host and queries only that source; the single
  result opens directly. Result row: cover, title (reading face), creator, languages, source. Clicking → choose
  language when more than one of the profile's languages is offered (Sheet, default first match) → E22 →
  `/works/{id}`.
- `ShelfScreen`: view tabs (All, Reading, Completed, Favourites) and sort in the URL; local filter box; grid of
  covers with progress; empty states per view.
- `WorkScreen`: header (cover, title, original title, creator, description with "more"), primary button
  "Start" / "Continue: Ch. 12" (from E38 + units), "Add to shelf"/"On your shelf" toggle (E14–E17), favourite and
  completed toggles; track selector (language chips per source; "Add language" from E24 → E25); chapter list
  (E26) laid out as a table of contents (DESIGN §7) with number/title/volume, groups, read state (Lucide check
  for read, partial line), `external` items open the source link in a new tab with a clear label, `missing` items
  marked; **progressive list**: while `catalog.refreshing` the list shows what has arrived plus a quiet
  "loading older chapters… (50 so far)" row at its end and re-polls E26 every `CATALOG_POLL_INTERVAL_MS` (stops
  when false or when the screen unmounts); a book (Noor Book/Gutenberg one-shot) shows "Read" / "Open on Noor
  Book" instead of a chapter list; refresh button (E27) with last-fetched time;
  row menu "Mark read/unread" (E37). Remove-from-shelf confirmation says progress is kept. **Warm-up:** once
  the Start/Continue target unit is known, `queryClient.prefetchQuery(keys.reader(unitId))` (E29, which warms
  that unit server-side) and preload the reader route chunk; never more than that one unit per screen view
  (no warming of every chapter in the list).
- `SettingsScreen`: sections — *My profile* (name, avatar, colour, language; E11), *Reading* (content
  languages multi-select; E12; plus the profile's content filter shown **read-only**, "Set by {owner}"), and
  owner-only *Security* (`ChangePinSection`: current PIN, new PIN, confirm → E40; success note "Other devices
  will ask for the new PIN"), *Profiles* (list, add, edit, delete with a dialog that says what is deleted:
  "Their shelf and progress are deleted. Books and downloads stay."; each row has **Content filter** →
  `ContentFilterEditor`: four checkboxes Safe / Suggestive / Erotica / Pornographic loaded from E41, at least one
  required, the last two labelled "adult", save → E42; the owner's own row included) and *Sources* (enable
  toggle, status line incl. `unavailable` + reason, MangaDex data-saver, Gutenberg "Rebuild catalogue" E21 — no
  content ratings here any more; unrated sources carry the note "لا تصنيف للمحتوى في هذا المصدر" / "This source
  has no content ratings" in the content-filter editor, O-8). Theme (system/light/dark) in *My profile*.
  Non-owners do not see owner sections (the server still enforces).

**Acceptance tests** (each screen rendered in `en` and `ar` at least once; `axe-core` on picker, `PinDialog`,
setup's PIN step, shell, shelf, work):
- Setup → creates owner with the PIN (E3 body has `pin`) and navigates home; validation messages; PIN mismatch
  blocks submit; a PIN shorter than 4 or longer than 8 digits blocks submit; Arabic-Indic digits are sent
  normalised.
- Picker: keyboard selection; selecting a member clears query cache and goes to `next`; selecting the owner
  opens `PinDialog`; correct PIN → E5 with `pin` → `next`; `PIN_INVALID` shows attempts left and clears the
  field; `PIN_LOCKED` disables input and counts down (fake timers); `?unlock=<owner>` opens the dialog directly;
  owner sees "Manage"; the PIN never appears in `localStorage`, the URL or the query cache (inspect all three
  after a submit).
- Shell: nav items, switch profile flow, `dir="rtl"` for an Arabic profile.
- Search: four sources render independently in the DESIGN.md §7 order for an `ar`-first and an `en`-first profile; one failing source shows its error while the
  others show results; a slow source (delayed mock) does not delay the others' rendering; `CATALOG_BUILDING`
  message; an `unavailable` source sends no request and shows its reason; a pasted 3asq URL queries only 3asq
  and opens the work; no request is sent while typing (only on submit); language choice sheet; resolve navigates.
- Shelf: views/sort from URL; empty states.
- Work: start vs continue button text; add/remove shelf; external chapter link; refresh error shows stored list
  plus a notice; progressive list: with `refreshing: true` the list renders the first 50 and polls (fake timers)
  until `refreshing: false`, then stops polling; unmount stops polling; a one-shot book shows "Read"/"Open on
  Noor Book"; mark read invalidates progress; exactly one E29 prefetch for the Start/Continue unit (and none
  for other chapters); navigating to the reader reuses the prefetched E29 (no second request within staleTime).
- Settings: owner sections (Security, Profiles, Sources) hidden for members; a member sees its content filter
  read-only and no control to change it; delete-profile dialog text; source toggle calls E19 (no ratings field);
  change PIN: mismatch blocked, E40 body `{current_pin, new_pin}`, `PIN_INVALID`/`PIN_LOCKED` shown;
  `ContentFilterEditor`: loads E41, cannot save with none checked, saves E42 and invalidates per §5.3.
- Design (DESIGN.md §13–§14): `npm run lint` (incl. `check-design.mjs`) green; no file outside `src/styles/`
  contains a colour literal or physical-direction class; every screen's empty/loading/error state renders the
  DESIGN §10 copy in both languages (snapshot of the text, not the markup).
- **Design review against the DESIGN.md anti-slop list** (acceptance step, lead): screenshots of setup, picker
  (+ PIN dialog), home (empty and filled), search (results, one failing source, one unavailable), shelf (each
  view + empty), work (manga with progressive list, book), settings (owner and member) at 390×844 and 1440×900,
  Arabic/light and English/dark, with fixture data (real Arabic titles, no placeholders); every §2 row S-1…S-18
  answered "pass" in the PR, plus the §14 checklist. Not merged before the lead signs it off.

---

### P5 — Frontend: reader

**Owns:** see §1. **Consumes:** §5 (incl. §5.6 — read-only), E29–E39, E12 (reader preferences),
`src/lib/readerDefaults.ts`, **`docs/DESIGN.md`** (binding for the reader: §4.2 reading themes and reader
canvas/chrome, §6 motion — page turns are instant, §7 reader layout, §10 reader copy, §11 reader ergonomics:
tap zones, swipe, keys, fit modes, long strip, PDF, EPUB, §12 accessibility).

**Skills & references:** `superpowers:test-driven-development` (preload scheduler and progress sync are pure
logic — test first with fake timers), `superpowers:systematic-debugging`,
`superpowers:verification-before-completion`, `superpowers:requesting-code-review`. References: LIB
(LIB-UX-002/004/017/019, LIB-FEATURE-002, LIB-EBOOK-015), UX (UX-MEDIA-002 scrubber, UX-PERF-001/002/005,
UX-A11Y-001/005/012/014), PERF (PERF-FRONTEND-002 fetchpriority, PERF-FRONTEND-004 reserved space,
PERF-FRONTEND-013 virtualization, PERF-UX-002 progressive rendering, PERF-MEDIA-008 `decoding="async"`).

**Behaviour**
- `ReaderRoute` (`/read/:unitId`): loads E29 (usually already prefetched by the work screen); renders
  `PagesReader` (also for `page_source: 'pdf'`, with book chrome: page numbers, no chapter groups), `EpubReader`,
  or a notice for `external` (link to source) / `unavailable`. A `202 BookPreparing` from E30/E32 shows
  `reader.book.preparing` with a determinate `ProgressLine` (`received_bytes/total_bytes`, indeterminate when
  `total_bytes` is null) and re-polls every second until the page list or manifest arrives. Full-screen, own
  chrome; back goes to `/works/{work.id}`. Progress (E35) loads in parallel and never blocks the first page.
- `usePagePreloader(pages, index)` (pure scheduler + thin hook): the current page is requested first
  (`<img fetchpriority="high" decoding="async">`, URL with `hint=view`); only after it loads or errors are
  preloads issued for the next `READER_CLIENT_PRELOAD_AHEAD` and previous `READER_CLIENT_PRELOAD_BEHIND` pages
  (`hint=near`), at most `READER_CLIENT_MAX_INFLIGHT` image requests in flight; when the index moves, preloads
  no longer in the window are cancelled (`img.src = ''`) and the new current page jumps the queue. No other
  page requests are made by the client (the server warms the rest of the chapter itself). On the end card,
  the next unit's E29 + E30 are prefetched with TanStack Query (cheap: server-side warm).
- `performance.mark('reader:open')` on route enter and `performance.measure('reader:first-page', …)` on the
  first page's `load`; shown in a small debug line when `localStorage['oneshelf.debug'] === '1'` (used by P6
  to confirm S-1 on a real phone).
- `useProgressSync(unitId, workId)`: loads E35 on mount, on `visibilitychange→visible` and on window `focus`;
  `save(locator, fraction, state?)` debounced 1.5 s and flushed on chapter end, unmount and
  `visibilitychange→hidden` (`api.beacon`). Keeps `baseRevision`; on 409 or when a refetch shows a newer
  revision with a different locator, exposes `conflict = { server: Progress }` instead of saving.
  `ConflictDialog`: "You reached {where} on {device} {time} — Go there / Stay here" (`where` = "page 42" or
  "chapter 3 · 40%"; device = `client_label` or "another device"). Go there → jump to server locator and adopt its
  revision; Stay here → re-save with `base_revision = server.revision`. After a successful save, invalidate per
  §5.3. `client_id`/`client_label` from `src/lib/clientId.ts`.
- `PagesReader`: modes `vertical` (continuous strip; only a window of pages mounted — 3 before, 6 after — with
  height placeholders that keep the last known aspect ratio, default 2:3, so nothing jumps) and `paged`
  (single page, direction `ltr`/`rtl` from preference or `reading_direction`); fit width / whole page (`height`)
  / original per DESIGN §11 (defaults: phone portrait manga `width`, desktop and PDF `height`); native pinch-zoom
  never disabled; double-tap 2× in paged mode; vertical strip with **no gaps** between pages, width capped at
  720 px on desktop; placeholders use `aspect` from E30 when present; preloading only via `usePagePreloader`;
  a page that fails shows an inline "Retry" (re-requests with `hint=view`), never a blank; tap zones and swipe
  follow the **work's** direction, not the UI language (DESIGN §11 table: RTL paged → left third = next, finger
  moving left→right = next; LTR the mirror; middle toggles chrome; long strip has no turn zones); keys: arrows (respecting
  direction), Space/Shift+Space, Home/End, `f` fullscreen, Esc closes panels; counter in `<bdi dir="ltr">`
  ("3 / 18"); scrubber (`input type=range`, labelled, follows direction); chrome auto-hides after 3 s, hidden
  chrome is `inert`; end-of-chapter card with "Next: …" (focus on it) and "Mark as read". Restores
  `page_index` from progress on open; saves on page change. Settings panel writes preferences via E12.
- `EpubReader`: loads E32; renders the current spine item in `<iframe sandbox="allow-same-origin"
  src={spine.url}>`; on load injects the reading stylesheet (theme light/sepia/dark, serif/sans with Arabic
  fallbacks, `font_scale`, `line_height`, max line length ~70ch, images max-width 100%) and attaches scroll and
  click listeners to the iframe document; fonts are the self-hosted reading faces (Noto Naskh Arabic / Literata
  via `fonts.css`, never a CDN) and the theme colours come from the DESIGN §4.2 reading tokens; `#os:{i}:{frag}` links navigate spine/fragment; `data-href` links are
  shown as text with a copy button (no navigation). Progress: `progression = scrollTop / (scrollHeight -
  clientHeight)`, `fraction = (spine_index + progression) / spine_count`; restore by setting scroll after load.
  Prev/next spine buttons and keys; TOC drawer (E32 `toc`); settings panel (E12 `reader_book`). `dir` from the
  manifest.
- Respect `prefers-reduced-motion` (no animated page transitions).

**Acceptance tests**
- Route picks the right reader for each `kind`; external notice has the link.
- Pages: restores the saved page; keyboard in `ltr` and `rtl` moves the right way; tap zones; counter isolated;
  window virtualisation mounts a bounded number of `<img>`; end card + next navigation (and next-unit
  prefetch); preference change calls E12.
- Preloader (pure scheduler, fake timers): the first request is the current page with `hint=view`; no preload
  starts before it settles; never more than `READER_CLIENT_MAX_INFLIGHT` in flight; jumping from page 2 to
  page 15 cancels out-of-window preloads and requests page 15 first; total requests for opening a 40-page
  chapter at page 0 ≤ 1 + AHEAD + BEHIND until the user moves; the first page is rendered while E35 is still
  pending.
- Progress sync: debounce (fake timers); flush on `visibilitychange` hidden uses beacon; 409 shows the conflict
  dialog; Go there jumps; Stay here re-sends with the server revision; refetch on focus with a newer revision
  shows the dialog; no dialog when locators are equal.
- EPUB: iframe has exactly `sandbox="allow-same-origin"`; stylesheet injected; internal link navigation; progress
  fraction math (unit test of a pure helper); TOC navigation; RTL book sets `dir`.
- axe-core clean on reader chrome and dialogs.
- Direction matrix (DESIGN §11): for an RTL work in an English UI and an LTR work in an Arabic UI, tap on the
  left third, swipe in both directions and ←/→ keys each move the expected way; scrubber fills from the work's
  start side; long strip ignores turn zones.
- PDF: `202 BookPreparing` → progress line with the percentage (Western digits in Arabic) → pages; `aspect`
  placeholders prevent layout shift (no height change on image load); fit defaults to whole page.
- Design (DESIGN.md §13–§14): `npm run lint` green; reader chrome uses only reader tokens; no transition on page
  turns; reduced motion removes the chrome fade.
- **Design review against the DESIGN.md anti-slop list** (acceptance step, lead): screenshots of the paged RTL
  manga, paged LTR comic, long strip, PDF (preparing + page), EPUB in paper/sepia/night, end-of-chapter card,
  conflict dialog, at 390×844 and 1440×900, Arabic and English; every §2 row S-1…S-18 answered "pass", plus the
  §14 checklist. Not merged before the lead signs it off.

---

### P6 — Integration, deploy, smoke, live bench (after P1–P5 incl. P2a/P2b/P3b merge)

**Skills & references:** `superpowers:systematic-debugging` (every integration bug), `superpowers:verification-
before-completion` (smoke + bench output pasted), `superpowers:requesting-code-review`; for the final merge
`superpowers:finishing-a-development-branch`. References: ARCH (ARCH-DEPLOY-001/002, ARCH-SELFHOST-011),
PERF (PERF-BENCH-003/004/005 warm-up, repetitions, percentiles; PERF-DISK-001/003/007/011 measure the HDDs,
fsync cost, separate the database/cache/content spindles, noatime; PERF-MEM-009/010 memory limit and RSS soak;
PERF-PROFILE-006 py-spy if S-1 fails), LIB-UX-034 (resource-limit guidance in docs), FEAT-SEC-002 (document the
PIN recovery path honestly).

**Deliverables**
- `deploy/Containerfile` (node:22 build stage → python:3.13-slim; `uv sync --frozen --no-dev`; non-root uid
  10001; `ONESHELF_DATA_DIR=/data`, `ONESHELF_WEB_DIR=/app/web`; `HEALTHCHECK` on `/api/ready`), `deploy/compose.yaml`
  (`container_name: oneshelf` so the documented `podman exec -it oneshelf …` works; host network; `/data`
  bind-mounted from a directory on the first 500 GB HDD and `/cache` from the second
  500 GB HDD with `ONESHELF_CACHE_DIR=/cache`, each with a comment explaining the split (ARCHITECTURE §8.4/§12;
  one disk also works); `ONESHELF_RAM_CACHE_MIB` (commented, default 2048); no memory limit, or a commented
  one ≥ RAM cap + 1 GiB; restart unless-stopped, env file), `deploy/.env.example` (no PIN variable — a comment
  says the PIN is set in the first-run UI).
- `README.md` (English + Arabic): what it is, install on the server, update, where data lives (three HDDs: why
  the database, the cache and later downloads sit on different disks; `noatime`; a cheap SSD as an optional
  future upgrade that only moves mount points), the RAM cache and how to size it, how to back it up before
  phase 3, how to open it from a phone, the four sources and what each can do (incl. Noor Book's honest
  states: readable / external only / unavailable from this network), **the owner PIN** (set at first run; what it protects; that profiles
  are not a security boundary otherwise) and **"Forgot the owner PIN?"**: `podman exec -it oneshelf python -m
  oneshelf.cli reset-owner-pin` (Docker: `docker exec -it …`), what it does and that it needs console access to
  the server.
- `backend/scripts/bench_open.py` (live, home server only; never in CI): for N (default 5) MangaDex chapters
  not in the cache (picked from a search the owner can override with `--chapter`), measures E29 → E30 →
  E31(0, `hint=view`) wall-clock to last byte, prints per-chapter numbers with `Server-Timing` and the
  median, exits non-zero if the median or any single run exceeds `TARGET_FIRST_PAGE_COLD_S` (S-1); a
  `--cached` mode re-opens the same chapters from the RAM tier (expects ≤ `TARGET_CACHED_OPEN_MS`, S-2 live,
  every E31 `ram`); `--cached --cold-ram` re-opens them after the server was restarted (or with
  `ONESHELF_RAM_CACHE_MIB=0`) so they come from the HDD (expects ≤ `TARGET_DISK_OPEN_MS`, S-6, every E31 `disk`),
  printing the instructions to optionally drop the OS page cache first (`sync; echo 3 >
  /proc/sys/vm/drop_caches`, root, host) and recording both numbers. It makes no more requests than a person
  opening those chapters would (no load testing against MangaDex).
  `--source 3asq` does the same for 5 cold 3asq chapters (chapter list already stored; S-1a, median ≤
  `TARGET_FIRST_PAGE_COLD_3ASQ_S`, timings split into chapter HTML on `site` and first image on `uploads`);
  `--source noorbook` (only if O-10 made Noor Book readable) records the PDF download time and the render
  overhead of page 0 separately, then reopens from disk and RAM (S-7). Budgets are never raised to pass a target;
  a miss is measured (`Server-Timing`, py-spy) and reported.
- `backend/scripts/soak_rss.py` (home server): opens ~200 cached chapters through the API and samples the
  process RSS and `MemCache.stats()` (via the logs or `/proc`) — RSS must level off ≤ RAM cap + 1 GiB
  `[PERF-MEM-010]`; numbers recorded in the ledger.
- `backend/scripts/smoke.py`: drives a running instance (fake sources) through ROADMAP phase-1 exit criteria
  1, 2, 5, 6, 11 and 12 (plus the fake equivalents of 3 and 4: `fake-long` progressive list, `fake-pdf`
  preparing → pages, a `set_status("unavailable")` source) with two cookie jars as two "devices" (it generates a random owner PIN for the run and never
  prints it; it only works on an empty database).
- Run the full suites, fix integration bugs (each fix listed in the PR with the owning package named), run live
  tests and `bench_open.py` on the home server and record the results (robots verdicts, verified limits,
  S-1, S-2 live and S-6 numbers, HTTP version used per host, the HDD commit time from
  `tests/unit/db/test_commit_timing.py` run against `/data`, `iostat -x` during the bench) in the per-source
  ledgers (`docs/source-ledger/<source>.md`) and the index `docs/source-ledger.md`. Also open one MangaDex and
  one 3asq chapter on a phone with `oneshelf.debug=1` and note the `reader:first-page` measure.
- Final design review: the full DESIGN.md §14 screenshot set of the integrated app (every screen, both widths,
  Arabic/light and English/dark, reader in all three themes and both directions) committed under
  `docs/design-review/phase-1/`, each §2 anti-slop row answered for the whole app; the lead signs off.
- Smoke additions: setup with a PIN; device 2 cannot open the owner profile without it; a wrong PIN ×5 locks that
  device; the member's search hides an `erotica` fake work until the owner allows it.

**Exit:** ROADMAP phase-1 exit criteria 1–13 demonstrated (10 = speed S-1, S-1a, S-2…S-7; 13 = design review);
O-1…O-3 implemented as resolved on 2026-12-19 (ARCHITECTURE §15); verification items O-4…O-6, O-9, O-10 recorded
in the ledgers or listed in the PR as still open; owner decisions O-7/O-8 either answered and implemented by a
lead PR or listed as open with the current behaviour stated (Noor Book `unavailable` / unrated sources visible to
all); lead review passed.
