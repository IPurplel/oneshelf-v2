# OneShelf v2 — working rules for agents

OneShelf v2 is a self-hosted reading library for one household on a home LAN: manga/comics read as image
pages, books read as EPUB or as PDF pages rendered on the server, with Netflix-style profiles (no passwords
until the owner turns on an account per person, ARCHITECTURE §4.6; the owner profile has a PIN, and the owner sets
each profile's content filter). Phase-1 sources: MangaDex,
Project Gutenberg, 3asq (العاشق) and Noor Book (نور بوك); the other five v1 sources follow in phase 2.
Arabic comes first in the UI. Opening a book or chapter must be fast (ARCHITECTURE §1 goal 6, §8.6) on a
server with **no SSD** (three HDDs, 64 GB RAM): speed comes from the RAM cache tier and from never writing on a
read path. Read `docs/ARCHITECTURE.md` before changing anything, and the current phase plan in `docs/plan/`
before starting a work package. **Read `docs/DESIGN.md` in full before any frontend work** (any file under
`frontend/`, any UI string, any screenshot). Then follow "How agents work here" below — it is mandatory.

## How agents work here (mandatory for every agent: workers, reviewers, the lead)

Skills and references do **not** trigger by themselves in this project. Invoke them explicitly, every time.

**Skills** — call each with the Skill tool at the moment named, and say in your report/PR that you did:

| When | Skill |
|---|---|
| Before writing any implementation code (feature or bug fix) | `superpowers:test-driven-development` — write the failing test first |
| A test fails unexpectedly, or you meet any bug or odd behaviour | `superpowers:systematic-debugging` — before proposing a fix |
| Before saying a package (or any step) is done, fixed or passing | `superpowers:verification-before-completion` — run the commands below and paste their output |
| When the package is complete, before asking for merge | `superpowers:requesting-code-review` |

**Reference library** (`/home/user/refs/`):

1. Read `/home/user/refs/REFERENCE_INDEX.md` first (it is short; it is the only file you read whole).
2. Pick the **smallest** set of libraries for your task (its §3 routing table). Your package's
   "Skills & references" line in the phase plan names the starting set.
3. `grep`/`rg` by ID or heading inside those files (e.g. `rg -n "PERF-CACHE-004" PERFORMANCE_REFERENCE_LIBRARY.md`,
   `rg -n "^## " FILE`). **Never load a whole library file** (they are 15–165 KB).
4. Read only the matching excerpt (offset/limit).
5. Open an original source only to verify a factual, performance or security claim.
6. Do not load unrelated libraries.
7. **Never invent reference IDs** or what a reference says; if a needed ID does not exist, say so.

Project requirements (this file, ARCHITECTURE, the phase plan) override the library. Every PR description
has a **References** section listing the IDs you actually used and how (one line each), and a **Skills**
section listing the skills you invoked.

## Stack

- Backend: Python 3.13, FastAPI, Pydantic 2, stdlib `sqlite3` (WAL), httpx (sync, `http2` extra), Pillow,
  selectolax (HTML sources), pypdfium2 (PDF pages, in sandboxed worker processes), `uv` for envs.
- Frontend: React 19, TypeScript, Vite 8, Tailwind 4, react-router, TanStack Query, Biome, Vitest, Lucide icons,
  self-hosted `@fontsource` fonts (IBM Plex Sans Arabic / Plex Sans for UI, Noto Naskh Arabic / Literata for
  reading). Design tokens only from `frontend/src/styles/tokens.css` (DESIGN.md §13).
- Deploy: one container (Podman or Docker), SPA served from the API origin.

## Commands

```sh
# backend (from backend/)
uv sync
uv run ruff check . && uv run ruff format --check . && uv run mypy oneshelf
uv run pytest                     # offline, includes the speed tests; live tests need ONESHELF_LIVE=1 and -m live
ONESHELF_DATA_DIR=.dev-data ONESHELF_FAKE_SOURCES=1 uv run python -m oneshelf   # http://127.0.0.1:8420
                                  # first run: the setup screen asks you to choose the owner PIN (there is no default)
uv run python -m oneshelf.cli reset-owner-pin   # forgotten owner PIN (prompts; never pass the PIN as an argument)
uv run python -m oneshelf.cli reset-owner-password   # same, for the owner's password once accounts are on
uv run python scripts/bench_open.py --base http://<server>:8420   # live open-time check (home server only;
                                  # --cached = RAM tier, --cached --cold-ram = HDD tier,
                                  # --source 3asq / noorbook for S-1a / S-7)

# frontend (from frontend/)
npm ci
npm run lint && npm run typecheck && npm test && npm run build
                                  # lint = Biome + scripts/check-design.mjs (DESIGN.md §13); test includes tokens.test.ts
npm run dev                       # http://localhost:5173, proxies /api to 8420; /dev/design shows every component
```

A change is done only when the lint, type-check, test and build commands above pass for the side you
touched (run them under `superpowers:verification-before-completion` and show the output). A frontend change
is done only after the **design review against the DESIGN.md anti-slop list** (DESIGN.md §2 and §14:
screenshots at 390×844 and 1440×900, Arabic/light and English/dark, attached to the PR). `bench_open.py`
is a home-server live check, run by P6 and the lead, not a per-change gate.

## Conventions

- **Own your files.** In a work package, edit only the files your package owns (see the plan). Shared
  contracts (`backend/oneshelf/api/schemas.py`, `backend/oneshelf/sources/base.py`, `sources/governor.py`,
  `core/imagecheck.py`, `core/diskcache.py`, `core/memcache.py`, `profiles/{session_repo,settings_repo,pin}.py`,
  `api/deps.py`, `settings/defaults.py`, the SQL migrations, `reader/pdf_types.py`, `tests/fakes/source_http.py`,
  `frontend/src/api/types.ts`, `frontend/src/api/keys.ts`, `frontend/src/styles/{tokens.css,fonts.css,tokens.test.ts}`,
  `frontend/scripts/check-design.mjs`; full list in the phase plan §0) change only
  through the lead; if a contract is wrong, stop and report instead of working around it.
- **SQL lives only in modules named `*repo*.py` or `catalog_*.py`**, always parameterized.
  Every query on a per-profile table filters by `profile_id`. Never edit a published migration; add a new
  numbered one.
- **Defaults live only in `backend/oneshelf/settings/defaults.py`.** Do not repeat a magic number elsewhere.
- Errors leave the API as problem JSON with a stable `code` (see ARCHITECTURE §6). The frontend maps codes to
  translated text; never show raw server messages or stack traces.
- Route handlers are thin: logic in services, I/O in repos/adapters.
- Owner-only actions use the `require_owner` dependency (owner profile **and** a PIN-unlocked session). Per-profile
  data is never readable or writable by another profile (404, not 403). Every list or entry point served to a
  profile applies its content filter (ARCHITECTURE §4.5); only the owner changes a filter.
- **The owner PIN is never a fixed value**: not in code, config, env, compose, seed data or fixtures (tests use
  `factories.random_pin()`); it is only ever stored as `profiles.pin_hash` (scrypt); PIN fields are `SecretStr`;
  never log request bodies, PINs or hashes, never echo a PIN in an error (ARCHITECTURE §4.4, P-8).

## Arabic / English

- Every UI string lives in `frontend/src/i18n/strings/<area>.ts` with both `en` and `ar`; the `ar` object is
  typed against `en`, so a missing key is a type error. No hard-coded UI text in components.
- `<html lang dir>` follows the active profile's UI language. Use logical CSS only (`ms-*`, `pe-*`,
  `start-*`, `text-start`); never `left/right` for layout. Isolate LTR fragments (numbers, sizes, URLs) with
  `<bdi>` or `dir="auto"`. Plurals via `Intl.PluralRules`.
- Book/page reading direction is content metadata, independent of UI direction: reader tap zones, swipes and
  arrow keys follow the *work's* direction (DESIGN.md §11).
- Numbers render with Western digits in both languages (`Intl` locale `ar-u-nu-latn`); Arabic-Indic digits are
  accepted in every input (DESIGN.md §8.3).

## Design — non-negotiable (DESIGN.md)

- Read `docs/DESIGN.md` before frontend work. It is binding for looks, layout, motion and copy; the phase plan
  is binding for behaviour and API.
- No "AI slop": no gradients, glassmorphism/backdrop blur, glows, emoji as icons, decorative card grids with
  shadows, lorem ipsum or placeholder content, generic marketing copy, uppercase/tracked labels, a third accent
  colour — the full list is DESIGN.md §2 (S-1…S-18), enforced by `check-design.mjs` and the design review.
- Colours, sizes, radii, shadows and durations come only from `tokens.css`; components only from the small set in
  DESIGN.md §13 / plan §5.5. Missing a token or component → ask the lead, never improvise one.

## Sources and network — non-negotiable

- Every outbound request goes through `oneshelf.sources.http` (egress policy + robots gate + host-class
  governor + pooled client). No adapter or service creates its own HTTP client.
- **Never fetch a path that the host's robots.txt disallows** for our user agent — POST requests included,
  and a robots `Crawl-delay` is honoured. The only exceptions are the owner-approved URL prefixes in
  `defaults.ROBOTS_OWNER_EXCEPTIONS` (MangaDex's documented reader API, 2026-12-22; arXiv's
  documented query API, 2026-12-23); never add one without the owner. If robots blocks a capability, the capability is absent; record it in
  the source's ledger `docs/source-ledger/<source>.md` (index: `docs/source-ledger.md`). Do not work around it.
- Respect each source's published rate limits **per host class** and `Retry-After`. Honest User-Agent;
  never a browser UA. Speed never comes from raising a budget above a published limit.
- No stealth, fingerprint evasion, TLS/HTTP fingerprint impersonation (e.g. curl_cffi `impersonate=`),
  headless browsers or browser automation, scraping of a site's anti-automation tokens, CAPTCHA solving, login
  automation, paywall or DRM bypass, ever (P-10). v1's Noor Book code did some of these; do not port it. A
  transport other than httpx needs a recorded owner decision (ARCHITECTURE O-7).
- Each source has a ledger file with its verified limits, robots verdict per path, headers and fixture
  provenance; adapters are tested against fixtures through `FakeSourceHttp` (`tests/fakes/source_http.py`).
- Tests never touch the network. Use recorded fixtures under `backend/tests/fixtures/sources/`. Live checks
  are opt-in (`ONESHELF_LIVE=1`, marker `live`).
- Content from sources is untrusted: images are validated, source HTML is parsed as data only, EPUB HTML is
  sanitized server-side and rendered without scripts, PDFs are opened only in resource-limited worker processes
  (`reader/pdf_worker.py`) and reach the browser as validated JPEGs (P-11).

## Speed rules (reader hot path)

- The page or chapter on screen never waits behind prefetch or background work (P-6). Use the `Priority`
  levels exactly as ARCHITECTURE §7.2 defines them; never give prefetch VIEW/NEAR priority.
- A cache hit touches neither the network nor the database; a RAM-tier hit not even the disk (P-7). **No
  database write on any read path** — the database is on an HDD and every commit waits for an fsync; batch
  in memory and flush in the background (session activity, cache access times). Cache hits are served as bytes
  from the RAM tier (`MemCache`), promoted from the disk tier on a disk hit.
- Hot-path image validation is `core.imagecheck` only (magic bytes, header-only size, bomb limits, trailer).
  No `Image.verify()`/`load()` on the request path; full decode belongs to `reader/verify.py`.
- Single-flight every expensive fetch; promote, don't duplicate.
- Performance claims need numbers: tests for S-2…S-5 and the local halves of S-6/S-7, `bench_open.py` for S-1,
  S-1a (3asq) and the HDD/live halves of S-6/S-7. Measure before optimising. Never lower SQLite `synchronous` without the owner's approval.

## Tests are required

Every behaviour change ships with tests: pytest for backend (unit + `TestClient` integration), Vitest +
Testing Library for frontend. Bug fixes start with a failing test. Keep the suite offline and fast.

## Git

Work on a branch per package (`p<N>-<slug>`), small commits, PR into `main`. Never commit `.dev-data/`,
`.env`, databases, caches or `node_modules/`. PR descriptions: what changed, test/command output (from
verification-before-completion), **References**, **Skills**, anything deferred.

## Commits and authorship (owner rule, non-negotiable)

- Never add `Co-Authored-By`, `Claude-Session` or any other AI attribution trailer to commit messages.
- Commits are authored as the repo-local git identity (`IPurplel`); never change `user.name`/`user.email`.
- Claude must not appear in the repository's contributors list.
