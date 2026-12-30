# OneShelf v2 — Architecture

Status: accepted for phase 1 · Owner: the household admin ("owner" profile) · Last revised: 2026-12-19
(rev 2: fast opening is a phase-1 goal, host-class rate limits, verified robots facts, open items §15;
rev 3: owner answers O-1…O-3 — per-profile content filter, HDD-only server with a RAM cache tier, owner PIN
in phase 1; rev 4: owner decisions of 2026-12-19 — all nine v1 sources return, 3asq and Noor Book join
MangaDex and Gutenberg in phase 1, PDF reading (server-side page rendering) is back in phase 1, the UI is
redesigned under `docs/DESIGN.md`)

This document is the contract for how OneShelf v2 is built. The phase plans in `docs/plan/` implement it;
`docs/ROADMAP.md` sequences it. v1 (`IPurplel/OneShelf`) is a behavioural reference only: its lessons and
invariants are carried over (§10), its code and file layout are not. Reference-library IDs in brackets
(e.g. `[LIB-FEATURE-002]`) point into the owner's reference library (`/home/user/refs`, see §14).

---

## 1. Goals and non-goals

**Goals**

1. A calm personal reading place for one household: search a source, open a work, read it, and pick up
   exactly where you left off on any device in the house `[LIB-FEATURE-002, FEAT-MEDIA-003]`.
2. Several people, no email, and no passwords unless the owner turns accounts on (§4.6): a "Who's reading?" picker `[FEAT-PERS-006]`. Only the owner
   profile is locked, by a numeric PIN the owner chooses at first run (§4.4). Content is shared and
   fetched once; everything personal (shelf, progress, content filter, later follows/collections/notes) is
   per profile `[LIB-FEATURE-010, DB-MODEL-003]`. The owner sets each profile's MangaDex content filter
   (§4.5) `[FEAT-SEC-008]`.
3. Arabic and English UI from day one, RTL-correct, Arabic-first in design (`docs/DESIGN.md`).
4. Polite sources: official APIs or offered feeds where they exist (MangaDex, Gutenberg), and the plain public
   HTML a browser would load where they do not (3asq, Noor Book — owner decision 2026-12-19: personal home-LAN
   use, the owner accepts the content risk); robots.txt obeyed for every host and path, per-host budgets kept
   conservative, no stealth of any kind. Fast because of priorities and caches, not because it pushes harder.
   The v1 sources exist in v2: four in phase 1, WEBTOON, Tapas, Hindawi/Safahat and Standard Ebooks in phase 2
   (ROADMAP); arXiv was one until the owner ruled academic sites out (2026-12-24, `docs/source-ledger.md`).
5. Small enough that a few agents can build it in parallel and one person can run it on a home server
   (i5-13500, 64 GB RAM, no GPU, **no SSD**: three HDDs, 2 × 500 GB + 1 × 1 TB — owner answer O-2,
   2026-12-19).
6. **Opening is fast** (the owner's main complaint about v1). Targets, measured not assumed (§8.6):
   first page of a cold MangaDex chapter visible in **≤ 2 s** on the home server; a page or EPUB chapter
   still in the **RAM cache tier** (recently read or prefetched; ~2 GiB by default) visible in **≤ 150 ms**,
   also with the network down; one read before but since evicted from RAM (or before a restart) comes from
   the HDD cache — expected ~50–300 ms, target ≤ 400 ms p95 on idle disks (S-6, honest HDD numbers in
   §8.6); the same tiers serve 3asq chapters and rendered Noor Book PDF pages (targets S-1a and S-7);
   prefetching **never** delays the page on screen. Speed comes from priorities, per-host budgets,
   connection reuse, a RAM tier in front of the disk caches and cheap validation — never from exceeding a
   source's limits.

**Non-goals (phase 1 and by default)**

- Public hosting, sign-up, email, passwords, social features, ads, telemetry. (The owner PIN is a local
  lock on one profile, not an account password: no username, no email, no recovery by mail.)
- Executable third-party plugins, a plugin registry, an adapter generator, headless browsers
  (Playwright), TLS/browser fingerprint impersonation (v1's `curl_cffi` `impersonate="chrome"`), scraping
  site-generated anti-automation tokens. All v1 features that existed to support untrusted community adapters
  or sites that resist automation are dropped (§13). The one transport question left open is Noor Book's
  Encrypted Client Hello need (§7.3, open item O-7): it is decided on the home server, and even if adopted it
  never impersonates a browser.
- Any bypass of robots.txt, rate limits, logins, paywalls, CAPTCHAs or DRM.
- Microservices, Redis, message brokers, Postgres (for now) `[ARCH-EVOL-001, ARCH-SELFHOST-005/007]`.

---

## 2. System overview

```
 Phones / PCs on the home LAN (browser, SPA)
        │  HTTP/JSON, same origin, session cookie
        ▼
 ┌──────────────────────── one container, one process (uvicorn) ────────────────────────┐
 │ Middleware: TrustedNetwork → HostGuard → OriginCheck                                  │
 │ FastAPI routers (/api/...)                      Static SPA (/, after /api)            │
 │   │ dependencies: get_conn, current_profile, require_profile, require_owner          │
 │   ▼                                                                                   │
 │ Services: profiles (+ PIN guard, content filter) · shelf · catalog · reader · progress │
 │   │  SessionStore (in-memory session memo + batched activity flush)                    │
 │   │                    │                     │                                         │
 │   │                    │          ReaderFetcher (priority queue, single-flight,        │
 │   │                    │          promotion, prefetch planner, worker threads)          │
 │   ▼                    ▼                     ▼                                         │
 │ SQLite (HDD)        RAM tier (MemCache, byte-capped LRU,     SourceRegistry             │
 │ (data/oneshelf.db)   default 2 GiB): pages · descriptors ·   ├ MangaDexAdapter          │
 │   WAL, one file      book_html · covers                      ├ GutenbergAdapter         │
 │                        │ miss                                ├ ThreeAsqAdapter (3asq)   │
 │                     Disk caches (cache dir, HDD): pages ·    ├ NoorBookAdapter          │
 │                       descriptors · books (EPUB + PDF) ·     └ FakeAdapter (dev/tests)  │
 │                       book_html · covers (LRU, capped)                                   │
 │                     PdfRenderer (sandboxed worker processes, pypdfium2) → pages tier      │
 │                                                                  │                     │
 │       SourceHttp = EgressPolicy + RobotsGate + Governor (per host class) + ClientPool  │
 │                    (keep-alive, HTTP/2 where offered, one client per host)             │
 └──────────────────────────────────────────────────────────────────┼─────────────────────┘
                                                                    ▼
                    api.mangadex.org (classes api, athome) · *.mangadex.network (nodes, one budget
                    per node host) · uploads.mangadex.org (uploads) · api.mangadex.network (report,
                    only if the docs require it) · www.gutenberg.org (gutenberg) · 3asq.online (site,
                    uploads) · www.noor-book.com (site, covers, files — file host confirmed on the home
                    server, O-10)
```

A **modular monolith** with enforced module boundaries and one shared database `[ARCH-APP-003,
ARCH-DATA-002]`: one deployable, in-process calls, no distribution. Background work (Gutenberg catalogue
build, page/next-chapter prefetch, cache eviction and off-path image verification; later follow checks and
downloads) runs in in-process threads, with a job table only when it must survive restarts
`[ARCH-SELFHOST-006, PERF-BACKEND-011]`. Prefetch work is disposable and never persisted. The one
exception to "in-process": PDF pages are rendered by a small pool of **worker processes** (§8.3a), because
parsing an untrusted PDF must be able to crash, run out of memory or time out without taking the server with
it. SQLite is the default database for one machine and a
handful of writers `[ARCH-SELFHOST-001, ARCH-DATA-009]`.

The SPA is built into the image and served by the same app after the API routers, so there is no CORS
and the Origin check is meaningful (kept from v1 ADR 0001). Unknown `/api/*` paths return a JSON 404,
never `index.html`.

---

## 3. Module layout

```
oneshelf-v2/
├── CLAUDE.md
├── docs/            ARCHITECTURE.md, DESIGN.md, ROADMAP.md, plan/phase-N.md, source-ledger.md (index) +
│                    source-ledger/<source>.md (one file per source), adr/
├── backend/
│   ├── pyproject.toml, uv.lock
│   ├── oneshelf/
│   │   ├── __main__.py           uvicorn entry (reads Config)
│   │   ├── app.py                create_app(config, registry=None): middleware, routers, SPA, lifespan
│   │   ├── config.py             Config dataclass from ONESHELF_* env
│   │   ├── cli.py                `python -m oneshelf.cli reset-owner-pin` (server-side PIN recovery, §4.4)
│   │   ├── core/                 ids, clock, errors (ApiError + handlers), text (normalize_key), diskcache,
│   │   │                         memcache (RAM tier), imagecheck (hot-path image validation, no full decode)
│   │   ├── db/                   connection.py, migrate.py, migrations/NNNN_*.sql
│   │   ├── settings/defaults.py  every default value, nowhere else
│   │   ├── api/                  deps.py, middleware.py, schemas.py (all response/request models),
│   │   │                         system.py, profiles.py, shelf.py, sources.py, works.py, covers.py,
│   │   │                         reader.py, progress.py, (phase 3) downloads.py, storage.py, imports.py,
│   │   │                         backups.py, (phase 4) follows.py, notifications.py, events.py   (thin routers)
│   │   ├── profiles/             models.py, session_repo.py (+ SessionStore), settings_repo.py (content
│   │   │                         filter read), repo.py, service.py, pin.py (scrypt), pin_guard.py (lockouts)
│   │   ├── library/              shelf_repo.py, catalog_read.py, catalog_write.py, catalog.py,
│   │   │                         catalog_trust.py (phase 4, INV-1 suspicious catalogue)
│   │   ├── sources/              base.py (contract), registry_core.py, sources_repo.py, registry.py,
│   │   │                         http.py, policy.py, robots.py, governor.py, search_cache.py, html.py (safe
│   │   │                         HTML parsing helpers), mangadex.py, gutenberg/ (adapter.py, catalog_index.py),
│   │   │                         threeasq.py (3asq), noorbook.py (Noor Book), fake.py
│   │   ├── reader/               service.py, pages.py, fetcher.py (priority queue + workers + single-flight),
│   │   │                         prefetch.py (what to warm), verify.py (off-path full decode), epub.py,
│   │   │                         navigation.py, books.py, pdf_types.py (renderer contract), pdf.py +
│   │   │                         pdf_worker.py (sandboxed PDF page rendering)
│   │   ├── progress/             repo.py, service.py
│   │   └── files/                (phase 3, §8.7) types.py (contracts, ContentStore protocol), local_index.py,
│   │                             content_repo.py, jobs_repo.py, household_repo.py, cbz.py, paths.py,
│   │                             auto_download.py, storage.py (roots), journal.py, content.py (ContentStore),
│   │                             eligibility.py, downloads.py (engine), importer.py, backup.py, scheduler.py;
│   │                             sources/local.py is the "My files" adapter
│   │   ├── follows/              (phase 4, §8.8) types.py (rows, ReleaseSink seam), follows_repo.py, watch_repo.py,
│   │   │                         service.py (E60–E64, E69), detect.py (release detection against a baseline),
│   │   │                         checker.py, scheduler.py (one thread, BACKGROUND checks), download_sink.py
│   │   │                         (DownloadReleaseSink → files/), runtime.py (start/stop + app.state getters)
│   │   ├── notifications/        (phase 4) notifications_repo.py, service.py (fan-out, inbox, summary)
│   │   ├── events/               (phase 4) types.py (Event, EventPublisher), bus.py (EventBus behind E68)
│   ├── scripts/                  smoke.py, bench_open.py (live open-time measurement), soak_rss.py
│   └── tests/                    conftest.py, factories.py, fakes/ (FakeSourceHttp), unit/, integration/,
│                                 fixtures/ (sources/<id>/, images/, epub/, pdf/), live/
├── frontend/
│   ├── package.json, vite.config.ts, biome.json, tsconfig.json
│   └── src/
│       ├── main.tsx, app/        App, routes, providers, RequireProfile, Shell (nav)
│       ├── api/                  client.ts (fetch + ApiError), types.ts (contracts), keys.ts (query keys),
│       │                         events.ts (phase 4: one E68 stream per browser, relayed to other tabs)
│       ├── i18n/                 I18nProvider, useT, strings/<area>.ts (en + ar), format.ts
│       ├── components/           small shared primitives (Button, Spinner, ErrorState, Cover…)
│       ├── features/             profiles/, home/, search/, shelf/, work/, settings/, reader/, downloads/,
│       │                         (phase 4) follows/ (FollowPanel, NewChapters, badges), following/, updates/
│       ├── styles/               tokens.css (all design tokens, docs/DESIGN.md §13), fonts.css, base.css,
│       │                         tokens.test.ts (contrast + completeness)
│       └── test/                 renderWithProviders, mockApi
│   └── scripts/check-design.mjs  design lint (DESIGN.md §13), run by `npm run lint`
└── deploy/                       Containerfile, compose.yaml, .env.example
```

**Boundary rules.** Routers call services; services call repos and adapters; adapters call only
`SourceHttp`. SQL appears only in modules named `*repo*.py` or `catalog_*.py`. A module
may *read* another module's table through its own repo query (joins are fine) but only the owning module
*writes* it: `profiles` → profiles (incl. `pin_hash`), sessions, profile_settings (incl. the content
filter); `library` → works, tracks, units, covers, shelf_entries; `progress` → reading_state; `sources` →
sources (and the Gutenberg index file). `files` → local_files, file_ops, file_jobs, storage_roots, household_settings. `follows` → follows, track_watch,
release_batches, release_units; `library` (catalog_trust.py) → catalog_trust; `notifications` → notifications. The
follow checker queues downloads only through `files` (`eligibility.check`, `jobs_repo.insert_download`). Cache namespaces have one writer each, in both tiers (the RAM tier is
written only through the owning namespace's `DiskCache`, §8.4): `reader` → pages (source images and
PDF pages rendered by `reader/pdf.py`), descriptors, books (EPUB and PDF files), book_html (+ RAM-only
`book_res`); `library` → covers. Cross-module calls go through the public functions
named in the phase plan.

---

## 4. Profiles, sessions and the owner

### 4.1 Model

- A **profile** has a name, an avatar (one emoji or two letters), a colour token and a UI language. Exactly
  one profile is the **owner** (enforced by a partial unique index `[DB-CONSTR-002]`). The first profile,
  created by `POST /api/setup` on an empty database, is the owner. The owner cannot be deleted or demoted
  in phase 1. No email, ever. No passwords until the owner turns accounts on (§4.6, 2026-12-23).
- The **owner profile has a PIN** (4–8 digits) that the owner chooses in the first-run UI; the owner profile
  cannot exist without one (schema `CHECK`, §5.3). Other profiles have **no PIN** in phase 1 (optional
  per-profile PINs are a phase-8 option). Rules in §4.4.
- **Owner-only actions:** create/edit/delete other profiles, set any profile's content filter (§4.5),
  change the owner PIN, enable/disable and configure sources, rebuild source indexes, (later) delete files,
  storage, backups, remote access. Enforced in one place: the `require_owner` dependency (deny by default
  `[API-AUTH-009]`), which also requires a PIN-unlocked owner session (§4.4).
- **Every profile** can search, open works (which adds shared catalogue rows), read, keep its own shelf
  and progress, and edit its own name/avatar/language/reader preferences — but **not** its own content
  filter, which only the owner sets.

### 4.2 How a request carries the active profile

1. `PUT /api/session {profile_id, pin?}` creates (or reuses) a **server-side session**: a random 256-bit
   token in an `HttpOnly; SameSite=Lax; Path=/` cookie `oneshelf_session` (Max-Age 400 days; `Secure` when
   the request is HTTPS). The DB stores only `sha256(token)` `[DB-SEC-002]`, the selected `profile_id` and,
   for the owner, `pin_verified_at` (when the PIN was last verified on this session). Selecting the owner
   requires the PIN (§4.4); selecting any other profile does not, and clears `pin_verified_at`.
2. `current_profile` reads the cookie, hashes it and resolves the session through the in-memory
   **SessionStore**: a memo of `token_hash → (profile, pin_verified_at, last activity)` kept for
   `SESSION_MEMO_TTL_S` (30 s) and invalidated in-process by every session/profile/PIN write; a memo hit does
   no database access, so a cached page stays database-free (P-7). Activity times are kept in memory and
   flushed to `sessions.last_seen_at` by one background transaction every `SESSION_TOUCH_INTERVAL_S` (and at
   shutdown) — never a write on the request path (on the HDD every commit costs an fsync, §5.2). No cookie or
   no profile → `401 PROFILE_REQUIRED` (the SPA shows the picker). An owner session that is not PIN-unlocked
   (never verified, idle past `OWNER_PIN_IDLE_S`, or PIN changed elsewhere) → `401 PIN_REQUIRED` with the
   owner's `profile_id` (the SPA shows the PIN pad). Empty database → `409 SETUP_REQUIRED`.
3. Switching profile on a device is another `PUT /api/session`; `DELETE /api/session` returns the device to
   the picker. Each device remembers its last profile, like Netflix on a TV; for the owner it is remembered
   only while unlocked.
4. Per-profile repos take `profile_id` as a required argument; every query on a per-profile table filters
   by it. Asking for another profile's object answers **404**, never 403 `[API-SEC-001, API-ERROR-008]`.

A server-side session (instead of a header or a bare profile id in a cookie) costs one table and buys:
revocation (a PIN change locks every other owner session), a "devices" list later `[FEAT-SEC-006]`, and a
clean upgrade path to passkey sessions for remote access without changing any route.

### 4.3 Why this is safe enough on a trusted LAN (and where it stops)

Threat model: everyone who can reach the server is a household member; the network is the owner's room
LAN (with accounts on, see §4.6). Non-owner profiles are **separation for convenience, not a security boundary**: anyone on the LAN can
pick any of them. The **owner profile is PIN-locked** (§4.4, owner answer O-3), so a housemate cannot enter
it or reach owner-only routes without the PIN. Honest limits: a 4–8-digit PIN plus a lockout stops casual
and patient guessing on the LAN (§4.4 gives the numbers), not someone with access to the server's disk or
console — physical server access *is* owner access, which is also the recovery path. The content filter
(§4.5) is a household convenience in the same sense: enforced on every list and entry point, not a
defence against someone crafting raw media URLs.

What *is* defended, because it comes from outside the household:

| Threat | Defence |
|---|---|
| Server reachable from the internet by mistake (port forward, UPnP) | `TrustedNetwork` middleware: refuse any peer address outside `ONESHELF_TRUSTED_NETWORKS` (default loopback + RFC 1918 + IPv6 ULA/link-local) with `403 NETWORK_NOT_TRUSTED`. Container uses host networking so the real peer IP is visible (v1 ADR 0003). |
| DNS rebinding from a web page a household member visits | `HostGuard`: `Host` must be an IP literal, `localhost`, or listed in `ONESHELF_ALLOWED_HOSTS`, else `421 HOST_NOT_ALLOWED`. |
| CSRF from a malicious site in a LAN browser | `OriginCheck`: `POST/PUT/PATCH/DELETE` need `Origin` equal to the request origin or `Sec-Fetch-Site: same-origin`; requests carrying neither are accepted only from loopback (CLI/tests). `SameSite=Lax` cookie as a second layer. |
| Hostile content inside a book or page | Images validated; EPUB XHTML sanitized server-side (allowlist) and rendered in a sandboxed iframe without scripts; reader responses carry `Content-Security-Policy` and `nosniff` (§8). |
| SSRF via URLs that come back from a source | Egress policy: HTTPS only, per-adapter host allowlist, DNS answers must be public addresses, redirects re-checked (§7.2). |
| A housemate guessing the owner PIN | Salted scrypt hash, constant-time compare, per-client and per-profile lockouts with escalation, every attempt counted before scrypt runs (§4.4) `[API-SEC-003]`. |

Remote access is **out of scope until phase 8** and will not open this port to the internet: the plan is
Tailscale (device-level identity) first; passkey sessions only if the owner later wants a public HTTPS name.

### 4.4 Owner PIN (phase 1; owner answer O-3, 2026-12-19)

- **Never a fixed value.** The PIN is not in the repo, config, environment, compose file, seed data or
  fixtures; `Config` has no PIN field and no `ONESHELF_*` variable sets one. The owner chooses it in the
  first-run UI: `POST /api/setup` creates the owner *with* its PIN in one transaction. Tests generate a
  random PIN per test. The only writers of `profiles.pin_hash` are `setup_owner`, `change_owner_pin` (E40)
  and the recovery CLI `[DB-SEC-005]`.
- **Format.** 4–8 ASCII digits after normalising Arabic-Indic (٠–٩) and Persian (۰–۹) digits to ASCII, so a
  phone keyboard in Arabic works; anything else → `422 VALIDATION_FAILED` (not counted as an attempt).
- **Storage.** `hashlib.scrypt` with a fresh 16-byte salt (`secrets.token_bytes`), `n = 2^15, r = 8, p = 1,
  dklen = 32` (≈ 32 MiB, tens of ms on the i5-13500 — measured by P1, parameters in `defaults.py`), stored
  as `scrypt$<log2 n>$<r>$<p>$<salt b64url>$<hash b64url>` in `profiles.pin_hash` `[DB-SEC-002]`; verified
  with `hmac.compare_digest`; re-hashed on the next successful verify if the parameters in `defaults.py`
  changed. Honest note: with only 10^4–10^8 possible PINs, a stolen database can be brute-forced offline;
  the hash keeps the PIN out of plain sight, the lockout is the real defence, and the database stays on the
  owner's server.
- **Where it is required.** (a) `PUT /api/session` selecting the owner (the session then gets
  `pin_verified_at = now`); (b) every profile route on an owner session, through `current_profile`, and
  again in `require_owner` (defence in depth): the owner session must be **unlocked** = `pin_verified_at`
  set and the session active within the last `OWNER_PIN_IDLE_S` (12 h). Otherwise `401 PIN_REQUIRED`; the
  SPA shows the PIN pad (with "switch profile"). Activity is the in-memory last-request time (§4.2), so the
  idle check costs no database write. Switching the session to another profile clears `pin_verified_at`.
- **Rate limit** (`profiles/pin_guard.py`, in memory) `[API-SEC-003]`: failures are counted per client
  (peer address) and per profile. `PIN_MAX_FAILURES_PER_CLIENT` (5) wrong PINs from one client, or
  `PIN_MAX_FAILURES_PER_PROFILE` (10) against the owner from anywhere, within `PIN_FAILURE_WINDOW_S` (15 min)
  → lockout for `PIN_LOCKOUT_S` (5 min), doubling on each consecutive lockout of the same key up to
  `PIN_LOCKOUT_MAX_S` (1 h), reset by a success. During a lockout every attempt (even the right PIN) answers
  `429 PIN_LOCKED` with `Retry-After`, and scrypt is not run. A wrong PIN answers `401 PIN_INVALID` with
  `attempts_left`. Numbers: once escalation reaches 1 h, one device gets ≈ 5 guesses/h (≈ 10/h across
  devices, the profile limit), so exhausting a 4-digit PIN takes ≈ 6 weeks to 3 months of non-stop guessing
  and 6 digits ≈ decades; the UI recommends 6+ digits. Counters live in
  memory: a restart clears them (restarting needs server access = owner). A housemate can lock the owner out
  for a few minutes by guessing — accepted; recovery below also clears it.
- **Change** (E40, owner): needs the current PIN (counted by the guard like any attempt) and a new one; on
  success every *other* owner session is locked (`pin_verified_at = NULL`) and must re-enter the PIN.
- **Forgotten PIN.** Physical/console access to the server = owner. On the server:
  `podman exec -it oneshelf python -m oneshelf.cli reset-owner-pin` (or `python -m oneshelf.cli
  reset-owner-pin` in `backend/`). It prompts twice with `getpass` (no echo; never accepted as an argument or
  environment variable; refuses a non-TTY stdin), writes the new hash in one transaction and locks every owner
  session. The running server notices the changed hash on the next PIN attempt and clears the owner's profile
  lockout; a per-device lockout clears on its own within its lockout time or on restart. Documented in the
  README (P6) and behind "Forgot PIN?" on the PIN pad `[FEAT-SEC-002]` (the recovery path is itself an attack
  surface; console access is already full access, so it adds none).
- **Never logged or returned** `[API-SEC-011, API-SEC-002]`: PIN fields are `SecretStr` in the schemas;
  validation errors list `loc`/`msg` only (never the input); no request body is logged; responses never
  contain the PIN or the hash (`Profile` exposes only `has_pin`). The SPA keeps the PIN only in the input's
  state, clears it after submit, never puts it in a URL, query cache or `localStorage`.

### 4.5 Content filter (per profile; owner answer O-1, 2026-12-19)

- Each profile has a MangaDex content filter: the allowed ratings among `safe`, `suggestive`, `erotica`,
  `pornographic` (MangaDex's own four). Default for **every** profile, the owner included:
  `safe` + `suggestive` (`PROFILE_CONTENT_FILTER_DEFAULT`). Stored as the per-profile setting
  `content_filter` (`profile_settings`), shape `{"mangadex": [...]}` so later sources can add their own key.
- **Only the owner sets it**, for any profile including its own (E41/E42). A profile can *see* its filter
  (read-only in `GET /api/me/settings`) but `PATCH /api/me/settings` cannot change it `[FEAT-SEC-008]`.
- **Where it applies** (everything *served to that profile*): source search (E20) — sent upstream as
  MangaDex `contentRating[]` and re-checked on the results; resolving or adding a track (E22/E25) of a work
  rated outside the filter → `404 NOT_FOUND` and nothing is created; work detail/languages/units (E23, E24,
  E26, E27) and reader context (E29) of such a work → 404; the shelf list (E13) and "Continue reading"
  (E39) hide such works (hidden, never deleted — loosening the filter brings them back); Discover/browse
  lists when they arrive (phase 6). Works with no rating (`NULL`, e.g. Gutenberg, 3asq, Noor Book) are always
  allowed (unknown is not negative evidence, INV-5). 3asq and Noor Book publish no ratings at all, so a
  profile set to `safe` still sees everything on them; whether the owner can hide whole unrated sources per
  profile is open owner decision **O-8** (§15). The UI says so next to the filter instead of implying
  protection it does not give. Raw media URLs (E30–E34, E28 covers) are not re-checked: their
  ids are only learned through the entry points above (§4.3).
- **`hidden_by_filter` is not a keyword-search count** (review LATER 5, phase 2). For MangaDex keyword search the
  rating filter is sent upstream (`contentRating[]`), so the response normally has nothing left to drop and
  `hidden_by_filter` is about 0; the UI shows the "N results hidden by your filter" note only where the server
  re-checks locally: a pasted work URL (E20) and any source whose results are filtered after the fact. Do not
  read a 0 as "the filter did nothing".
- **Changing a filter and units already in memory** (review LATER 11, phase 2). The filter is checked at the entry
  points listed above; a reader context or page list a profile already holds (`unit_memo`, the browser's open
  reader) is not re-evaluated until it is requested again through an entry point. This is allowed: raw media URLs
  are not re-checked (§4.3), and the next E22/E23/E26/E29 call applies the new filter (404).
- **Hidden sources (owner decision O-8, phase 2).** The owner can hide whole sources from one profile (the way to
  keep unrated sources such as 3asq, Noor Book, WEBTOON or Tapas away from a child profile). Stored as the
  per-profile setting `hidden_sources` = `{"source_ids": [...]}` (`profile_settings`, no migration), read with
  `settings_repo.get_hidden_sources` (an unreadable row hides nothing: there is no safe default), written only by
  the owner through E45. For a profile that has a source hidden: E18 omits it, E20/E43 and every entry point of
  that source answer `404 NOT_FOUND` (like a work outside the content filter), the shelf and "Continue reading"
  hide its works (hidden, never deleted; unhiding brings them back). Implemented in P2-6 (backend) and P2-7
  (settings UI); contract added by P2-0.
- The shared catalogue stays complete: the MangaDex chapter feed is fetched with all four ratings, because
  the filter decides which *works* a profile sees, not which chapters exist.

---

**Known gap (phase-2 LATER 2, restated for phase 3).** E28 cover reads carry no profile check, so a cover of a
hidden work can be fetched by id; ids are unguessable and covers are display-only (INV-28). Phase 3 does not change
this; the new file routes (E46, E52, E53) do apply the filter.

### 4.6 An account per person (owner's choice, 2026-12-23; migration `0007_accounts.sql`)

The owner wants to share the server with a neighbour or a friend who adds accounts for their own family, without
anyone else seeing those accounts. The owner rejected "households"; there are only people, and who added whom.

- **Off until the owner turns it on.** Accounts are on once the owner has a password (`accounts_on`), set in Settings ›
  Profiles. Until then everything in §4.1–§4.2 holds unchanged, so an update locks nobody out. There is no way back in
  the UI. When they go on, each browser keeps the profile it last had open; every other profile needs a username and
  first password from the owner to be opened there. Shelves and progress are not touched.
- **Signing in.** `POST /api/accounts/sign-in {username, password}` puts the account on that browser
  (`device_accounts`) and rotates the session token. The picker lists only the accounts on the browser; selecting any
  other id is 404. No password again on that browser; the owner still needs the PIN (§4.4) to be switched to. Signing
  out of a device removes the name from its picker only.
- **Signing up** (owner, 2026-12-23: people make their own accounts; `0008_sign_up.sql`). While accounts are on and the
  owner has not closed it (`household_settings` key `accounts`, a switch in Settings › Profiles, open by default),
  `POST /api/accounts/sign-up {name, username, password}` makes an account and signs it in. It starts with the default
  content filter, without the owner's imported files, and cannot add people. The owner sees it in the people list
  (`self_created`) and can reset or delete it; nobody else learns of it. Limits (`profiles/sign_up_guard.py`): tries per
  client and for everyone per hour, accounts per client per day, and `SIGN_UP_MAX_ACCOUNTS` on the server.
- **Who sees whom.** `profiles.created_by` is NULL for people the owner added and for self-made accounts. `GET /api/people` returns the people the
  caller added (and the owner themselves); any other id is 404, the same as one that does not exist, for the owner too.
  Only the owner grants `can_add_people`, and such a person cannot pass it on. Display names are unique per adder only, and never checked for self-made accounts;
  usernames are unique on the server, so choosing a taken username does reveal that it is taken.
- **What a person who adds people may do**: create, edit and delete their people, reset their passwords, and set their
  content filter and hidden sources, never beyond what the owner allowed them. They must first replace a password the
  owner chose, and must have typed their password within `PEOPLE_VERIFY_S` (30 min), because the device may be shared
  with the children being managed. The owner's imported files (`OWNER_ONLY_SOURCES`) are hidden from them and theirs.
- **Passwords**: 8–128 characters, NFKC, stored like the PIN (salted scrypt), counted by the same guard (§4.4).
  A wrong username and a wrong password cost the same work and give the same answer. A new password signs the person
  out of their other devices. Forgotten: whoever added the person sets a new one; for the owner,
  `python -m oneshelf.cli reset-owner-password` on the server.
- **Deleting** a person deletes the people they added, with their shelves; the UI says so before it happens.
- **Honest limits.** This hides people from each other in the app. Whoever runs the server can read its database and
  backups, and passwords cross the LAN over plain HTTP unless Tailscale or HTTPS carries them. A neighbour joins over
  Tailscale or the home network; the port is still never opened to the internet.

### 4.7 Limits per account and the owner's monitor (owner, 2026-12-23; `0009_account_limits.sql`)

The people who sign up are not all known to the owner, so nobody but the owner can fill the disk, and the owner can see
who uses what and step in. An **account** here is a profile with `created_by IS NULL`; the people it added share its
usage and its limits, and the owner sees them **only as a number**, never by name (§4.6 "Who sees whom").

- **Limits** (`files/limits.py`, SQL in `files/limits_repo.py`): space for saved files, 10 GB per account by default
  (owner, 2026-12-24), and one total for everyone but the owner, which stops many new accounts from doing together
  what one may not. There is **no limit on time or on the number of downloads**: an account may fill its space in one
  go, and deleting saved files frees it. (`account_limits.downloads_per_day` in 0009 is an earlier daily limit, no
  longer read.) General values: `household_settings` key `account_limits`, first values in `defaults.py`. An account's
  own values: `account_limits` (NULL = the general one, no row = all general), so a new account is covered at once.
  The owner has none. Checked when a download is asked for (409 `STORAGE_LIMIT` / `DOWNLOADS_BLOCKED`), on retry, by
  automatic downloads, and again before a file is saved.
- **Whose file it is**: `download_accounts`, written in the transaction that lists the file. NULL = the account was
  deleted; the file still counts towards the total and can be deleted from the monitor. Files saved before 0009 whose
  job is no longer listed count for nobody. The reading cache is shared and already bounded (§8), and imports are the
  owner's only.
- **Stepping in**: stop an account's downloads (its waiting jobs are cancelled, reading goes on), suspend it (it and the
  people it added are signed out on every device, sign-in answers `ACCOUNT_SUSPENDED` only after the right password;
  undoing it brings the sessions back), cancel what it has waiting, or delete the files it saved. **Nothing here deletes
  a shelf or reading progress** (INV-10).
- **Protection**: `/monitor` in the app and `/api/monitor` (E120–E127) answer 404 to everyone but the owner. The owner
  types the PIN again even in an unlocked session (`POST /api/monitor/unlock`, counted by the PIN guard, §4.4); that
  opens it for `MONITOR_UNLOCK_S` (15 min) from that moment, for that browser session only, in memory only
  (`profiles/monitor_gate.py`). Otherwise 401 `MONITOR_LOCKED`.
- **What it shows**: free disk space, saved files, and per account its devices, last activity (a time only), space,
  downloads in the last 24 hours (to notice a flood, not a limit) and waiting jobs. **Never titles, searches or
  anything about what someone reads.**

| ID | Call | |
|---|---|---|
| E120 | `POST /api/monitor/unlock {pin}` | 204, or the PIN errors of §4.4 |
| E121 | `POST /api/monitor/lock` | 204 |
| E122 | `GET /api/monitor` | everything the page shows |
| E123 | `PUT /api/monitor/defaults` | the general limits |
| E124 | `PUT /api/monitor/accounts/{id}` | an account's own limits, `downloads_blocked`, `suspended` |
| E125 | `POST /api/monitor/accounts/{id}/cancel-downloads` | `{cancelled}` |
| E126 | `POST /api/monitor/accounts/{id}/delete-files` | `{deleted, remaining}`, a few files per call |
| E127 | `POST /api/monitor/deleted-accounts/delete-files` | the same, for accounts deleted since |

## 5. Data model

### 5.1 Concepts

```
work ─┬─ track (one source × one language; e.g. MangaDex/ar) ─── unit (chapter / one-shot book)
      │
      ├─ shelf_entries      per profile (favourite, completed)
      └─ reading_state      per profile × unit (state, locator, fraction, revision)
```

- **work**: the logical title. **track**: that work as one source offers it in one language; never mixed
  (no silent source or language switch, INV-2). **unit**: a readable thing in track order (`source_order`).
  The number is display text, never identity (INV-24).
- Phase 1 creates one work per (source listing). Merging two tracks from different sources into one work is
  a deliberate, manual action in a later phase (INV-3); comments/notes that must gather "the same manga
  across sites" depend on that phase (ROADMAP phase 6).
- Shared vs per profile: `works, tracks, units, covers, sources` are shared; `shelf_entries,
  reading_state, profile_settings (incl. the owner-set content filter), sessions` are per profile (later:
  follows, notifications, collections, tags, notes, bookmarks, highlights). `works.content_rating` is a
  shared fact about the work; which ratings a profile may see is per profile (§4.5).

### 5.2 Conventions (also the Postgres-portability rules)

- IDs: `TEXT` UUIDv4 (`core.ids.new_id()`), opaque to clients `[DB-MODEL-001]`. Source identities are
  separate `UNIQUE` natural keys.
- Time: `TEXT` ISO-8601 UTC with milliseconds and `Z` (`core.clock.now_iso()`), generated in Python, never
  `datetime('now')` in SQL.
- Booleans: `INTEGER` 0/1 with `CHECK`. Enums: `TEXT` + `CHECK` `[DB-CONSTR-004]`. JSON: `TEXT` +
  `json_valid` check. Tables are `STRICT` `[DB-CONSTR-007]`.
- Only portable SQL in repos: parameters (`?`), `INSERT … ON CONFLICT … DO UPDATE`, `RETURNING` sparingly,
  no SQLite-only functions except `json_valid`/FTS5 which stay in migrations or the Gutenberg index. A
  Postgres move = a new migration set + a different `db/connection.py`; repos stay.
- Connection policy: `journal_mode=WAL` and `synchronous=FULL` (durability on power loss is worth more
  than write speed here) `[ARCH-SELFHOST-002, DB-TXN-008]`; `foreign_keys=ON` and `busy_timeout=5000` on every
  connection; writers use `BEGIN IMMEDIATE` `[DB-TXN-007]`; short transactions `[DB-TXN-001]`; pragmas are
  read back and asserted at startup (a typo is silently ignored).
- **The database lives on an HDD** (owner answer O-2; there is no SSD). Consequences, designed in rather
  than tuned later `[ARCH-SELFHOST-011, PERF-DISK-003, PERF-DB-009]`:
  - Every commit with `synchronous=FULL` waits for one WAL fsync — expected ~5–30 ms on a 7200 rpm disk
    (more while another job hammers the same disk); P0 measures it (`strace -T -e fsync` or the commit-timing
    test) and records the number. `synchronous` is **not** lowered: `NORMAL` would drop the per-commit fsync
    at the risk of losing the last commits on power loss `[PERF-DB-013, DB-STORAGE-003]`; revisit only with
    measurements and the owner's explicit approval.
  - Therefore **no read path writes**: no write per page view, cover hit or session lookup (session activity
    and cache access times are batched in memory, §4.2/§8.4); writes that remain are user actions (progress
    save — debounced 1.5 s, shelf, settings, PIN) and background batches (catalogue apply in one transaction,
    the session-activity flush), grouped so one action is one commit.
  - Reads are cheap after the first touch: the database is small and stays in the OS page cache (64 GB RAM);
    the first query after a boot pays a few random reads (~10 ms each).
- Migrations: numbered forward-only SQL files `db/migrations/NNNN_name.sql`, each in a transaction, applied
  at startup; a database newer than the code is refused; a published migration is never edited
  `[DB-MIGRATION-001]`. A consistent copy (`sqlite3` online backup API) is taken to `data/snapshots/` before
  applying any migration to a non-empty database.
- Index foreign keys in child tables `[DB-INDEX-007]`; composite indexes equality-then-sort `[DB-INDEX-001]`.

### 5.3 Phase-1 schema (`0001_initial.sql`, verbatim)

```sql
CREATE TABLE app_meta (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
) STRICT;

CREATE TABLE profiles (
    id          TEXT PRIMARY KEY,
    name        TEXT NOT NULL CHECK (length(trim(name)) BETWEEN 1 AND 40),
    avatar      TEXT NOT NULL CHECK (length(avatar) BETWEEN 1 AND 16),
    color       TEXT NOT NULL CHECK (color IN ('forest','olive','clay','sky','plum','sand')),
    is_owner    INTEGER NOT NULL DEFAULT 0 CHECK (is_owner IN (0,1)),
    ui_language TEXT NOT NULL DEFAULT 'ar' CHECK (ui_language IN ('ar','en')),
    pin_hash    TEXT CHECK (pin_hash IS NULL OR pin_hash LIKE 'scrypt$%'),   -- owner PIN, salted scrypt (§4.4); never the PIN itself
    created_at  TEXT NOT NULL,
    updated_at  TEXT NOT NULL,
    CHECK (is_owner = 0 OR pin_hash IS NOT NULL)                            -- the owner always has a PIN (O-3)
) STRICT;
CREATE UNIQUE INDEX profiles_one_owner ON profiles(is_owner) WHERE is_owner = 1;
CREATE UNIQUE INDEX profiles_name_uq   ON profiles(lower(name));

CREATE TABLE sessions (
    token_hash      TEXT PRIMARY KEY,       -- sha256 hex of the cookie token; the token itself is never stored
    profile_id      TEXT REFERENCES profiles(id) ON DELETE SET NULL,
    client_label    TEXT,
    pin_verified_at TEXT,                   -- owner sessions: last PIN verification; NULL = locked (§4.4)
    created_at      TEXT NOT NULL,
    last_seen_at    TEXT NOT NULL           -- flushed from memory in batches, never written per request (§4.2)
) STRICT;
CREATE INDEX sessions_profile ON sessions(profile_id);

CREATE TABLE profile_settings (
    profile_id TEXT NOT NULL REFERENCES profiles(id) ON DELETE CASCADE,
    key        TEXT NOT NULL,               -- 'content_languages', 'reader_pages', 'reader_book', 'content_filter' (owner-written)
    value_json TEXT NOT NULL CHECK (json_valid(value_json)),
    updated_at TEXT NOT NULL,
    PRIMARY KEY (profile_id, key)
) STRICT, WITHOUT ROWID;

CREATE TABLE sources (
    id            TEXT PRIMARY KEY,         -- adapter id: 'mangadex', 'gutenberg', 'fake'
    enabled       INTEGER NOT NULL DEFAULT 1 CHECK (enabled IN (0,1)),
    settings_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(settings_json)),
    updated_at    TEXT NOT NULL
) STRICT;

CREATE TABLE works (
    id             TEXT PRIMARY KEY,
    title          TEXT NOT NULL,
    original_title TEXT,
    content_type   TEXT NOT NULL DEFAULT 'unknown' CHECK (content_type IN
                     ('manga','manhwa','manhua','comic','book','novel','paper','other','unknown')),
    creator        TEXT,
    description    TEXT,
    content_rating TEXT CHECK (content_rating IS NULL OR content_rating IN
                     ('safe','suggestive','erotica','pornographic')),   -- as the source rates it; NULL = unrated (§4.5)
    search_key     TEXT NOT NULL,           -- core.text.normalize_key(title + ' ' + original_title)
    created_at     TEXT NOT NULL,
    updated_at     TEXT NOT NULL
) STRICT;

CREATE TABLE tracks (
    id                 TEXT PRIMARY KEY,
    work_id            TEXT NOT NULL REFERENCES works(id),
    source_id          TEXT NOT NULL REFERENCES sources(id),
    source_key         TEXT NOT NULL,       -- the source's id for the work (MangaDex manga UUID, Gutenberg number)
    language           TEXT NOT NULL,       -- lowercase tag as the source names it ('ar', 'en', 'pt-br'); 'und' if unknown
    title              TEXT NOT NULL,
    source_url         TEXT,                -- human page on the source, for "open on source"
    cover_url          TEXT,
    reading_direction  TEXT NOT NULL DEFAULT 'auto' CHECK (reading_direction IN ('auto','ltr','rtl','vertical')),
    catalog_fetched_at TEXT,
    catalog_complete   INTEGER NOT NULL DEFAULT 0 CHECK (catalog_complete IN (0,1)),
    created_at         TEXT NOT NULL,
    updated_at         TEXT NOT NULL,
    UNIQUE (source_id, source_key, language)
) STRICT;
CREATE INDEX tracks_work ON tracks(work_id);

CREATE TABLE units (
    id            TEXT PRIMARY KEY,
    track_id      TEXT NOT NULL REFERENCES tracks(id),
    source_key    TEXT NOT NULL,            -- MangaDex chapter UUID; Gutenberg book number; 3asq chapter slug; Noor Book page path
    title         TEXT,
    number        TEXT,                     -- display only ('10.5'); never identity, never used for ordering
    volume        TEXT,
    unit_type     TEXT NOT NULL DEFAULT 'chapter' CHECK (unit_type IN ('chapter','one_shot','special','other')),
    source_order  REAL NOT NULL,
    published_at  TEXT,
    availability  TEXT NOT NULL DEFAULT 'unknown' CHECK (availability IN ('available','external','unavailable','unknown')),
    external_url  TEXT,                     -- set when availability = 'external' (e.g. official publisher chapter)
    groups_json   TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(groups_json)),   -- scanlation/credit names
    page_count    INTEGER CHECK (page_count IS NULL OR page_count >= 0),
    first_seen_at TEXT NOT NULL,
    last_seen_at  TEXT NOT NULL,
    missing_since TEXT,                     -- set only after a COMPLETE catalogue no longer lists it
    UNIQUE (track_id, source_key)
) STRICT;
CREATE INDEX units_order ON units(track_id, source_order);

CREATE TABLE covers (
    id           TEXT PRIMARY KEY,          -- sha256(source_id || '\n' || url), first 32 hex chars
    source_id    TEXT NOT NULL REFERENCES sources(id),
    url          TEXT NOT NULL,
    file_name    TEXT,                      -- under data/cache/covers/; NULL until first fetched
    media_type   TEXT,
    fetched_at   TEXT,
    last_used_at TEXT NOT NULL
) STRICT;

CREATE TABLE shelf_entries (
    profile_id   TEXT NOT NULL REFERENCES profiles(id) ON DELETE CASCADE,
    work_id      TEXT NOT NULL REFERENCES works(id),
    added_at     TEXT NOT NULL,
    updated_at   TEXT NOT NULL,
    is_favorite  INTEGER NOT NULL DEFAULT 0 CHECK (is_favorite IN (0,1)),
    completed_at TEXT,
    PRIMARY KEY (profile_id, work_id)
) STRICT, WITHOUT ROWID;
CREATE INDEX shelf_recent ON shelf_entries(profile_id, updated_at DESC);
CREATE INDEX shelf_work   ON shelf_entries(work_id);

CREATE TABLE reading_state (
    profile_id   TEXT NOT NULL REFERENCES profiles(id) ON DELETE CASCADE,
    unit_id      TEXT NOT NULL REFERENCES units(id),
    work_id      TEXT NOT NULL REFERENCES works(id),   -- denormalized (unit → track → work) for "continue" queries
    state        TEXT NOT NULL CHECK (state IN ('unread','partial','read')),
    locator_json TEXT CHECK (locator_json IS NULL OR json_valid(locator_json)),
    fraction     REAL CHECK (fraction IS NULL OR (fraction >= 0 AND fraction <= 1)),
    revision     INTEGER NOT NULL CHECK (revision >= 1),
    client_id    TEXT,
    client_label TEXT,
    updated_at   TEXT NOT NULL,
    PRIMARY KEY (profile_id, unit_id)
) STRICT, WITHOUT ROWID;
CREATE INDEX reading_state_recent ON reading_state(profile_id, updated_at DESC);
CREATE INDEX reading_state_work   ON reading_state(profile_id, work_id, updated_at DESC);
CREATE INDEX reading_state_unit   ON reading_state(unit_id);
```

The migration runner owns `schema_migrations(version INTEGER PRIMARY KEY, name TEXT NOT NULL,
applied_at TEXT NOT NULL)`; it is created by the runner, not by a migration.

**Gutenberg catalogue index** is *not* in this database: it is a rebuildable cache owned by the Gutenberg
adapter at `data/sources/gutenberg-catalog.sqlite` (FTS5 `[DB-SEARCH-002]`), built into a temp file and
swapped atomically.

**Speed work adds no tables.** Page descriptors, page images, EPUB files, parsed EPUB manifests and
sanitized EPUB chapters are disposable cache files and RAM-tier entries (§8.4), not rows: losing them costs
a refetch, never data. `units.page_count` stays catalogue metadata (written by `library` from the feed) and
is not updated by the reader.

**O-1/O-3 changes to `0001` (rev 3).** `0001_initial.sql` is not published yet (phase 1 has not been
built), so the owner answers are folded into it rather than added as `0002`: the `pin_hash` format check and
the owner-has-PIN check, `sessions.pin_verified_at`, `works.content_rating`. Once P0 merges, `0001` is frozen
like any published migration. PIN lockout counters are deliberately *not* tables (in memory, §4.4).

### 5.4 Profile scoping rules

1. Every per-profile table has `profile_id NOT NULL REFERENCES profiles(id) ON DELETE CASCADE` as the first
   primary-key column. Deleting a profile deletes its personal data and nothing shared `[DB-CONSTR-005]`.
2. Every repo function touching a per-profile table takes `profile_id: str` as its first argument after the
   connection, and every statement has `profile_id = ?` in its `WHERE` (or in its `VALUES`). A test
   (`tests/unit/test_profile_scoping.py`) parses every SQL string in repo modules and fails if a statement
   naming a per-profile table lacks `profile_id`.
3. Routers never accept a `profile_id` for per-profile data from the client; it always comes from
   `current_profile`. Owner profile management is the only place a profile id is a path parameter.
4. Shared rows (works/tracks/units/covers) are created by any profile's normal actions; they are deleted
   only by owner actions in later phases (never as a side effect of a profile action).

### 5.5 Phase-3 schema (`0004_files.sql`; the SQL file is the contract)

Five new tables, all owned by `files/`: `storage_roots` (root id per kind, the adoption record), `local_files` (one
row per unit stored as a file; `rel_path` is relative to the content root, `sha256`, `page_count`, `meta_json`
holding the CBZ member names, `origin` download or import), `file_ops` (the commit journal, §8.7), `file_jobs`
(download and import jobs; `requested_by` is `ON DELETE SET NULL`; partial unique index `file_jobs_one_active`
allows one active download per unit), `household_settings` (key/value, owner-written, E55). `local_files`,
`file_jobs` and `file_ops` are **shared** tables (not per profile); a member's view of `file_jobs` is always
filtered with `requested_by = ?` and by the content filter of the unit's work (P-1, P-9). The scoping test
(`tests/unit/test_profile_scoping.py`) classifies them explicitly.

### 5.6 Phase-4 schema (`0005_follows.sql`; the SQL file is the contract)

Per profile (filtered by `profile_id` in every query, P-1): `follows` (PK `(profile_id, track_id)`; `notify` default
1, `download_new` default 0 (INV-9), `removed_at` for the soft unfollow and its undo window, a partial index of active
follows per track [DB-LIFE-001]) and `notifications` (PK `(profile_id, id)`; `kind = 'release'`,
`UNIQUE(profile_id, dedupe_key)` with `dedupe_key = 'release:{batch_id}'`, so a re-run notifies nobody twice; a keyset
index `(profile_id, created_at, id)` and a partial unread index per work). Household tables holding only track and
unit ids, no profile data: `track_watch` (one row per followed track: `baseline_at`, `next_check_at`, `last_result`,
failures), `release_batches`, `release_units` (`unit_id` PK: a unit is released at most once, ever) and
`catalog_trust` (INV-1 state per track: `trusted | suspicious`, the lost set's hash, `rebased_at`). None of them
references a unit with `ON DELETE CASCADE`; local works, which phase 3 deletes, are never followed (O-22), so they own
no rows here (`test_a_local_work_is_not_followable_and_deletes_cleanly`).

---

## 6. API (phase 1; phase 3 adds E46–E56 and phase 4 E60–E69 below)

Conventions: JSON over `/api`, snake_case fields, resource nouns `[API-REST-001/002]`, deliberate status
codes `[API-REST-006]`, additive-only evolution `[API-EVOL-001]`. Lists are small in phase 1 and return
whole arrays; search pages are page-numbered with `next_page` `[API-PAGE-002]`. Every request/response
model is defined once in `backend/oneshelf/api/schemas.py` and mirrored by hand in
`frontend/src/api/types.ts`; exact shapes are in `docs/plan/phase-1.md` §3.

**Errors** are RFC 9457 problem JSON (`application/problem+json`) with a stable machine `code`
`[API-ERROR-001/002]`: `{"type": "about:blank", "title": "...", "status": 409, "code": "PROGRESS_CONFLICT",
"detail": "...", ...extension members}`. Validation errors list every field (`errors: [{loc, msg}]`,
422) `[API-ERROR-003]`. `429/503` carry `Retry-After` when known `[API-ERROR-004/005]`. No stack traces,
SQL or hostnames in responses `[API-ERROR-007]`.

| Method & path | Who | Purpose |
|---|---|---|
| `GET /api/health` · `GET /api/ready` | any | liveness; readiness (migrations applied, data dir writable) `[API-REL-007]` |
| `POST /api/setup` | any, only when no profile exists | create the owner profile **with its PIN**; sets an unlocked session |
| `GET /api/profiles` | any (no profile needed) | profiles for the picker (`has_pin` marks the owner) |
| `POST /api/profiles` · `PATCH/DELETE /api/profiles/{id}` | owner | manage profiles (owner cannot be deleted) |
| `GET/PUT /api/profiles/{id}/content-filter` | owner | read/set a profile's MangaDex content filter (§4.5) |
| `GET/PUT/DELETE /api/session` | any | current profile (or the profile awaiting its PIN); choose profile (`pin` required for the owner); back to picker |
| `GET/PATCH /api/me` · `GET/PATCH /api/me/settings` | profile | own name/avatar/colour/language; own preferences (content filter visible, not writable); `discover_sources` = ordered source ids for this profile's Discover (null = every visible source with `latest`, `[]` = none; ids unique, registered, `latest`-capable, not hidden, else 422) |
| `PUT /api/me/pin` | owner | change the owner PIN (needs the current PIN) |
| `GET /api/sources` · `PATCH /api/sources/{id}` | profile · owner | list sources (with `access_levels`, §7.4); enable/configure (E19; `settings.access` for WEBTOON/Tapas, §7.4) |
| `GET /api/sources/{id}/search?q=&page=` | profile | one source's search page, filtered by the caller's content filter; a pasted work URL of that source resolves to that one work; repeated queries are served from a 10-minute in-memory cache |
| `GET /api/sources/{id}/latest?page=` | profile | **E43 (phase 2)** a source's own "latest" list (3asq: "new on 3asq"), page 1–10, same `SearchPage` shape (`query = ""`), content filter applied; cached 10 minutes in memory under `latest:{id}:{page}`; `409 CAPABILITY_UNAVAILABLE` for a source without `latest` |
| `GET /api/search?q=&lang=&source=a&source=b` · `GET /api/latest?source=a&source=b` | profile | **E100 / E101** page 1 of E20 / E43 for up to 40 sources over **one** connection: NDJSON, one line per source as soon as it is ready, `{source_id, status, data}` or `{source_id, status, problem}`, each exactly what that source's own endpoint would answer (§8.4a) |
| `GET/PUT /api/tracks/{id}/preferences` | profile | **E44 (phase 2)** the profile's preferred scanlation groups for one track (`preferred_groups`, ≤ 5) and the groups its units carry (`groups`); another profile never sees them; a track outside the filter → 404 |
| `GET/PUT /api/profiles/{id}/hidden-sources` | owner | **E45 (phase 2, O-8)** source ids hidden from that profile (§4.5) |
| `POST /api/sources/{id}/catalog/rebuild` | owner | rebuild the local index of a source that has one (Gutenberg, Gutenberg Australia, OpenITI, 365tomorrows, SCP) now; the old index answers until the new one is ready |
| `POST /api/works/resolve` | profile | listing → work + track (idempotent); a work the source just listed is created from the listing, without waiting for its work page (§8.4b) |
| `GET /api/works/{id}` · `GET /api/works/{id}/languages` · `POST /api/works/{id}/tracks` | profile | work with tracks (`details_pending = true` while the source's work page is still being read, §8.4b: the client polls); languages the source offers; add a language track |
| `GET /api/tracks/{id}/units` · `POST /api/tracks/{id}/refresh` | profile | chapter list (auto-refresh when stale); force refresh. A long list (3asq) arrives progressively: `catalog.refreshing = true` with the units stored so far, client polls (§7.3) |
| `GET /api/covers/{cover_id}` | profile | cached cover image, or an empty `202` (`no-store`, `Retry-After`) while it is still being fetched (§8.4a) |
| `GET /api/shelf` · `PUT/PATCH/DELETE /api/shelf/{work_id}` · `GET /api/shelf/{work_id}` | profile | own shelf |
| `GET /api/reader/units/{id}` | profile | reader context: kind, neighbours, direction; also warms the unit (§8.6) |
| `GET /api/reader/units/{id}/pages` · `/pages/{index}?v=&hint=` | profile | page list (from the descriptor cache when present); page image bytes, `hint` = view\|near\|ahead sets fetch priority. Also serves PDF books as rendered page images (§8.3a); `202 {status:"preparing", received_bytes, total_bytes}` while the PDF is still downloading |
| `GET /api/reader/units/{id}/book` · `/book/spine/{i}` · `/book/res/{path}` | profile | EPUB manifest (`202 preparing` while the file downloads); sanitized chapter XHTML (cached after first sanitize); book images |
| `GET/PUT /api/progress/units/{id}` · `POST /api/progress/units/{id}/read` | profile | progress with revision CAS; mark read/unread |
| `GET /api/progress/works/{id}` · `GET /api/progress/continue` | profile | per-unit states for a work; "continue reading" row |

**Phase 5 (Organise, E80–E99; exact shapes and rules in `docs/plan/phase-5.md` §4.3).** All per profile, all
behind `current_profile`, another profile's ids → 404, content filter and hidden sources applied through
`organise.visibility`; creates carry a client `op_id` (replay → 200 with the first row): collections
(`/api/collections`, `/order`, `/{id}`, `/{id}/items/{work_id}`, `/{id}/items/order`), tags (`/api/tags`,
`/api/works/{id}/tags`), the note (`/api/works/{id}/note`, revision CAS → 409 `EDIT_CONFLICT`), bookmarks and
highlights (`/api/units/{id}/annotations`, `/api/works/{id}/annotations`, `/api/units/{id}/bookmarks|highlights`,
`/api/bookmarks/{id}`, `/api/highlights/{id}`), history (`/api/history`, `/stats`, `/settings`), corrections
(`/api/works/{id}/correction`, overlaid on E13/E23/E29/E39 — INV-4), smart shelves (`/api/smart-shelves`,
`/order`, `/{id}`, `/{id}/items`, `/preview`). New error codes `EDIT_CONFLICT`, `NAME_TAKEN`, `LIMIT_REACHED`
(409). Reading history is recorded in memory from progress writes and flushed in the background (P-7).
Final at the phase-5 exit (P5-12): every route above that takes an id answers 404 `NOT_FOUND` to another
profile's id or to a work/unit the profile may not see, and writes nothing (`test_guard_404.py`, table-driven over
the routers, with a check that every new id route joins the table); an order (`/collections/order`,
`/smart-shelves/order`) naming another profile's ids is 409 `EDIT_CONFLICT`; a smart query whose tag/collection
ids are all unknown to the profile matches nothing. Work titles shown in phase-3 lists follow the viewer's
correction too (E46 `FileJob.work_title`); search listings (E21, E43) stay the source's data.

`GET /api/profiles`, `/api/session`, `/api/setup`, `/api/health`, `/api/ready` are the only routes that work
without a selected (and, for the owner, PIN-unlocked) profile.

**Phase 3 (E46–E56; behaviour in `docs/plan/phase-3.md` §4.5).** E28/E29/E30 gain `Unit.local`, `Track.local_units`,
`ReaderContext.local`; E19 sources gain `SourceInfo.downloads` (`allowed` | `off` | `never`); `ProfileSettings` gains
`auto_download.next_units` (0..3, default 0). New routes: E46 `GET /api/files/jobs?scope=active|finished` (profile;
members own jobs) · E47 `POST /api/files/downloads` (profile) · E48 `POST /api/files/jobs/{id}/cancel` and E49
`.../retry` (requester or owner; another member's job is 404) · E50 `GET /api/storage` · E51 `POST
/api/storage/{kind}/adopt` · E52 `DELETE /api/files/units/{unit_id}` · E53 `DELETE /api/files/works/{work_id}` ·
E54 `PUT /api/files/imports` (raw body) · E55 `GET/PUT /api/settings/files` · E56 `GET/POST /api/backups` (all owner).
New problem codes: `STORAGE_UNAVAILABLE` (503), `STORAGE_FULL` (507), `NOT_DOWNLOADABLE` (409), `IMPORT_INVALID` (422,
extra field `reason`), `IMPORT_TOO_LARGE` (413). `SOURCE_UNAVAILABLE` carries `reason: "visitor_check"` when the site
answered with an "are you human" page (`cf-mitigated: challenge`): it is never answered by the server (P-10), and the app
offers `SourceInfo.search_url`, the site's own search page, to open in the reader's browser. The source error `preempted` maps to 503 `SOURCE_UNAVAILABLE` and
never reaches a client as such (a preempted job waits). In P3-0 the routers are empty; each route arrives with the
package named in the plan.

**Phase 4 (E60–E69; contract in `docs/plan/phase-4.md` §4.3).** All routes are per profile; another profile's follow
or notification answers 404, and the content filter and hidden sources apply on every read. E60 `GET /api/follows`
(active follows, newest first) · E61 `GET /api/works/{id}/follows` (per visible track: `followable`, `following`,
`new_unit_ids`) · E62 `PUT /api/follows/{track_id}` (`FollowWrite {notify=true, download_new=false}`, strict; 409 for
a source that cannot be followed (O-22); 422 over the cap or for `download_new` the source policy does not allow;
`FollowItem.download_allowed` tells the UI whether to offer it) · E63 `DELETE /api/follows/{track_id}` (soft; →
`{track_id, undo_until}`) · E64 `POST /api/follows/{track_id}/restore` (inside the undo window, keeps `created_at`;
404 after) · E65 `GET /api/notifications?before=&limit=` (keyset, newest first, `{items, unread, next_before}`) · E66
`POST /api/notifications/read` (exactly one of `ids` / `work_id` / `all`; → `{unread}`) · E67 `GET
/api/follows/summary` (`{unread, works: [{work_id, new_units}]}`, for the nav badge and tiles) · E68 `GET /api/events`
(server-sent events; types `hello`, `notification`, `notifications_read`, `follow`, `units`, `resync`; thin
`LiveEvent` data with ids and counts only [API-EVENT-009]; `id:` per event, `Last-Event-ID` replay from a per-profile
ring, `resync` when it is too old; a heartbeat comment every `EVENTS_HEARTBEAT_S`; the stream only reads) · E69 `POST
/api/follows/{track_id}/check` (at most once per `FOLLOW_MANUAL_CHECK_MIN_S`, else `queued: false`; a check already
running absorbs the request). E60, E61, E65, E67 and E68 never write; marking read is the explicit E66, which the work
page calls once on open (O-26). The SPA opens one E68 stream per browser: the tab holding a Web Lock owns the
`EventSource` and relays events to the other tabs over a `BroadcastChannel`.

---

## 7. Sources

### 7.1 Adapter contract (`sources/base.py`)

Adapters are first-party Python classes in this repo — reviewed code, not downloaded packages. The
contract is deliberately small and synchronous:

```python
class SourceAdapter(Protocol):
    info: SourceInfo                     # id, name, kinds, languages, capabilities, homepage, attribution
    host_classes: tuple[HostClass, ...]  # rate/concurrency budgets keyed by host (+ path prefix), not by source
    def configure(self, settings: Mapping[str, Any]) -> None: ...             # owner's source settings
    def search(self, query: str, page: int, *, languages: Sequence[str],
               content_ratings: Sequence[str] | None = None) -> SearchResult: ...   # caller's filter (§4.5); unrated sources ignore it
    def get_work(self, source_key: str) -> WorkMeta: ...
    def list_units(self, source_key: str, language: str, *,
                   progress: Callable[[Sequence[UnitMeta]], bool] | None = None) -> CatalogResult: ...
                                         # .complete flag; long lists report batches through `progress` (False = stop)
    def page_descriptor(self, unit_key: str, *, ticket: Ticket) -> PageDescriptor: ...   # capability "pages";
                                                                 # stable, persistable, no expiring URLs
    def fetch_page(self, unit_key: str, desc: PageDescriptor, index: int, *, ticket: Ticket) -> FetchedImage: ...
    def book_file(self, unit_key: str) -> FileRef: ...                         # capability "book_file";
                                                                 # FileRef.format = "epub" | "pdf"
    def fetch_book(self, ref: FileRef, dest: Path, *, max_bytes: int, ticket: Ticket) -> int: ...
    def fetch_cover(self, url: str, *, ticket: Ticket) -> FetchedImage: ...
```

Adapters receive their `SourceHttp` typed as the `HttpClientLike` protocol (`get_json`, `get_text`, `get_bytes`,
`post_form`, `download`),
so unit tests hand them `tests/fakes/source_http.py` `FakeSourceHttp` serving recorded fixtures — no
adapter test ever needs the network or the real governor. `search` also accepts a pasted work URL on one
of the adapter's own hosts (parsed by the adapter's network-free `resolve_url`) and returns that single work (Gutenberg book URL, MangaDex title URL, 3asq
`/manga/{slug}/`, Noor Book book page), so the user can always reach a work they found in a browser.
`SourceInfo.status` is `ok | disabled | unavailable`: `unavailable` means the source cannot be reached
from this server at all (e.g. a TLS failure on Noor Book, §7.3) and the UI says so instead of failing
every search.

A `Ticket` carries a *mutable* priority: a prefetch already queued for page 7 is promoted in place when the
user lands on page 7, instead of a second request being queued. Expiring URLs (MangaDex@Home `baseUrl`)
stay inside the adapter; the reader only persists the descriptor (chapter hash + file names).

Adapters raise `SourceError(code, retry_after=None)` with codes `disabled, robots_disallowed,
rate_limited, unavailable, not_found, parse_error, too_large, forbidden_host, catalog_building`. They never
touch the database or the filesystem except the `dest` path or their own cache directory handed to them
at construction. Full dataclass definitions are in the phase-1 plan §4.

Capabilities a source lacks are simply absent (e.g. a source whose search is robots-disallowed has no
`search`); the UI hides the action. "Unknown" is a valid state, never coerced to "no" (INV-5).

### 7.2 SourceHttp: egress policy, robots, governor, connection pool

One `SourceHttp` per adapter. Every request passes, in order: egress policy → robots → governor slot →
pooled client. v1 lesson: one narrow per-source limit applied to *everything* (API calls and every image
from every CDN node) made each page wait ~1–3 s in a single queue; v2 budgets each **host class**
separately and orders work by priority `[API-PROVIDER-004, PERF-API-001, ARCH-PERF-004]`.

1. **Egress policy** `[API-SEC-005, API-SEC-008]`: `https` only; host must match the adapter's allowlist
   (exact host or `*.suffix`); no userinfo, no IP literals; DNS answers must all be public addresses
   (checked before a *new connection* and cached per host for `DNS_CHECK_TTL_S` = 60 s, so a pooled request
   costs no lookup `[PERF-NET-008]`; the small re-resolution window is accepted because hosts are fixed
   first-party allowlists — v1's DNS pinning existed for untrusted plugins); redirects followed manually
   (max 5) with every hop re-checked; response bodies size-capped; content-type checked by the caller.
2. **RobotsGate**: before any request, the path is checked against the host's robots.txt for our
   User-Agent token, parsed per RFC 9309 with `protego`. Cached 24 h per origin, in memory, so it costs
   nothing on the hot path after the first request. A 4xx other than 429, or an ordinary page that is not a
   robots file → allow all (RFC 9309 §2.3.1.3); a robots file with a wrong media type is still obeyed. A
   bot-challenge page or a redirect to another origin → disallow-all, asked again after 1 h. 429, 5xx or a
   network failure → `unavailable`, asked again after 5 min; rules read before stay in force meanwhile
   (RFC 9309 §2.4). A disallowed path
   raises `SourceError("robots_disallowed")` and is never fetched. This applies to API and image hosts too.
   A `Crawl-delay` for our token (or `*`) is honoured: the governor clamps every class on that host to at
   most one request per Crawl-delay seconds (`clamp_rate`), whatever the adapter declared. POST requests
   (3asq's chapter-list endpoint) go through the same check on their path — a POST is never a way around
   robots.
3. **Governor (per host class)**. Each adapter declares `HostClass(name, hosts, path_prefix,
   exclude_prefixes, rate_per_s, burst, concurrency, per_host)`; a request is charged to *every* class it
   matches (e.g. MangaDex `/at-home/server/…` charges both `athome` 40/min and `api` 4/s).
   `exclude_prefixes` lets one host carry two budgets that never overlap: 3asq's `site` class is the whole
   host *except* `/wp-content/uploads/`, which is its `uploads` class, so page images never queue behind
   chapter-list requests and vice versa. `per_host=True` gives each concrete
   host its own bucket (each MangaDex@Home node is a different server). Priorities, highest first:
   `VIEW(0)` the page on screen · `NEAR(1)` the next 2–3 pages and the previous one · `INTERACTIVE(2)` user is
   waiting on search/work/catalogue · `AHEAD(3)` rest of the open chapter · `PREFETCH(4)` next chapter's
   descriptor and first pages, warming the unit a work screen points at · `BACKGROUND(5)` catalogue builds,
   reports, sweeps, and the phase-4 follow checks (§8.8: grouped by source, one source's checks in sequence, never
   above a declared budget). Rules: waiters are ordered by their ticket's *current* priority, then age (covers last within their priority); in each class
   the last concurrency slot and the last token are **reserved for VIEW/NEAR/INTERACTIVE**, so AHEAD and
   below can never make the page on screen wait for a slot (INV-26, P-6); `429`/`503` put the class in
   cooldown for `Retry-After`, and a caller whose own wait limit is shorter is told so at once (or exponential backoff with full jitter, max 3 attempts for idempotent
   GETs `[API-REL-002, PERF-API-002]`). Limits are declared by each adapter and capped by
   `settings/defaults.py` (a declared budget above the cap is a startup error).
4. **ClientPool** `[PERF-BACKEND-010, PERF-NET-003, API-PERF-006]`: one long-lived `httpx.Client` per
   host (`http2=True` via the `h2` extra — HTTP/2 is used when the server offers it in ALPN, else
   HTTP/1.1 keep-alive), pool limits = that host's class concurrency, `keepalive_expiry` 90 s, connect
   10 s / read 30 s, `trust_env` off by default, no cookie jar, `follow_redirects=False`. Clients are
   created lazily and closed at shutdown. No adapter or service creates its own client. `SourceHttp`
   offers `get_json`/`get_text`/`get_bytes`, `download` (size-capped, streamed to a path, with progress) and
   `post_form(url, data, *, priority, accept, idempotent=False)` for form POSTs that sites use as reads (3asq's `ajax/chapters`); a POST is
   retried only when the adapter marks it idempotent.
5. **Identity**: `User-Agent: OneShelf/2.0 (self-hosted personal reader; +https://github.com/IPurplel/oneshelf-v2)`.
   Never a browser UA, never a `Via` header. **No TLS or HTTP fingerprint impersonation** (v1's Noor Book
   path used curl_cffi `impersonate="chrome"`; v2 does not), no headless browser, no reading of a page's
   JavaScript tokens. Headers a site's own HTML form would send (`X-Requested-With`, `Referer` of the
   work page, `Accept`) are allowed because they describe the request honestly.
6. **Transport**. The only transport is httpx through the ClientPool. One exception is *designed but off*:
   if, on the home server, Noor Book fails at the TLS/connection stage with plain httpx and the owner
   decides **O-7** in favour, an `EchTransport` (Encrypted Client Hello only: same honest UA, no
   impersonation, same egress/robots/governor path, enabled by `ONESHELF_NOORBOOK_TRANSPORT=ech`) may be
   added for that one host. Until then Noor Book shows `status = unavailable` (§7.3). It is an owner
   decision, not an engineering one, because it is a way past a network-level block.

### 7.3 Phase-1 sources

Four sources ship in phase 1: MangaDex, Project Gutenberg, 3asq and Noor Book (owner requirement
2026-12-19: "all my sites, especially 3asq and Noor Book"). The remaining five v1 sources follow in phase 2
(ROADMAP). Each source has a ledger file `docs/source-ledger/<id>.md` (verified limits, robots verdict per
path, required headers, fixture provenance); `docs/source-ledger.md` is the index.

**MangaDex** (official public API; no login). Search `/manga` (title, `availableTranslatedLanguage[]`,
`contentRating[]` = **the calling profile's content filter** (§4.5; default `safe`, `suggestive`; owner
answer O-1), includes cover art and author; each result's `contentRating` is kept as `Listing.content_rating`
and results outside the filter are dropped even if the API returned them); work `/manga/{id}` (its
`contentRating` → `works.content_rating`); chapter feed `/manga/{id}/feed` per translated language with
`contentRating[]` = all four values (the shared catalogue is complete; the filter acts on works — P2a confirms
the feed's default rating behaviour in the docs, O-4), ordered by volume then chapter, paged with
`limit/offset` until `total`; pages via `/at-home/server/{chapter}` →
`{baseUrl}/data|data-saver/{hash}/{file}`. Chapters with an `externalUrl` (official publisher chapters) become
units with `availability = 'external'` and a link, never fetched. Scanlation group names are stored in
`groups_json` and always shown (attribution). Images are always proxied by our server, never hotlinked
from the browser.

Host classes (budgets in `settings/defaults.py`; the figures below are what we *believe* the docs say and
must be re-verified, open item **O-4**):

| class | matches | budget | why |
|---|---|---|---|
| `api` | `api.mangadex.org` (all paths) | 4 req/s, burst 4, concurrency 3 | docs: ~5 req/s per IP global limit; we stay under it |
| `athome` | `api.mangadex.org` path `/at-home/server/` | 40/min, burst 3 (also charged to `api`) | docs: 40 req/min for this endpoint |
| `nodes` | `*.mangadex.network`, `per_host` | per node: 8 req/s, burst 8, concurrency 4 | MangaDex@Home image servers; no separate published limit known — no more parallel than one browser tab of the official reader |
| `uploads` | `uploads.mangadex.org` | 8 req/s, burst 8, concurrency 4 | covers, and pages when `baseUrl` is the uploads host |
| `report` | `api.mangadex.network` | 2 req/s, concurrency 1, BACKGROUND only | at-home result reports, only if the docs still require them |

The at-home response gives `baseUrl` (short-lived; reused for `ATHOME_BASEURL_TTL_S` = 600 s, kept in memory
only) plus the chapter `hash` and file lists (stable until the chapter is re-uploaded; persisted as the
**page descriptor**, §8.2). A node 403/404/timeout drops the `baseUrl`, asks at-home once more (the reply
also refreshes the descriptor) and retries the page once. For any
source, a page image answered "not found" refreshes the unit's descriptor at most once per `PAGE_GONE_TTL_S`; if
the page is still gone the reader remembers that for the same time and answers `404 NOT_FOUND` from memory, so a
removed page never spends the host's budget on every preload and view. If the current docs ask clients to report image
fetch results (`url`, `success`, `bytes`, `duration`, `cached` from `X-Cache`) for non-`mangadex.org`
nodes, the adapter queues reports at BACKGROUND; a full report queue drops reports, never delays a page.
P2a reads the official docs (`api.mangadex.org/docs`, "limitations" and "retrieving a chapter") on the home
server before coding and records verified limits, required headers, the report rule and each host's
robots.txt verdict in `docs/source-ledger/mangadex.md`. The docs and `api.mangadex.org/robots.txt` could not be read
from the cloud build environment (bot-challenge page / blocked host, 2026-12-19), so they are **open items
O-4/O-5**, not facts.

**Project Gutenberg** (public-domain books). Verified 2026-12-19: `https://www.gutenberg.org/robots.txt` is
exactly `User-agent: *`, `Disallow: /ebooks/search`, plus a `Sitemap:` line. So the offline catalogue
feeds, OPDS entries, ebook pages and file downloads are allowed; only the site search is not. **Not
Gutendex**: `gutendex.com/robots.txt` disallows `/books/` for every agent, which is the whole API; v1
moved off it for the same reason. Instead:
- *Search* runs locally over Project Gutenberg's published offline catalogue (`pg_catalog.csv.gz` under
  `www.gutenberg.org/cache/epub/feeds/`), downloaded at most weekly at BACKGROUND priority and indexed into
  the adapter's FTS5 file. Until the first build finishes, search returns `503 CATALOG_BUILDING` with
  `Retry-After` and the build starts (single-flight). A query that is a book number or a gutenberg.org book
  URL resolves directly.
- *Work* metadata comes from the catalogue row (no request); the cover is the book's cover image if present.
- *Catalogue*: one unit per book (`unit_type = 'one_shot'`, `source_key` = book number).
- *Book file*: the EPUB link (prefer the "EPUB3 with images" edition) is read from the book's OPDS entry
  (`/ebooks/{n}.opds`, verified usable in v1) and fetched into the reader's book cache.
- One host class `gutenberg` (`www.gutenberg.org`): 1 request / 2 s, concurrency 1 — one book is one OPDS
  request plus one file download, so this costs ~2 s once per book and nothing after (the EPUB is cached).
  Robots is still checked for every path at runtime; the defensive fallback ("add by number/URL only",
  v1 behaviour) stays in code in case the file changes, but with today's robots.txt it is not expected.
  Gutenberg's robot-access policy page (to be re-read by P2a and quoted in the ledger; not verified in this
  revision) asks automated users to prefer its offline catalogues and mirrors over crawling the site; a
  weekly catalogue file plus user-initiated single-book downloads is consistent with that.

**العاشق / 3asq** (`3asq`, module `sources/threeasq.py`; Arabic manga/manhwa translations; a Madara
WordPress theme site; owner requirement 2026-12-19). Everything below was learned from v1's recipe, tests and
fixtures (`OneShelf-Adapters/adapters/official/oneshelf.3asq`, v1 `docs/source-capability-ledger.md`) and must be re-verified on
the home server before P2b codes against it (open item **O-9**). Host allowlist: exactly `3asq.online`.
- *Search*: `GET /page/{p}/?s={q}&post_type=wp-manga` → result cards (title, `/manga/{slug}/` link, cover,
  latest chapter). Page 1 omits `/page/1`. A pasted `https://3asq.online/manga/{slug}/` URL resolves directly.
- *Work*: `GET /manga/{slug}/` → `og:title`, `og:image`, `og:description`, plus the Madara summary block
  (alternative names, genres, type, status) when present. `source_key` = slug. The type field (مانهوا /
  manhwa, مانها / manhua) sets `content_type`; default `manga`, so `reading_direction` resolves `rtl` for
  manga and `vertical` for manhwa/manhua (§8.1).
- *Catalogue*: `POST /manga/{slug}/ajax/chapters/?t={page}` with `X-Requested-With: XMLHttpRequest` and the
  work page as `Referer` → `li.wp-manga-chapter` items, 50 per page, newest first; an empty page ends the
  list. Reversed into reading order; `source_key` = chapter slug; the visible number is parsed for display
  only (lettered units like "0a" keep `number = NULL`); order always comes from `source_order`. A long series
  is 20+ POST pages, which at the site budget is over a minute, so the catalogue is **progressive**: the
  adapter reports each page through `list_units(progress=…)`, the catalogue service upserts each batch, and
  E26 answers at once with the units stored so far and `catalog.refreshing = true`; the client re-polls
  every 2 s until it is false. Re-refreshes stop early when a page brings no new chapter slugs and the
  stored list was complete. The newest chapters (page 1) are the first batch, which is what a reader
  following a series opens.
- *Pages*: `GET /manga/{slug}/{chapter}/` → `div.reading-content img.wp-manga-chapter-img`, URL from
  `data-src` or `src` (v1 trimmed a leading space). Images live on the same host under
  `/wp-content/uploads/WP-manga/data/…` and are stable paths, so the image list is the persisted page
  descriptor. A page is up to ~5 MB (v1 fixtures); `PAGE_MAX_BYTES` covers it. If a chapter's images point
  at any other host, those pages fail with `forbidden_host` and P2b records the host in the ledger for an
  owner decision — the allowlist is never widened implicitly.
- *Latest* (`/manga/page/{p}/?m_orderby=latest`) is kept for a later "new on 3asq" row; not used in phase 1.
- *Content rating*: none published; 3asq is an **unrated** source, so the profile content filter does not
  apply (§4.5). Per-profile hiding of unrated sources is open item **O-8**.
- *Robots*: v1's ledger says robots.txt allowed these paths, but v1 had no runtime robots check, so that is a
  claim, not a verified fact. The cloud build environment could not fetch `3asq.online/robots.txt`
  (proxy-blocked, 2026-12-19). P2b's first step on the home server fetches it, records the verdict per path
  in `docs/source-ledger/3asq.md`, and the runtime RobotsGate enforces it regardless. Fallbacks if a path is
  disallowed: search disallowed → URL paste only; `ajax/chapters` disallowed → chapter list from the work
  page HTML if it contains it, else the source is search + "open on 3asq" only.

| class | matches | budget | why |
|---|---|---|---|
| `site` | `3asq.online` except `/wp-content/uploads/` | 1 request / 3 s (v1's 20/min), burst 3, concurrency 2 (one slot reserved for VIEW/NEAR/INTERACTIVE) | HTML and ajax pages are the expensive WordPress requests; v1's figure was never a complaint |
| `uploads` | `3asq.online` path `/wp-content/uploads/` | 2 req/s, burst 4, concurrency 2 | static files served by the web server; no more parallel than one browser tab, which loads every image of a chapter at once |

A Crawl-delay, if the file has one, clamps both classes (§7.2). v1 ran everything — HTML, ajax and every
image — through one 20/min, concurrency-1 queue, which is why a 3asq chapter took a minute to open; the split
plus prefetch is what target S-1a (§8.6) rests on.

**نور بوك / Noor Book** (`noorbook`, module `sources/noorbook.py`; Arabic books, mostly PDF; owner
requirement 2026-12-19). Host allowlist: `www.noor-book.com` (plus the file host P2b finds, O-10). What v1
did, from `plugins/native/noorbook.py`, `net/ech.py` and their tests, and what v2 keeps:

| v1 | v2 |
|---|---|
| search `/?search_for={q}` (`div.book-restult` cards) and book pages (`/كتاب-…-pdf`, `/en/ebook-…-pdf`; metadata from the page's JSON-LD `Book`) | **kept** (same selectors, fixtures ported) |
| covers under `/publice/` | **kept**, own host class |
| every request through curl_cffi with **Encrypted Client Hello** *and* `impersonate="chrome"` | plain httpx first; ECH-only transport only if O-7 says so; **impersonation never** |
| reader: a Playwright Chromium session clicks "read", reads `csrf_token`/`crypto_token` and a localStorage value, then fetches session-bound, expiring `.svg` page images | **dropped**: browser automation and scraping a site's anti-automation tokens are out of scope (§1 non-goals) |
| no PDF was ever downloaded | the site's own public PDF download link, only if reachable as below |

- *Search*: `GET /?search_for={q}` (Arabic UI) or the `/en/` equivalent for Latin queries → book cards
  (title, author, cover, book page URL). `source_key` = the book page path. A pasted book page URL resolves
  directly.
- *Work*: the book page → title, author, cover, description, page count, file size when shown;
  `content_type = 'book'`, one unit (`unit_type = 'one_shot'`).
- *Reading* (open item **O-10**, decided on the home server): if the book page links a PDF download that a
  plain GET reaches — no CAPTCHA, no login, no JavaScript-computed token, allowed by robots on the page and
  the file host — the unit is `available`, `book_file` returns `FileRef(format="pdf")`, and the PDF is
  downloaded into the `books` cache and read through the PDF renderer (§8.3a). Otherwise the unit is
  `external` with "open on Noor Book" and search + work still work. Rights (v1 `rights.yaml`:
  `free_to_read`, `local_copy: reader_cache_only`): the PDF lives only in the evictable reader cache;
  Noor Book is **excluded from permanent downloads** (phase 3) unless the owner decides otherwise.
- *Transport* (open item **O-7**): v1's documentation says the site "needs Encrypted Client Hello" and the
  adapters repo lists it as "no connection"; the likely cause is SNI-based blocking on that network path,
  not the site itself — unverified. P2b's first home-server step tries plain `SourceHttp`. If that works,
  O-7 closes with nothing added. If it fails at TLS/connect, the source shows `status = unavailable`
  ("لا يمكن الوصول إلى نور بوك من هذا الخادم") and the owner decides whether to enable the ECH-only transport
  of §7.2 item 6.
- *Content rating*: none; unrated (O-8). *Robots*: not readable from the cloud environment (proxy-blocked,
  2026-12-19); verified by P2b on the home server (O-9) and enforced at runtime.

| class | matches | budget | why |
|---|---|---|---|
| `site` | `www.noor-book.com` except `/publice/` | 0.5 req/s, burst 2, concurrency 2 | HTML search/book pages; v1 used 30/min, concurrency 2 |
| `covers` | `www.noor-book.com` path `/publice/` | 2 req/s, burst 4, concurrency 2 | small cover images |
| `files` | the PDF file host (O-10) | 1 request / 5 s, concurrency 1 | one large file per book, user-initiated, then cached |

### 7.4 Phase-2 sources (contracts by P2-0, 2026-12-19; adapters by P2-1…P2-5)

Five more v1 sources, each a first-party adapter behind the same contract, on `SourceHttp` only. Plan:
`docs/plan/phase-2.md`; evidence per source in `docs/source-ledger/<id>.md` (robots per path, terms, budgets,
fixture provenance). Budgets live only in `settings/defaults.py` and are caps (`governor._CAPS`); a class may
name its own hosts. Every one is **unrated** (§4.5, O-8). Until its package lands, each is a **stub**: correct
`info` and host classes, every call refuses with `disabled`, status `unavailable / not implemented`.

**Access levels (WEBTOON, Tapas).** `SourceInfo.access_levels = (link, catalog, read)` and the owner-only source
setting `access` (E19, validated by the adapter's `configure()`; E19 with a changed level clears that source's
caches and marks its tracks stale so E26 refreshes the units). `sources/access.py` is the single place that maps
a level to capabilities and unit availability: `link` = paste a work URL, title/cover, "open on the source";
`catalog` = also the episode list, each opening on the source; `read` = also the free episodes' images inside
OneShelf (`pages`). A paid or locked episode is **never** `available`, at any level. Defaults (owner decisions
O-11, O-12, decided 2026-12-19, provisional): `link` for both. WEBTOON `read` is not written; Tapas `read` is
built but disabled (`_READ_BUILT = False`) until the owner chooses it. Neither advertises `read` in `access_levels`; a stored
`read` runs as `catalog`.

**URL paste.** A pasted `https` work URL is resolved by every source with `work`, with or without `search`
(E20); a text query on a source without `search` is `409 CAPABILITY_UNAVAILABLE` and the UI says "paste a link".

| source | host classes (`defaults`) | notes |
|---|---|---|
| WEBTOON (`webtoon`, comics, `www.`/`m.webtoons.com` + two image hosts) | `site` 1/3 req/s burst 2 conc 2 · `api` (`m.`, `/api/`) 0.5 req/s burst 2 conc 1 · `images` 2 req/s burst 4 conc 2 | search absent (robots); access levels; terms restrict scraping (O-11); ledger `webtoon.md` |
| Tapas (`tapas`, comics, `tapas.io`, `us-a.tapas.io`) | `site` 1/3 req/s burst 2 conc 2 · `images` 2 req/s burst 4 conc 2 | search and `/mature` absent (robots); access levels; terms restrict automated readers (O-12); ledger `tapas.md` |
| Safahat / Hindawi (`safahat`, Arabic books, `www.safahat.org`, `downloads.hindawi.org`) | `site` 0.5 req/s burst 2 conc 2 · `covers` 2 req/s burst 4 conc 2 · `files` 0.2 req/s burst 1 conc 1 | EPUB read in OneShelf only if a cookie-less GET returns it (O-13, V-3; `SAFAHAT_BOOK_FILES_ENABLED`), else "open on Safahat"; ledger `safahat.md` |
| Standard Ebooks (`standardebooks`, English EPUB, `standardebooks.org`) | `site` 0.5 req/s burst 2 conc 2 · `images` 2 req/s burst 4 conc 2 | public website only, no stored credentials, one request per user action (O-14, V-5); OPDS is Patrons Circle; ledger `standardebooks.md` |

**Latest (E43).** `SourceAdapter.latest(page, *, ticket=None) -> SearchResult`, capability `latest`; INTERACTIVE
by default; absent → `SourceError("capability")`. First user: 3asq (P2-6).

**Per-track group preference (E44).** Table `track_preferences` (migration `0003`), per profile, ON DELETE
CASCADE with the profile; navigation prefers the profile's groups among duplicate uploads of one chapter.

**Fake** (`ONESHELF_FAKE_SOURCES=1`, tests and offline dev): deterministic works, chapters with generated
PNG pages, a tiny EPUB fixture and a tiny generated PDF fixture; no network.

---

## 8. Reader, caches and progress

### 8.1 Which reader

`GET /api/reader/units/{id}` returns `kind`:

| kind | when | client |
|---|---|---|
| `pages` | adapter has `pages` and unit is `available`/`unknown` (`page_source = "images"`), **or** the unit's book file is a PDF (`page_source = "pdf"`) | PagesReader |
| `epub` | adapter has `book_file` and the file is EPUB | EpubReader |
| `external` | `availability = 'external'` | notice + "open on source" link |
| `unavailable` | anything else | notice |

PDF is in phase 1 because Noor Book serves PDF books. A PDF is rendered **on the server** into page images
(§8.3a) and read in the same PagesReader as manga — same prefetch, same RAM/HDD tiers, same gestures and
fit modes. The format is known from `FileRef.format` (and confirmed by magic bytes after download); the
reader context says `page_source = "pdf"` so the client shows book chrome (page numbers, no chapter
groups) instead of manga chrome.
`reading_direction` resolves `auto` from content type (manga → `rtl`, manhwa/manhua → `vertical`, others
`ltr`); the profile may override per reader session.

### 8.2 Page images

Server-side proxy only; the browser never talks to a source `[API-SEC-008]`.

**Page list (E30).** Descriptor cache hit (`descriptors` namespace, key `desc:{unit_id}:{quality}`; RAM tier
first, then disk) → answer at once, no network, also offline. Miss → `adapter.page_descriptor(ticket=VIEW)` (single-flight per
unit) → store → answer. Page URLs carry the descriptor version and quality
(`/pages/{i}?v={version}.{quality}`) so the browser may cache them as `immutable` and a re-uploaded chapter
gets new URLs `[PERF-CACHE-006]`. Answering E30 also hands the unit to the prefetch planner (below).

**Page bytes (E31)** — `ReaderFetcher.get(unit, index, priority from hint)`:
1. **RAM-tier hit** (`pages`, key `page:{unit_id}:{version}:{quality}:{index}`) → serve the bytes from memory:
   no disk, no database, no network (`X-OneShelf-Cache: ram`) `[PERF-CACHE-008]`.
2. **Disk-tier hit** (same key, HDD) → read the file once, promote it into the RAM tier, serve the bytes
   (`X-OneShelf-Cache: disk`). One random read: ~10–30 ms on an idle 7200 rpm disk for a typical 0.3–2 MB page,
   less if the OS page cache still holds it (§8.6).
3. Miss → join the in-flight task for that key if there is one, **raising its ticket** to this request's
   priority; else enqueue a task `[PERF-CACHE-004, PERF-CONC-010]`. Workers (`READER_FETCH_WORKERS`) take
   tasks by ticket priority then age; queued prefetch tasks expire after `PREFETCH_TASK_TTL_S` and the queue
   is bounded (`PREFETCH_QUEUE_MAX`, oldest prefetch dropped first) `[PERF-CONC-002]`.
4. Fetch through the adapter (governor rules §7.2) → **hot-path validation** `core.imagecheck`: magic bytes
   say JPEG/PNG/WebP/GIF (anything else, incl. SVG/HTML, rejected — no SVG normalisation step); size ≤
   `PAGE_MAX_BYTES`; Pillow `Image.open` reads the **header only** (no `verify()`, no `load()`) and the format
   must agree with the magic; width, height ≥ 1, each side ≤ `IMAGE_MAX_SIDE`, pixels ≤ `IMAGE_MAX_PIXELS`
   (decompression-bomb bound); cheap trailer check for truncation (JPEG ends `FF D9` allowing ≤ 32 trailing
   zero bytes, PNG ends with an `IEND` chunk, GIF ends `3B`, WebP RIFF length = file length). Cost: well
   under 1 ms per page instead of two full decodes `[PERF-MEDIA-007, API-MEDIA-009]`.
5. Write-through to both tiers: RAM tier, and disk (temp + rename; `fsync` is *not* needed for a disposable
   cache, so the write lands in the OS page cache and costs no seek on the request) → serve the bytes in hand
   (`X-OneShelf-Cache: miss`). The page's bytes are served the moment they are validated; nothing waits for
   the rest of the chapter.
6. **Off the hot path**, `reader/verify.py` fully decodes newly cached pages at BACKGROUND (one thread,
   `nice`d, a few per second), reading them from the RAM tier while they are there (no extra HDD read); a page
   that fails is evicted from both tiers and logged, so the next view refetches it.

Responses: `Cache-Control: private, max-age=604800, immutable`, `X-Content-Type-Options: nosniff`,
`Content-Security-Policy: sandbox; default-src 'none'`, `X-OneShelf-Cache: ram|disk|miss` and `Server-Timing:
wait;dur=…, fetch;dur=…, disk;dur=…` (used by tests and the bench script, harmless to browsers).

**Prefetch planner** (`reader/prefetch.py`), all through the same fetcher and therefore under the governor:
- On E30 for unit U: the rest of U in reading order at AHEAD; then the next unit's descriptor at PREFETCH
  and its first `NEXT_UNIT_WARM_PAGES` (3) pages at PREFETCH. "Next" comes from `navigation.neighbours`,
  never from chapter numbers (INV-24). Pages already cached are skipped.
- On every E31 with `hint=view` for page k (the page on screen; a restored position may be mid-chapter):
  pages k+1…k+3 and k−1 are raised to NEAR, and AHEAD work is re-ordered to continue from k.
- On E29 for a `pages` unit: its descriptor and first 2 pages at PREFETCH; for an `epub` unit: the book file
  at PREFETCH and, once present, the manifest and first spine item sanitized (§8.3). E29 is fetched by the
  work screen for the unit behind "Start/Continue", so the chapter is usually warm before it is opened
  `[PERF-UX-005]`.
- Opening another unit drops the previous unit's queued AHEAD/PREFETCH tasks (started fetches finish and
  are cached). Prefetch never touches a unit the profile did not open or point at, and never writes a
  permanent file (INV-7).
- **After a restart** the RAM tier is empty. A one-shot BACKGROUND warm-up promotes, **from disk only (no
  network)**, the descriptor and the saved page ±2 (or the saved spine item) of each profile's first
  `RAM_WARM_ON_START_UNITS` (3) "Continue reading" units, so the likeliest next open is a RAM hit. It reads a
  few dozen files once, in path order `[PERF-DISK-002]`, and is skipped for anything not on disk.

**Client side** (`features/reader`): the browser opens at most ~6 HTTP/1.1 connections to our server, so
the reader must not flood them. It requests the current page first with `fetchpriority="high"` and
`hint=view` `[PERF-FRONTEND-002]`; only after it has loaded (or failed) does it preload the next
`READER_CLIENT_PRELOAD_AHEAD` (3) and previous 1 with `hint=near`, never more than
`READER_CLIENT_MAX_INFLIGHT` (3) image requests at once; preloads for pages the user has scrolled away
from are cancelled. The rest of the chapter needs no client requests to be warm — the server already
cached it (write-through, so normally into the RAM tier), so a later page request is a RAM hit.
Placeholders keep their height so pages do not jump
`[PERF-FRONTEND-004, UX-PERF-002]`.

### 8.3 EPUB

The book is fetched once into the `books` cache (key `book:{unit_id}`; size cap 200 MB, `PK` magic,
`META-INF/container.xml` present, zip-bomb guard: entry count ≤ 10 000, total uncompressed ≤ 1 GB,
per-entry ratio ≤ 100, no absolute/`..` paths). OPF/NCX/nav are parsed with `defusedxml`. Each spine item is
served as sanitized XHTML (`nh3` allowlist: text structure, images, tables, links; no scripts, no event
handlers, no `style` attributes, no forms, no iframes/objects, no external URLs). Book CSS is dropped in
phase 1; the app injects its own reading stylesheet (theme, font, size, line height; Readium CSS as the
reference for user settings `[LIB-EBOOK-015]`). Internal links and image `src` are rewritten to
`/api/reader/units/{id}/book/...` URLs; external links become inert text with the URL shown. The client
renders a spine item in `<iframe sandbox="allow-same-origin">` (no `allow-scripts`, no `allow-forms`, no
`allow-popups`) so the parent can measure scroll position while the content can run nothing (INV-12).

**The next section.** Once the open section is shown, and never before, the reader loads the next one (at most one, none
with `saveData`) in a second sandboxed frame out of sight. If its text is within a budget of 60 000 characters, an
Arabic letter counting as five because it costs that much more to lay out (about 14 000 characters of Arabic text), it
is also laid out there, so the next step only reveals it. A longer one waits loaded but not laid out, because that
layout would interrupt the reading. The text itself decides, not the book's language. Leaving a section ends its frame,
listeners and timers, and drops the waiting frame unless that is where the reader goes. A waiting section never saves
progress. While a book or PDF is being prepared the reader asks again after 100 ms, doubling to 1 s; after an error it
waits 1, 2, then 3 s, and never less than `retry_after`.

**Speed.** Every request after the first works from the cached file, never re-downloading: the zip is
validated once when it enters the cache, the parsed manifest/TOC is stored as JSON (`book_html` namespace,
key `manifest:{unit_id}:{SANITIZER_VERSION}`), and each spine item is sanitized **once** and stored as the
final XHTML (`spine:{unit_id}:{SANITIZER_VERSION}:{index}`); manifests and spine items go through both tiers
(RAM first, then disk), so a recently read chapter is served from memory.
`SANITIZER_VERSION` (in `defaults.py`) changes whenever the allowlist or rewriting changes, so stale output
is never served `[PERF-CACHE-006, PERF-CACHE-010]`. After serving spine item i, items i+1 and i−1 are
sanitized at PREFETCH. Open zip handles are kept in a small LRU (`EPUB_OPEN_HANDLES` = 4) for resource
requests. Book images (E34) are read from the zip with the hot-path image check and kept in the RAM tier
only (namespace `book_res`; the zip on disk is already their disk copy). EPUB files themselves (`books`)
are disk-only: they are large and read through the zip handles. The last `PARSED_ENTRIES` manifests and page
descriptors are also kept parsed (`reader/parsed.py`). The cached bytes are looked up on every use and the parsed
copy counts only for those same bytes, so it cannot outlive an evicted or replaced entry.
`tests/unit/reader/sanitize_v3.py` is the reference for the stored output: a speed change must match it byte for
byte or raise `SANITIZER_VERSION`.

### 8.3a PDF (server-side rendering)

Noor Book serves PDF books, most of them scanned page images, often 10–100 MB. Two ways to show them were
considered:

| | pdf.js in the browser | **render on the server (chosen)** |
|---|---|---|
| what the phone downloads | the whole PDF before page 1 can be trusted to render | one ~150–400 KB JPEG per page, page 1 first |
| speed path | new code path, no shared cache tier | the existing page pipeline: priorities, prefetch, RAM/HDD tiers, immutable URLs (§8.2) |
| code from the file running in the browser | yes (font programs, a JavaScript-capable engine); v1 had to bump `pdfjs-dist` ^5.7.284 → ^6.2.108 for a security advisory its commit names as GHSA-hq66-cqwq-w95j ("pdfjs RCE"; the advisory text could not be read from this environment) | none: the browser only ever receives validated JPEGs (INV-12 holds) |
| text selection / search | yes | no (scans have no text anyway); deferred |
| server cost | none | CPU per page (~50–300 ms), a parser exposed to untrusted files → sandboxed |

So phase 1 renders on the server with **pypdfium2** (Python bindings to PDFium, the PDF engine in Chrome;
prebuilt wheels with no system dependencies; 5.15.2 current on PyPI 2026-12-19; P0 records its licence in
the dependency review) `[PERF-FRONTEND-007, API-SEC-008, LIB-MANGA-006, LIB-EBOOK-016]`:

- **Input.** The PDF is downloaded once into the `books` cache (`book:{unit_id}`) through `fetch_book`, with
  `%PDF-` magic, `PDF_MAX_BYTES` = 512 MiB and a page-count cap `PDF_MAX_PAGES` = 3 000. A PDF that needs a
  password to open → `BOOK_INVALID` ("encrypted PDF"). No password guessing, no DRM removal.
- **Isolation.** `reader/pdf.py` never parses the file in the web process. It sends jobs to
  `reader/pdf_worker.py` processes (`PDF_RENDER_WORKERS` = 2, spawned, not forked), each with
  `RLIMIT_AS` = 1 GiB and `RLIMIT_CPU`, a wall timeout per job (`PDF_PAGE_TIMEOUT_S` = 20; on timeout the
  worker is killed and replaced and the page answers `BOOK_INVALID`), the file passed by path read-only, the
  rendered JPEG returned as bytes. Workers import no network library and are given no sockets; the
  container's egress rules are the network boundary (a seccomp/namespace sandbox is a later hardening
  item, §15). Every rendered page goes through `core.imagecheck` like a downloaded image.
- **Descriptor.** One worker call reads the page count and each page's aspect ratio; stored in
  `descriptors` (`desc:{unit_id}:pdf`), so the client lays out placeholders at the right heights. Version =
  first 12 hex of the file's SHA-256 + `PDF_RENDERER_VERSION`.
- **Pages.** Page *i* is rendered to `PDF_RENDER_WIDTH` = 1 600 px wide (height by aspect, capped at
  4 800 px), JPEG quality 82, and stored in `pages` under the same key form as source images. From there it
  is an ordinary page: RAM hit, disk hit, or render on miss with ticket priorities. Prefetch renders the next
  `PDF_AHEAD_PAGES` = 10 pages, never the whole book.
- **While the file downloads.** E30 answers `202 {status:"preparing", received_bytes, total_bytes}` and the
  reader shows a determinate progress line ("جارٍ تنزيل الكتاب… 42%"); when the file is complete, page 0 is
  rendered at VIEW priority.
- **Later (phase 2).** Text PDFs may want pdf.js for selectable text. If adopted: a version at or
  above the one v1 moved to for the advisory, `isEvalSupported: false`, `enableScripting: false`, the worker
  build, and `npm audit` as a CI gate.

### 8.4 Caches (two tiers: RAM in front of HDD)

The server has **no SSD** (owner answer O-2: 2 × 500 GB + 1 TB, all HDD) and **64 GB of RAM**. A random read
on a 7200 rpm disk costs a seek plus rotation (~8–15 ms) before any byte moves, and other disk work (a
download, a backup, a scrub) can make it much worse; RAM costs microseconds. So the caches are tiered
`[PERF-CACHE-008, ARCH-SELFHOST-011, PERF-DISK-002]`:

1. **RAM tier** — `core/memcache.py` `MemCache`: one in-process, thread-safe, **byte-capped LRU** shared by the
   namespaces below (entries keyed `(namespace, key)`; bytes + media type). Cap `RAM_CACHE_MAX_BYTES`, default
   **2 GiB**, configurable with `ONESHELF_RAM_CACHE_MIB` (`0` disables the tier, used to measure the disk tier);
   entries larger than `RAM_CACHE_MAX_ITEM_BYTES` (16 MiB) are not admitted. Get = dict lookup + move-to-end
   under a lock; no I/O, no allocation of new bytes. Write-through: every disk-cache write also puts the
   bytes in RAM; every disk hit is promoted. Lost on restart (warm-up in §8.2). 2 GiB holds roughly
   1 500–3 000 manga pages (≈ 50–100 chapters) plus every descriptor and sanitized chapter in recent use.
2. **Disk tier** — `core/diskcache.py` `DiskCache` under one cache directory, `ONESHELF_CACHE_DIR` (default
   `{data_dir}/cache`), on an HDD. Files are written temp + rename, no fsync (disposable); file names are
   `sha256(key)` sharded two levels (`ab/cd/<hash>`) so no directory grows huge `[PERF-DISK-010]`. The path for
   a key is deterministic, so a lookup needs no index: the in-memory index (sizes and access order, for
   eviction) is rebuilt by a **background** scan at startup, in directory order, while lookups already work
   by path — readiness never waits for a cold-disk scan. Access times are batched in memory and written to
   file mtimes at most once per sweep, sorted by path, only for touched entries (no metadata write per hit,
   `relatime`/`noatime` on the mount recommended `[PERF-DISK-011]`). LRU eviction by a background sweep,
   never evicting files used in the last 10 minutes.

| namespace | holds | RAM tier | disk cap |
|---|---|---|---|
| `pages` | validated page images, incl. rendered PDF pages | yes | 20 GiB |
| `descriptors` | page descriptors (JSON: version, quality, file list or PDF page sizes, count) | yes | 64 MiB |
| `books` | EPUB and PDF files | **no** (large; read through zip handles / PDF workers) | 10 GiB |
| `book_html` | parsed manifests and sanitized spine items | yes | 512 MiB |
| `book_res` | images read from an EPUB (E34) | yes (RAM only) | — |
| `covers` | validated cover images | yes | 500 MiB |

Rules: a RAM hit touches no disk, network or database; a disk hit touches no network or database (P-7). A reader
request answered from RAM makes two trips to worker threads (profile check, handler); reader dependencies that do no
I/O are `async`. The
RAM tier is the speed contract (S-2/S-3); the disk tier is the offline/restart contract (S-6). The OS page
cache (most of the 64 GB) also keeps recently read cache files and the database warm, which often makes a
"disk hit" faster than the HDD numbers — useful but not relied on, since any large file copy can evict it.
Python process RSS will exceed the RAM cap by allocator overhead; P6 measures it with a soak `[PERF-MEM-010]` and
any container memory limit must leave ≥ 1 GiB above the cap `[PERF-MEM-009]`. Caches are disposable and
excluded from future backups. Reading never creates a permanent library file (INV-7); permanent downloads
are phase 3. Offline behaviour: anything cached opens; anything not cached shows the normal
`SOURCE_UNAVAILABLE` state.

**Disk layout (recommended, not required).** Three spindles let the three kinds of I/O stop competing
`[PERF-DISK-007]`: `/data` (database, snapshots, Gutenberg index — small random writes with fsync) on one
500 GB disk; `ONESHELF_CACHE_DIR` (many small cache files) on the other 500 GB disk; the 1 TB disk for
`/content` when permanent downloads arrive (phase 3, large sequential writes). Everything on one disk still
works, just with more contention. **Future improvement, not a requirement:** a small cheap SSD (even
120–256 GB) for `/data` and the cache directory would cut disk-tier latency to ~1 ms and remove the fsync
cost; the design needs no change for it — only the mount points move.

**Roots (phase 3).** The server has four storage roots: `data` (database), `cache` (disk cache tier), `content`
(permanent files, the 1 TB disk) and `backup`. Each holds a marker file `{root_id, kind, install_id}`; the database
remembers the ids (`storage_roots`). `ok` means the marker matches; `unavailable` means the database knows the
root but the marker is missing (an unmounted disk shows an empty mount point): nothing is written there, its local
files are unavailable and never deleted (INV-18); `unadopted` means a new, empty folder. Config:
`ONESHELF_CONTENT_DIR` (default `{DATA_DIR}/content`) and `ONESHELF_BACKUP_DIR` (default
`{content_dir}/.oneshelf/backups`). A permanent file is never read through the cache tiers' eviction rules: the
local index (§8.7) answers "is this unit a file" from memory, and a disk read of a local file is the same cost as a
disk-tier cache hit.

### 8.4a The browser's six connections: covers and many-source lists

A browser opens at most six HTTP/1.1 connections to the server (HTTP/2 needs https, which a home LAN without a
certificate does not have). Measured 2026-12-22 on a simulated set of slow sites: one search request per source plus
the covers of the first answers held all six, so the next tap waited seconds behind pictures and dead sites, while
the server itself needs 1–5 ms per answer. These rules keep connections free `[PERF-NET-005]`:

- **A request never waits long for a cover.** `library/cover_loader.py` fetches covers on background lanes, one lane
  per source, single flight per cover `[PERF-CACHE-004]`, newest listing first, at the priorities of §7.2 and inside
  the governor's budgets, after every other waiting request of the same priority (`Ticket.after_peers`): a book
  opened right after a search goes before the covers that search queued. A search or latest list queues its first `COVER_WARM_PER_LISTING` covers as soon as it
  arrives. E28 joins the fetch for at most `COVER_WAIT_S`, then answers `202` and the `Cover` component asks again
  (the title stands in meanwhile). A failure is remembered for `COVER_FAILURE_TTL_S`. The `covers` rows are written by
  the lane, `COVER_TOUCH_BATCH` per commit, never on the request (P-7).
- **A cover is stored at the size it is shown** `[PERF-MEDIA-006]`. A source may serve a print-size file (3asq: 6400 ×
  9188, 5.9 MB, measured 2026-12-23). A cover over `COVER_SHRINK_OVER_BYTES` is stored as a JPEG that fills
  `COVER_DISPLAY_PX` (`core/coverthumb.py`), on the lane and never on a request; several at once, on at most half the
  cores the server may use (a container's cgroup v2 CPU limit counts; at most `COVER_SHRINK_MAX`) and within
  `COVER_SHRINK_PIXELS` pixels, first come first served; a larger picture is open alone (P-6). A picture is priced
  from its header, before anything is decoded: a JPEG in one scan at the size it is decoded at, everything else
  (progressive or multi-scan JPEG, PNG, WebP, GIF) at its full size. A large cover cached earlier is served as it is once and replaced in the background. Imported files use the same function.
- **Covers in the window first.** Search and Home draw every row whole at once, with every book's box and label, so
  nothing below moves and Back finds its place. Only covers outside the window wait for an idle page (1 s at most;
  `features/search/rowSight.ts`); a row that returns with cached data is not delayed. In Search, the covers in the
  window (the first two shelves with results, and the three closest matches) load eagerly but never at high priority,
  because a tap's request would wait behind them (P-6). On a phone (under 640 px) these covers are asked for again after
  100 ms, twice, before the normal waits. A wider window shows more covers than the browser has connections, so it keeps
  the normal waits. A site's answer redraws only its own shelf.
- **Many sources, one connection.** E100/E101 stream one line per source from their own thread pool. The client
  (`api/multiSource.ts`) joins the calls that one render makes; each section still has its own query, error and retry.
- **Waiting is not working.** Sync handlers mostly sleep on a site, so `REQUEST_THREADS` is 100 instead of 40.

### 8.4b Opening a work from its listing

A listing already holds the title, cover, languages and rating, so E22 creates the work from it at once (memo of
`LISTED_MEMO_MAX` listings for `LISTED_MEMO_TTL_S`) and starts the chapter list, which the reader is waiting for. The
source's work page (full description, larger cover, direction) is read **after** the chapters have had the budget, and
`details_pending` tells the client to look again. It is not used when the language is unknown or not in the listing, or
when a rated source gave no rating: the content filter never guesses (§4.5), and the page's rating replaces the
listing's as soon as it is read. A page that failed is tried again on a visit after `ENRICH_RETRY_S`.

### 8.5 Progress sync across devices

The server is the source of truth `[LIB-FEATURE-002]`. Each `(profile, unit)` row has a `revision` that
increases by 1 on every write `[DB-TXN-003, API-REL-005]`.

- **Write**: `PUT /api/progress/units/{id}` carries `base_revision` (0 when the client has none). If it
  differs from the stored revision → `409 PROGRESS_CONFLICT` with the current server progress; nothing is
  written. This is what stops a stale phone from rewinding progress made on the PC `[LIB-COMM-007]`.
- **Conflict policy, visible to the user** `[LIB-UX-004]`: the reader shows "You reached page 42 on
  *Desktop* 2 h ago — Go there / Stay here". *Go there* jumps to the server locator; *Stay here* re-sends
  with `base_revision` = server revision. Never resolved silently by "furthest" or "latest".
- **Sync on foreground** `[LIB-UX-002]`: the reader refetches progress on open, on `visibilitychange` to
  visible and on window focus; if the server revision is newer and the locator differs, the same prompt
  appears.
- **Saving**: on page change (debounced 1.5 s), on chapter end, and on `visibilitychange` to hidden
  (`fetch` with `keepalive`).
- `fraction ≥ 0.97` marks the unit `read`; `read` is sticky — later partial writes update the locator but
  keep `state = 'read'` until an explicit "mark unread" `[DB §6 monotonic upsert]`.
- Locators: pages (manga pages and PDF pages alike) `{type:"pages", page_index, page_count, offset?}` (`offset`: how far
  down a page taller than the screen, 0..1, long strips only); EPUB `{type:"epub", spine_index, progression,
  spine_count}`. Moving progress between different sources' tracks is manual and approximate (INV-25).
- "Continue reading" on Home is the profile's most recently updated reading_state per work (one entry per
  work `[FEAT-MEDIA-005]`, `[LIB-UX-001]`), with the next unit offered when the last one is read
  `[FEAT-MEDIA-002]`.
- Progress never blocks opening: the reader shows the page while E35 loads; a later conflict prompt is
  allowed, a blank screen waiting for progress is not.

### 8.6 Opening speed: targets, budget and proof

| # | Target | Where measured | How |
|---|---|---|---|
| S-1 | First page visible ≤ **2 s** for a cold MangaDex chapter (nothing cached, robots/DNS warm) | home server, live | `backend/scripts/bench_open.py`: E29 → E30 → E31(0, `hint=view`) with timings; median of 5 different chapters, each ≤ 2 s; recorded in `docs/source-ledger/mangadex.md` |
| S-1a | First page visible ≤ **2.5 s** median for a cold 3asq chapter (chapter list already stored, robots/DNS warm) | home server, live | `bench_open.py --source 3asq`: one chapter HTML request at INTERACTIVE/VIEW on `site` + first image on `uploads`; median of 5 chapters; recorded in `docs/source-ledger/3asq.md`. Not 2 s because the chapter HTML is a WordPress page render behind a 1-per-3-s budget we do not raise |
| S-2 | A page whose descriptor and bytes are in the **RAM tier** ≤ **150 ms** for E29 + E30 + E31(0) together, request to last byte, with the network disabled; E31 alone ≤ 20 ms p95 in-process | local test | warmed caches, a registry whose adapters raise on any call, disk-tier file reads patched to raise (proves no disk read); p95 of 20 runs; every E31 says `X-OneShelf-Cache: ram` |
| S-3 | EPUB chapter in the **RAM tier** ≤ **150 ms** (E32 + E33), network disabled | local test | same method with warmed `books`/`book_html` caches |
| S-4 | Prefetch never delays the page on screen | local test | fake source with artificial latency L, concurrency 2, 30 AHEAD/PREFETCH tasks queued; a VIEW request then starts its fetch with no slot wait and completes in ≤ L + 50 ms |
| S-5 | Promotion: a queued prefetch for page k becomes VIEW when page k is requested, with one upstream call | local test | call counter on the fake adapter |
| S-6 | **Disk tier on the HDD**: a chapter read before but not in RAM (after a restart, or `ONESHELF_RAM_CACHE_MIB=0`) — first page (E29 + E30 + E31(0)) ≤ **400 ms** p95 with idle disks, network disabled | home server, live; plus a local correctness test | `bench_open.py --cached --cold-ram` on the home server (records with and without the OS page cache dropped, the latter optional and root-only); locally: RAM tier disabled, `X-OneShelf-Cache: disk`, zero adapter calls, generous bound (CI disks are not HDDs, so the local test proves the path, not the HDD number) |
| S-7 | **PDF** (Noor Book): file already in `books` — first page ≤ **400 ms** p95 from the disk tier (incl. one render), ≤ **150 ms** from the RAM tier; file not yet downloaded — first page ≤ download time + **1 s** | local test (fixture PDF, render worker real) + home server, live | local: generated 50-page PDF, cold RAM, worker pool warm; live: `bench_open.py --source noorbook` records download time and render overhead separately (only if O-10 makes Noor Book readable) |

Budget for S-1 (expected, to be confirmed by the bench, not assumed): E29 + E30 ≈ one at-home call
(~0.2–0.5 s) + one node image fetch on a reused or new HTTP/2 connection (~0.3–0.8 s) + validation
(< 5 ms) + LAN transfer; the HDD adds nothing on the request path (writes are buffered, no fsync). With E29
issued by the work screen before the tap, part of this is already done when the reader opens. If S-1 is
missed on the home server, the fix is a measurement first (`Server-Timing`, py-spy `[PERF-PROFILE-006]`,
`iostat -x` for the disks `[PERF-DISK-001]`), never a higher request rate.

**Honest HDD expectations (S-6, to be measured by P6, not assumed).** A disk-tier open is ~3–6 random reads
when nothing is in the OS page cache (database pages for the unit and session lookup, the descriptor file,
the page file): ≈ 8–15 ms each for seek + rotation plus ~5–15 ms to transfer a 0.5–2 MB page at
~100–150 MB/s → **≈ 50–150 ms typical**, up to **≈ 300 ms+** while another job (a download, a backup, the
Gutenberg index build) is using the same disk, and well under 50 ms when the OS page cache still holds the
files. That is why S-2/S-3 are defined on the RAM tier and why the disk layout above separates the database,
the cache and bulk content onto different spindles.

### 8.6a First load of the app

`frontend/scripts/fast-load.ts` (build only) writes a `.gz` beside every text asset `[PERF-FRONTEND-018]` and puts a
small script at the top of `index.html` that starts `GET /api/session` and the current screen's chunks while the main
bundle still downloads `[PERF-FRONTEND-005]`. The other main screens are fetched when the browser is idle
(`preloadScreens`). The server keeps `assets/` in RAM (hashed names never change) and sends the `.gz` as is; whole
JSON answers of 4 KiB and more are gzipped on the way out `[PERF-BACKEND-005]`, pictures and streams never.

**Measured** (2026-12-22; real app, simulated sites with the real budgets, two of nine sites dead, 12 ms fsync, phone
at 4× CPU slowdown on 40 Mbit/s; median of 3 runs, before → after): transferred on first load 750 → 353 KB · covers of
the first results 3.5 → 1.2 s · title opens 1.75 → 0.67 s · chapter list 3.5 → 1.4 s · first page 1.9 → 1.03 s.
Not improved: the time to the first search result (about 1 s), which is the source's own answer.

### 8.7 Files: permanent downloads, imports and backups (phase 3)

Reading never creates a permanent file (INV-7); a download is an explicit job. Contracts and acceptance tests:
`docs/plan/phase-3.md`; this section records the architecture.

- **What is downloadable.** Only a unit the requesting profile can already open as `pages` or `epub`
  (`reader.service.classify_unit`, network-free), through the source adapter and `SourceHttp` at
  `Priority.BACKGROUND`. WEBTOON and Tapas are never downloadable (`DOWNLOADS_NEVER`); Noor Book is off unless the
  owner turns it on (O-16). `household_repo.download_policy` is the single answer; it appears as
  `SourceInfo.downloads`.
- **Preemption.** A BACKGROUND ticket may be created `preemptible=True`. `SourceHttp.download` checks
  `Governor.better_waiting` between chunks; when a lower-priority-value (more urgent) request is blocked on the same
  host's concurrency slot, the download stops with the source error `preempted`, keeps the partial file and a
  `{dest}.validator` sidecar (strong ETag or Last-Modified), and resumes later with `Range` and `If-Range` (206
  appends, 200 restarts, no validator restarts). The page on screen therefore never waits behind a download
  (P-6, INV-26). `Ticket.preemptible` is false once the ticket has been raised.
- **Storage format.** CBZ for pages (`ZIP_STORED`, `ComicInfo.xml` first, members `0001.jpg`…), the original file for
  EPUB and PDF. Imported CBZ files are inspected with the hostile-archive refusals in `files/cbz.py::inspect_cbz`
  (bad magic, entry and page caps, unsafe or duplicate names, encryption, symlinks, nested archives, size, ratio over
  64 KiB entries, no images). Members are read by name; nothing is extracted to a path taken from an archive (P-11).
- **Commit journal (`file_ops`).** A file appears only through add/delete operations written before the rename and
  completed after it; startup recovery (only when the content root is `ok`) finishes or rolls back each operation
  idempotently and reports stray files without deleting them (INV-16, INV-17, INV-18). Details: plan §4.3.
- **Local index.** `LocalIndex` is an in-memory dict loaded at startup (`content_repo.list_local_files`; page names
  decoded lazily so 20 000 rows load in under `TARGET_LOCAL_INDEX_LOAD_MS`). `usable(unit_id)` returns `None` unless
  the content root is `ok`; readers prefer it before any cache or network (INV-11) and a hit touches no database
  (P-7).
- **Jobs.** `file_jobs` carries download and import jobs; progress (pages, bytes) is in memory and merged into E46,
  the database is written only on state changes. A member sees and cancels only their own jobs; the owner sees all.
  Auto-download (`auto_download.notify_progress`, called after a progress commit; off by default, INV-8) queues the
  next N eligible units for that profile.
- **Source "My files".** `sources/local.py` registers `local` (name «ملفاتي · My files»); imported and downloaded
  works are readable through the reader, not through source search. No host class, no network.
- **Backups.** A nightly online SQLite backup (`sqlite3.Connection.backup` in small steps so the HDD is not stalled)
  to the backup root, sessions removed from the copy, retention daily/weekly from E55; a missed run starts shortly
  after startup. Backups hold the database only, never content files.
- **Owner decisions O-16…O-20** ship with the recommended defaults, *decided 2026-12-19, provisional* (§15.2).

---

#### Import failure reasons (E54 `reason`, E46 `error_reason`)

One token set serves both places. E54 answers 422 `IMPORT_INVALID` with `reason` for what it can see while the body
streams; the `ImportWorker` stores the reason of everything else on the job, and E46 returns it as
`FileJob.error_reason` (with `error_code: "IMPORT_INVALID"`; it is kept in `file_jobs.import_json` as `reason`, no
migration). Unknown tokens must render as a generic sentence.

- Immediate and worker: `type_mismatch` (extension, declared type and magic bytes disagree), `incomplete_upload`,
  `too_large`.
- Worker, any format: `missing_upload`, `crashed` (the validator itself crashed), `not_a_local_work` (E54 `work_id`
  no longer a local work), `commit_failed` (with `error_code: "INTERNAL"`).
- CBZ: `bad_magic`, `bad_zip`, `bad_page`, `no_images`, `missing_pages`, `unreadable`, `unsafe_name`, `duplicate_name`,
  `symlink`, `nested_archive`, `encrypted`, `member_too_large`, `missing_member`, `ratio` (compression bomb),
  `too_many_entries`, `too_many_pages`.
- EPUB: `invalid_epub`, `encrypted`, `drm`.
- PDF: `invalid_pdf`, `encrypted`, `too_many_pages`.

A client that disconnects mid-upload is not an error: the job ends `cancelled` with no `error_code`, and the request
is answered 499 (nobody reads it). E49 retry of an import is 404 by design (the bytes are gone). E22/E20 for the
`local` source accepts an empty `q` and then lists every local work (title order), for "add to an existing work".
`FileJob.unit_number`, `unit_volume` and `unit_title` carry the unit's own fields (the screen formats them like the
work page); `unit_label` stays for compatibility.


### 8.8 Follows, release detection and notifications (phase 4)

Details: `docs/plan/phase-4.md`. A profile follows one **track** (work + source + language), with `notify` and an
explicit `download_new` opt-in (INV-9). Sources that publish a work once (`FOLLOW_EXCLUDED_SOURCES`: Gutenberg,
Standard Ebooks, Safahat, Noor Book, local files) cannot be followed (O-22).

- **Checks** run in the `FollowScheduler` thread, never on a request: every `FOLLOW_CHECK_INTERVAL_S` ± jitter per
  followed track (O-21), grouped by source, `FOLLOW_CHECK_PARALLEL_SOURCES` groups at a time, each source's checks in
  sequence and spaced, every request a `Priority.BACKGROUND` ticket through `SourceHttp` (robots, Crawl-delay,
  governor; a reader request always overtakes). An incremental 3asq check reads only the first, newest-first page;
  a full check (first check, suspicious track, or older than `FOLLOW_FULL_CHECK_EVERY_S`) reads the whole list.
  Failures back off exponentially with full jitter, never sooner than a source's `Retry-After`. A user's catalogue
  refresh of the same track is never run beside a check.
- **INV-1, suspicious catalogue** (`library/catalog_trust.py`, O-25): a complete result that loses ≥
  `CATALOG_SUSPICIOUS_MIN_LOST` units and ≥ `CATALOG_SUSPICIOUS_MIN_FRACTION` of the known ones (or a first-page
  check that shares no key with the known units) is **held**: nothing is marked missing, nothing is released, and a
  full re-check runs after `FOLLOW_SUSPICIOUS_RECHECK_S`. A second complete check at least
  `CATALOG_SUSPICIOUS_CONFIRM_MIN_S` later that loses the same set confirms it; the change is applied and re-keyed
  units are absorbed by moving the baseline, without notifications.
- **Release detection** (`follows/detect.py`) is "first seen after the baseline", never "highest number": candidates
  are units with `first_seen_at > baseline_at`, still listed and not in `release_units`. The first check only sets
  the baseline; E62 sets it at once only from a complete, fresh, not-refreshing stored catalogue. Detection and the
  fan-out to followers run in one `BEGIN IMMEDIATE` transaction, so two racing checks release a unit once.
- **Fan-out** (`notifications/service.py`): one notification per follower with `notify` per batch, dedupe key
  `release:{batch_id}`; units first seen before a profile's follow are not that profile's news; the filter and hidden
  sources apply at fan-out and again on every read. Live events are published after the commit. Notifications are
  kept `NOTIFICATIONS_KEEP_DAYS` or the newest `NOTIFICATIONS_KEEP_MAX` per profile (O-23) [DB-LIFE-003]; the hourly
  sweep also purges unfollows past the undo window and orphan watches. Nothing here writes reading state (INV-22).
- **Download new releases** (`follows/download_sink.py`): after the commit, the releases of follows with
  `download_new` go to `DownloadReleaseSink`, which queues a download job per unit that passes phase 3's
  `eligibility.check` for that profile (source policy O-16, filter, readable kind, not already local or queued) and
  wakes the engine once. It never raises. Without a download engine the sink is `NullReleaseSink` and E62 refuses
  `download_new`.

---

## 9. Frontend

- **Routing**: `/setup`, `/profiles` (picker), and inside `RequireProfile`: `/` (home), `/search`,
  `/shelf`, `/works/:workId`, `/read/:unitId`, `/settings`. The reader is full-screen (no shell).
- **Data**: TanStack Query for all server state; query keys only from `api/keys.ts` so packages invalidate
  each other's data correctly. `refetchOnWindowFocus` stays on (it implements sync-on-foreground for lists).
  No global client store; reader UI state is local. The work screen `prefetchQuery`s the reader context
  (E29) of the unit behind its Start/Continue button, which warms that unit server-side (§8.2); the reader
  route code-split chunk is also preloaded there `[PERF-FRONTEND-005, PERF-UX-005]`.
- **Errors**: `ApiError(status, code, detail, body)` from `api/client.ts`; `errorText(code)` maps codes to
  translated sentences that say what happened and what to do `[UX-ERROR-002]`. `401 PROFILE_REQUIRED`
  anywhere sends the user to the picker; `401 PIN_REQUIRED` to the picker with the owner's PIN pad open
  (`/profiles?unlock=<id>&next=<path>`); `409 SETUP_REQUIRED` to setup.
- **PIN pad** (setup, picker, Settings → change PIN) `[UX-FORM-012, UX-FORM-011]`: digits 0–9 as large
  buttons plus the keyboard (`inputmode="numeric"`, `autocomplete="off"`), masked dots, digits laid out LTR
  inside `<bdi dir="ltr">` in both languages, Arabic-Indic digits accepted, attempts left after a wrong PIN, a
  countdown from `retry_after` while locked, and a "Forgot PIN?" disclosure with the server command (§4.4).
- **Navigation**: sidebar on wide screens, bottom bar on phones with 5 destinations since phase 4 (Home, Search,
  Shelf, Updates with an unread count (O-24), Settings) `[UX-NAV-001, UX-NAV-006]`; skip link and landmarks `[UX-NAV-013]`; avatar menu → "Switch
  profile".
- **i18n/RTL**: Arabic first: per-area string files (typed `ar` is the source of truth for tone, `en` mirrors
  it), `<html lang dir>` from the profile, logical CSS only (no `left`/`right`/`ml-`/`mr-`; the design lint
  rejects them), self-hosted fonts via `@fontsource` — IBM Plex Sans Arabic + IBM Plex Sans for the UI, Noto
  Naskh Arabic + Literata for reading (no font CDNs) `[UX-PERS-002, PERF-FRONTEND-009]`. Numbers are formatted
  with `Intl` and the `ar-u-nu-latn` locale (Western digits in Arabic text, as the owner's sources use);
  Arabic-Indic digits are always *accepted* in input. Exact type, colour and layout rules: `docs/DESIGN.md`.
- **Accessibility**: full keyboard operation including reader `[UX-A11Y-001]`, dialog focus management
  `[UX-A11Y-003]`, `prefers-reduced-motion` respected `[UX-A11Y-005]`, ≥ 24 px targets `[UX-A11Y-006]`,
  light/dark/system theme `[UX-PERS-001]`. Destructive actions say what is removed and what stays
  `[UX-ERROR-003]`.
- **Look** (owner 2026-12-19: "change the UI/UX completely if needed, but no AI slop; use the references"):
  **`docs/DESIGN.md` is the binding design spec** — character (calm, paper-like, precise), an anti-slop list
  (no gradients, glass, glows, emoji icons, decorative card grids, lorem ipsum, generic copy), a warm paper
  palette with one "henna" accent in light/dark plus paper/sepia/night reading themes (contrast-checked),
  a 4-px spacing scale, two elevation levels, short functional motion that respects reduced motion, Lucide
  icons, real Arabic and English copy for every empty/loading/error state, and reader ergonomics (tap zones
  and swipe follow the *work's* direction, not the UI language). Tokens live only in `styles/tokens.css`;
  `tokens.test.ts` checks contrast and the token set, `scripts/check-design.mjs` lints for raw colours,
  physical-direction classes and banned patterns; every frontend PR passes a design review against
  DESIGN.md §14. v1's forest/olive gradient identity is retired; its profile colours survive as the profile
  palette. The product's Arabic name and wordmark remain the owner's call (DESIGN §15).

---

## 10. Invariants

Carried from v1 REFERENCE §20, numbering kept (INV-n). Each gets a guarding test in the phase shown.

- **Phase 1:** INV-1 an incomplete catalogue never erases known units (`missing_since` only from a complete
  fetch; "suspicious" detection in phase 4) · INV-2 no silent switch of source or language · INV-3 similar
  titles never become one work automatically · INV-5 unknown is not negative evidence · INV-6 unknown
  quality never blocks content · INV-7 reading never creates a permanent download · INV-10 remove from
  shelf / unfollow / delete files are independent · INV-12 reader content cannot perform privileged actions ·
  INV-14 adapters cannot reach arbitrary file paths · INV-15 adapters cannot reach the LAN (SSRF) · INV-24
  reader navigation follows track order, never numeric assumptions · INV-25 moving progress between sources
  is manual and approximate · INV-26 background network work never starves the reader · INV-28 covers are
  display only, never identity evidence · INV-29 no telemetry.
- **Phase 2:** no new invariants; every new source passes the phase-1 egress/robots/budget suites.
- **Phase 3:** INV-8 auto-download off by default · INV-11 local content readable without source or network ·
  INV-16 an incomplete download never appears complete · INV-17 crash during commit recovers idempotently ·
  INV-18 unmounted storage is not deletion. Guarding tests: INV-8 `test_auto_download_setting.py` (P3-0, default
  off), `test_auto_download.py` (P3-2); INV-10 `test_delete_files_keeps_shelf_and_progress` (P3-1); INV-11
  `test_local_unit_falls_back_when_root_unavailable` and `test_local_*` reader tests (P3-3); INV-16/17/18
  `test_journal_*`, `test_unmounted_content_root_is_unavailable_not_deleted` (P3-1), `test_local_index.py::
  test_usable_is_none_when_root_not_ok` (P3-0). Contract tests added by P3-0: `test_migration_0004.py`,
  `test_http_resume.py`, `test_governor_better_waiting.py`, `test_cbz.py`, `test_phase3_contracts.py`.
- **Phase 4:** INV-9 following never auto-downloads · INV-22 notifications never change reading state; INV-1 gains
  its "suspicious" half. Guarding tests: INV-1 `test_collapse_holds_and_never_marks_missing` (P4-1),
  `test_confirmed_rebase_is_absorbed_silently` (P4-3), `test_collapsing_catalogue_is_suspicious_and_silent` (P4-12
  exit); INV-9 `test_download_new_queues_jobs_only_when_opted_in` (exit), `test_download_sink.py` (P4-12),
  `test_download_new_is_422_when_the_owner_turned_the_source_off`; INV-22 `test_never_touches_reading_state` (P4-5);
  P-1 for follows and notifications `test_profile_scoping_phase4.py`, `test_filter_change_hides_existing_notifications`
  (P4-5); exactly one notification per follower `test_concurrent_detection_releases_once` (P4-3),
  `test_adding_chapters_notifies_each_follower_exactly_once` (exit); undo `test_unfollow_undo_restores_the_follow`
  (exit), `test_undo_after_check_keeps_created_at` (P4-2); a slow SSE client never blocks a check
  `test_slow_subscriber_gets_resync_and_never_blocks_publish` (P4-6).
- **Phase 5:** INV-4 source refresh never overwrites user corrections · INV-23 clearing history deletes
  nothing else. Guarding tests: INV-4 `test_corrections_overlay.py::test_refresh_never_overwrites_a_correction`
  (work, shelf, reader, continue row and the phase-3 downloads list), `test_download_jobs_show_each_profiles_own_
  correction`, `test_corrections_contract.py`; INV-23 `test_migration_0006.py::test_clearing_history_touches_no_
  other_table` (P5-0), `test_history_api.py::test_clearing_history_keeps_progress_and_everything_else` and
  `test_recorder.py::test_clear_during_flush_leaves_nothing` (P5-4), `test_inv23.py::test_clearing_history_
  deletes_nothing_else` (P5-12: every phase-5 table, shelf, progress and settings filled for two profiles). P-1
  for phase 5: `test_guard_404.py::test_every_phase5_endpoint_answers_404_for_another_profiles_ids`,
  `test_profile_scoping_phase5.py`; the ROADMAP exit: `test_exit.py::test_two_profiles_organise_the_same_work_
  independently`.
- **Phase 6–7:** INV-27 search results are grouped works · INV-19 backups hold no tokens/secrets · INV-20
  export never modifies the library · INV-21 "download missing then export" needs explicit consent.
- Replaced: INV-13 (community adapters run no code) → only first-party adapters in this repo; INV-30 (remote
  access) → §4.3 until phase 8.

**New in v2:** **P-1** per-profile data is never readable or writable by another profile (404) · **P-2**
only the owner changes sources, household-wide settings, other profiles, or deletes shared data · **P-3** a
stale progress write never silently overwrites newer progress (409 + user choice) · **P-4** no request to a
robots-disallowed path, and never faster than the source's published limits (per host class) · **P-5**
tests and dev mode never touch the network unless explicitly opted in · **P-6** the page or chapter on
screen never waits behind prefetch or background work for a slot, a token or a worker (strengthens INV-26)
· **P-7** a cached page, descriptor or EPUB chapter is served without network or database access (a RAM-tier
hit also without disk access), and no read path writes to the database · **P-8** the owner PIN exists only as
a salted scrypt hash; it is set only through the first-run UI, E40 or the server-side reset CLI, and never
appears in the repo, config, environment, seed data, logs or responses; owner-only routes need a PIN-unlocked
owner session · **P-9** every list or entry point served to a profile honours that profile's content filter,
and only the owner can change any profile's filter · **P-10** no source request impersonates a browser:
no browser User-Agent, no TLS/HTTP fingerprint impersonation, no headless browser, no use of a page's
anti-automation tokens; any non-httpx transport needs a recorded owner decision (O-7) · **P-11** untrusted
document files (EPUB, PDF) are parsed with limits, PDFs only in resource-limited worker processes, and the
browser receives only sanitized XHTML or validated images.

---

## 11. Testing strategy

- **Backend** (pytest, warnings are errors): unit tests for pure logic (policy, robots, governor, sanitizer,
  locator math, navigation); repo tests on a temp database with migrations applied; API tests with
  `TestClient` against `create_app(config, registry=FakeRegistry)`. Adapters are tested against recorded
  JSON/XML/CSV/HTML fixtures — `SourceHttp` tests through `httpx.MockTransport`, adapter tests through
  `tests/fakes/source_http.py` `FakeSourceHttp` (records every call, so tests assert the exact host class,
  priority and method of each request) — no network. 3asq and Noor Book fixtures are ported from v1's tests
  (`OneShelf-Adapters/adapters/official/oneshelf.{3asq,noorbook}/tests/fixtures`, plus the markup built inline in
  v1 `backend/tests/unit/plugins/native/test_noorbook*.py`), each file's origin
  noted in the ledger. Opt-in live tests (`-m live`, `ONESHELF_LIVE=1`) hit each source once per capability
  and open the bytes (v1 ledger rule: a capability is "verified" only when the bytes were opened); for 3asq
  and Noor Book they run only on the home server.
- **PDF**: generated fixture PDFs (text, image-only, 0-page, huge page box, encrypted, truncated, a
  JavaScript action, a page that never finishes rendering via a fake worker) → renderer returns validated
  JPEGs or `BOOK_INVALID`; worker kill/respawn on timeout; RLIMITs applied (checked from inside the worker).
- **Guard suites**: profile isolation (every per-profile endpoint called as profile B on profile A's
  objects → 404), owner guard (every owner route as a non-owner → 403 `OWNER_REQUIRED`; as an owner session
  that is not PIN-unlocked → 401 `PIN_REQUIRED`), PIN suite (wrong PIN, lockout per client and per profile,
  escalation, idle re-prompt, change, reset CLI, the PIN never in logs/responses/other columns), content-filter
  suite (only the owner sets it; search, resolve, work, shelf, continue and reader context honour it), SQL scoping lint
  (§5.4), egress/robots refusal cases (private IPs, lookalike hosts, redirects off-allowlist, robots
  disallow, robots 403/429/HTML challenge → disallow), host-class budgets never exceeded under load (fake
  clock), progress CAS race, EPUB hostile fixtures (script tags, `onload`, `javascript:` links, zip bomb,
  path traversal), POST-only ajax endpoints still checked against robots, `exclude_prefixes` charging the
  right class, Crawl-delay clamping, no browser UA / impersonation option reachable from config.
- **Frontend** (Vitest + Testing Library + jsdom): screens rendered with `renderWithProviders` and
  `mockApi`; both languages rendered in at least one test per screen; `axe-core` run on picker, shelf and
  reader chrome; reader keyboard and conflict-dialog flows; tap zones and swipe per work direction;
  `tokens.test.ts` (WCAG contrast for every text/background token pair in light, dark and the three reading
  themes) and `npm run lint` running `scripts/check-design.mjs`.
- **Smoke** (integration package): app started with `ONESHELF_FAKE_SOURCES=1`, a script walks setup →
  second profile → search → resolve → read → progress on two "devices" → conflict.
- **Speed tests** (measured, not assumed, `[LIB §11.3, PERF-BENCH-004, PERF-BENCH-005]`): S-2…S-5 and the
  local half of S-6 from §8.6 run in the normal offline suite (they use fake adapters with injected latency
  and a fake clock where timing is logical, and wall-clock percentiles with generous margins where it is
  not); S-1, S-1a, the HDD half of S-6 and the live half of S-7 are live checks on the home server; the local
  half of S-7 (fixture PDF) runs in the normal suite. Also: shelf/work endpoints < 50 ms
  p95 with 5 000 works locally; a single RAM-tier page served < 20 ms p95 in-process; `MemCache.get` < 50 µs
  median; hot-path image check < 5 ms for a 4 000 × 6 000 JPEG (header only); no database write on a cached
  read (E28 cover hit, E29–E34 with warm caches, `GET /api/session`, `GET /api/me`) — sqlite trace callback.
  (E20 and E26 may write: they register covers / apply a stale catalogue, as user-initiated network work.)

---

## 12. Deploy and operations

- **Image**: multi-stage `deploy/Containerfile` — Node 22 builds the SPA → `python:3.13-slim` with `uv`
  installs the backend; non-root user (uid 10001); `HEALTHCHECK` hits `/api/ready`. Works with Podman and
  Docker.
- **Compose**: `network_mode: host` (real client IPs for `TrustedNetwork`), app binds
  `ONESHELF_BIND:ONESHELF_PORT` (default `0.0.0.0:8420`); restart `unless-stopped`.
- **Volumes** (all disks are HDDs, owner answer O-2; layout rationale in §8.4): `/data` (database,
  snapshots, Gutenberg index, and by default the caches) on one 500 GB disk; recommended: the other 500 GB
  disk mounted as `/cache` with `ONESHELF_CACHE_DIR=/cache`, so cache-file churn does not queue behind the
  database's fsyncs `[PERF-DISK-007, ARCH-SELFHOST-011]`; the 1 TB disk is `/content` (permanent downloads, imports, and by default `/content/.oneshelf/backups`; override
  the backup location with `ONESHELF_BACKUP_DIR`, e.g. a separate `/backup` mount). Mount options: `relatime` (default) or `noatime` `[PERF-DISK-011]`.
- **Memory**: the RAM tier (`ONESHELF_RAM_CACHE_MIB`, default 2048) lives in the app process; no container
  memory limit by default; if one is set it must be ≥ the RAM cap + 1 GiB `[PERF-MEM-009]`.
- **Config** (`ONESHELF_*`): `DATA_DIR`, `CACHE_DIR` (default `{DATA_DIR}/cache`), `RAM_CACHE_MIB`
  (default 2048; `0` disables the RAM tier), `BIND`, `PORT`, `TRUSTED_NETWORKS`, `ALLOWED_HOSTS`,
  `FAKE_SOURCES`, `WEB_DIR`, `LOG_LEVEL`, `HTTP_TRUST_ENV` (proxy from environment; default off),
  `WARP_AUTO` (off by default, on in the optional Compose overlay). Each SourceHttp starts on the normal route.
  Retryable reads may switch once on network failure. Success promotes the route for that source in memory.
  One eligible request probes direct after 15 minutes. Concurrent readers stay on WARP during the probe.
  A tunnel failure also triggers a direct retry. Explicit pins (`NOORBOOK_WARP` and `WARP_SOURCES`) take
  precedence and never fall back to direct. Both routes use the same governor and independent DNS verdicts,
  clients and robots checks. The proxy is SOCKS5h on loopback port 41080 with Cloudflare DNS-over-HTTPS
  preflight through the proxy. The WARP container owns its registration. No host routes change.
  `PDF_RENDER_WORKERS` (default 2), `CONTENT_DIR` (default `{DATA_DIR}/content`), `BACKUP_DIR` (default
  `{CONTENT_DIR}/.oneshelf/backups`). `NOORBOOK_TRANSPORT` exists only if O-7 is decided in favour of the
  ECH-only transport (values `plain` default, `ech`); there is no setting that enables impersonation or a
  browser. There is deliberately **no** PIN setting (§4.4).
- **Dependencies added for phase 1 sources**: `pypdfium2` (PDF rendering, wheels, no system packages),
  `selectolax` (fast Lexbor-based HTML parser with CSS selectors — the selectors v1's recipes already use;
  1.0.2 current on PyPI 2026-12-19) for 3asq and Noor Book HTML. Parsed HTML is data only: no script is
  run, no URL from it is fetched unless it passes the egress policy.
- **Startup**: assert pragmas → snapshot + migrate → sync `sources` rows with registered adapters →
  check declared host-class budgets against the caps → create the RAM tier → start the background disk-cache
  index scan (lookups work by path meanwhile) → start reader fetch workers, the off-path verifier, cache
  sweeps, the session-activity flusher and the one-shot RAM warm-up (§8.2) → serve. Shutdown: flush session
  activity, stop workers, close pooled HTTP clients. `/api/ready` is false until migrations finish (not until
  the cache scan or warm-up finish).
- **Owner PIN recovery**: `podman exec -it oneshelf python -m oneshelf.cli reset-owner-pin` on the server
  (§4.4); the README explains it in English and Arabic.
- **Logs**: stdout, structured, no tokens, no PINs or PIN hashes, no request bodies, no full source URLs
  with query strings at INFO.
- **Backups** before phase 7: the owner copies `data/snapshots/` or stops the container and copies
  `oneshelf.db`; phase 3 adds a nightly online-backup with retention (data is small; reading progress is
  the valuable part).

---

## 13. Decisions that differ from v1 (and why)

| v1 | v2 | Why |
|---|---|---|
| Declarative `.osp` recipe plugins, registry, signatures, generator, repair flow | First-party Python adapters in-repo (one module per source, HTML sources share `sources/html.py` helpers) | Personal use, a handful of known sources; the recipe engine was the largest source of complexity and slowness. v1's recipes are kept as *documentation and fixtures* for 3asq and the phase-2 sources. |
| Playwright Chromium (Noor Book reader) + `curl_cffi` with ECH **and `impersonate="chrome"`** | Plain httpx; Noor Book read only through a public PDF link, else external; an ECH-only transport only by owner decision O-7; never impersonation or a browser (P-10) | Browser automation and fingerprint impersonation are evasion, which v2 does not do; they also made v1's Noor Book path fragile (session-bound expiring SVG pages). |
| 3asq: 20 rpm, concurrency 1 for HTML, ajax *and* every image | `site` (1/3 s) and `uploads` (2/s) host classes on the same host via `exclude_prefixes`; progressive chapter list | Every page image waited behind HTML requests; a long chapter list blocked the work screen for a minute. |
| PDF via pdf.js in the browser (dependency bumped for a security advisory) | Server-side rendering with pypdfium2 in sandboxed workers into the normal page pipeline | Phones get small JPEGs page by page, the page caches and prefetch apply, no PDF code runs in the browser. |
| Forest/olive gradients, generic card UI | `docs/DESIGN.md`: Arabic-first, paper-like, one accent, anti-slop rules, token lint | Owner: redesign freely, no "AI slop". |
| DNS-pinned connections | Pre-connect DNS check, fixed allowlists | Pinning defended against untrusted plugins; first-party allowlists make the residual risk negligible. |
| Single user | Profiles + server-side sessions + owner guard + owner PIN (phase 1) | Owner requirement (O-3). |
| No content filter beyond the source default | Per-profile MangaDex content filter set by the owner | Owner requirement (O-1); several people share one server. |
| Disk-only caches (on whatever disk `/data` was) | RAM tier (byte-capped LRU) in front of HDD disk caches; no write on any read path | The server has no SSD (O-2): a random HDD read is ~10 ms+ before a byte moves, and every SQLite commit waits for an HDD fsync. |
| SSE event bus in phase 1 | Not in phase 1 (TanStack Query refetch + progress CAS); phase 4 adds E68 for follows and notifications | Nothing in phase 1 needs push; phase 4's events are thin hints that invalidate queries, never state. |
| Search over SSE across many sources | One NDJSON stream for the first page of all sources (E100), then one request per source for later pages and retries | With nine sources, one request each filled the browser's six connections (§8.4a); each section still fills in as it answers and retries alone. |
| — | Stays in Python (asked 2026-12-22: Go or Rust for speed?) | Measured: the server answers in 1–5 ms (p95 under 7 ms); the seconds were spent waiting for sites and for a free connection, which no language changes. A rewrite would save milliseconds and cost every tested adapter. |
| Gutendex / site search | Local FTS over Gutenberg's offline catalogue | Robots-compliant and much faster (local). |
| Separate `cache.db`, `secrets.db` | One `oneshelf.db` + disk caches + adapter-owned index file | No source sessions/secrets in v2. |
| nginx LAN proxy container | None | One process; host networking gives real IPs. |
| One governor budget per *source* (e.g. 3asq 20 rpm, concurrency 1; MangaDex 60 rpm, concurrency 2) applied to API calls *and* every image host | Budgets per *host class* (API, at-home, each image node, uploads) | Images were queued behind API limits: ~1–3 s per page before any byte moved. |
| Client preloaded 15 next + 4 previous pages, all in the same narrow queue as the current page | Server-side prefetch planner with strict priorities and promotion; client requests the current page first and ≤ 3 preloads | The page on screen waited behind preloads (and behind the browser's ~6-connection limit). |
| Pillow `verify()` + `load()` (two full decodes) + SVG normalisation before serving | Magic bytes + header-only size check + trailer check on the hot path; full decode in the background | Decoding twice cost CPU time on every page before the first byte was served. |
| Reader cache indexed in a SQLite table, a DB write (`last_used_at`) on every hit, 7-day TTL | In-memory index, access times batched, LRU by size only (no TTL); persisted descriptors + versioned page URLs | A hit should cost a file read, not a DB write; a page seen two weeks ago should still open instantly. |
| Text sections re-sanitised on every open | Sanitized once, cached per sanitizer version | Repeated work on every chapter open. |

(v1 causes above were found by reading v1 code, not by measuring it; v2's targets in §8.6 are measured.)

---

## 14. Reference library IDs used

Read via `/home/user/refs/REFERENCE_INDEX.md` → LIB, FEAT, ARCH, DB, API, UX, PERF libraries (grep by ID;
excerpts only).

- **LIB**: LIB-FEATURE-002 (cross-device progress), LIB-FEATURE-010 (multi-user, independent progress),
  LIB-UX-001 (continue shelf), LIB-UX-002 (sync on foreground), LIB-UX-004 (visible conflict policy),
  LIB-UX-017 (reading-mode switcher), LIB-COMM-007 (stale client overwrote newer progress),
  LIB-EBOOK-015 (Readium CSS), LIB-UX-019 (virtual scroll + scrubber), LIB §11.3 (resource-limited
  self-hosting).
- **FEAT**: FEAT-PERS-006 (profile picker), FEAT-MEDIA-001/002/003/005 (continue, next up, resume,
  one entry per series), FEAT-SEC-008 (role-based age restrictions — Kavita; per-profile content filter),
  FEAT-SEC-006 (session/device management), FEAT-SEC-002 (recovery flows are an attack surface).
- **ARCH**: ARCH-APP-003 (modular monolith), ARCH-EVOL-001 (monolith first), ARCH-DATA-002 (shared DB),
  ARCH-DATA-009 (embedded SQLite), ARCH-SELFHOST-001/002/005/006/007/011 (011: HDD storage; DB with random
  writes on an SSD *if possible* — not possible here, hence §5.2/§8.4), ARCH-PERF-004 (rate limiting).
- **DB**: DB-MODEL-001, DB-MODEL-003, DB-CONSTR-002/004/005/007, DB-INDEX-001/007, DB-TXN-001/003/007/008,
  DB-MIGRATION-001, DB-SEC-002 (hash, not secret), DB-SEC-005 (secrets out of code/config), DB-STORAGE-003
  (`synchronous` trade-off; not lowered), DB-SEARCH-002, DB §6 (monotonic progress upsert).
- **API**: API-REST-001/002/006, API-PAGE-002, API-ERROR-001/002/003/004/005/007/008, API-AUTH-009,
  API-SEC-001/002/003/005/008/011 (002 explicit DTOs — no PIN/hash in responses; 003 rate limiting per
  identity — PIN lockout; 011 no secrets in logs), API-REL-002/005/007, API-EVOL-001, API-PROVIDER-004
  (per-provider rate limits), API-PERF-006 (HTTP/2 multiplexing), API-MEDIA-009 (safe media handling).
- **UX**: UX-NAV-001/006/013, UX-ERROR-002/003, UX-A11Y-001/003/005/006, UX-PERS-001/002, UX-PERF-002
  (layout stability during load), UX-FORM-011/012 (password entry, one-time code input — PIN pad).
- **PERF**: PERF-CACHE-004/006/007/008/010 (single-flight, versioned keys, size/eviction, in-process L1,
  memoization), PERF-CONC-002/010 (bounded queues, single-flight), PERF-BACKEND-010/011 (keep-alive,
  background work), PERF-NET-003/008 (connection reuse, DNS delay), PERF-API-001/002 (token bucket, backoff +
  jitter), PERF-MEDIA-007 (avoid full decode), PERF-DISK-001/002/003/007/010/011 (measure the disk, HDD seeks,
  fsync cost, separate hot files, many small files, noatime; v2 serves cache hits as bytes from the RAM tier,
  so PERF-DISK-009 zero-copy no longer applies), PERF-DB-009/013 (group
  commits; `synchronous=NORMAL` only with explicit approval), PERF-MEM-009/010 (memory limits, soak test),
  PERF-FRONTEND-002/004/005 (fetchpriority, reserved space, code splitting), PERF-UX-005 (likely-next
  preloading), PERF-BENCH-004/005 (repetitions, percentiles), PERF-PROFILE-006 (py-spy), PERF-FRONTEND-007
  (right-sized images — server-rendered PDF pages), PERF-FRONTEND-009 (self-hosted, subset fonts).
- **Rev 4 additions**: API-SEC-008 (third-party responses — HTML pages and PDFs — are untrusted),
  LIB-MANGA-006 (Kavita: one reader for manga and PDF pages), LIB-EBOOK-016 (KOReader: PDF as page images),
  LIB-EBOOK-006 (Hindawi/Safahat, phase 2).
- **Design** (`docs/DESIGN.md` §16 lists every ID it uses): UI, DS (tokens, patterns, anti-patterns, A11Y),
  UX, MOT, LIB-UX, BRAND §8 (Arabic/bilingual), GD-ARABIC, GD anti-patterns.

---

## 15. Open items

Owner questions — **all resolved 2026-12-19**:

| # | Question | Resolution (2026-12-19) | Where it landed |
|---|---|---|---|
| O-1 | MangaDex content filter | **Resolved.** Per profile, set only by the owner; ratings `safe`, `suggestive`, `erotica`, `pornographic`; default `safe` + `suggestive` for every profile; applies to everything served to that profile (search, resolve, work, shelf, continue, reader context; Discover in phase 6). No longer a source setting. | §4.5, §5.3 (`works.content_rating`), §6, §7.3; plan E12/E13/E20/E22–E27/E29/E39/E41/E42, `PROFILE_CONTENT_FILTER_DEFAULT`; P0, P1, P2a, P3, P4 |
| O-2 | Which of the server's disks is the SSD | **Resolved: there is no SSD.** 2 × 500 GB + 1 TB, all HDD; 64 GB RAM. RAM tier (byte-capped LRU, default 2 GiB, `ONESHELF_RAM_CACHE_MIB`) in front of the HDD disk caches; no write on any read path; `synchronous=FULL` kept; S-2/S-3 measured on the RAM tier, new S-6 for HDD hits; recommended disk layout; a cheap SSD is a future improvement, not a requirement. `ONESHELF_CACHE_DIR` kept. | §1, §2, §5.2, §8.2–§8.4, §8.6, §12; plan §4.1, §4.6, P0, P3, P6 |
| O-3 | Owner PIN in phase 1, or later | **Resolved: phase 1.** 4–8 digits chosen in the first-run UI (never in repo/config/env/seed), scrypt-hashed in `profiles.pin_hash`, required to select the owner and by `require_owner` (12 h idle re-prompt), lockout per client and per profile, changeable with the current PIN, recovery by `python -m oneshelf.cli reset-owner-pin` on the server. Non-owner profiles have no PIN in phase 1. | §4.1–§4.4, §5.3, §6, §10 P-8; plan E3/E5/E40, P0, P1, P4, P6; ROADMAP phases 1 and 8 |

Verification items (facts we could not confirm from the cloud build environment on 2026-12-19):

| # | Item | Who / when |
|---|---|---|
| O-4 | MangaDex official limits, the at-home report rule and required headers (`api.mangadex.org/docs` was not reachable from the cloud) | P2a reads them on the home server before coding; ledger entry; budgets adjusted only *downwards* without a lead decision |
| O-5 | `api.mangadex.org/robots.txt` verdict (cloud got a bot-challenge page) and the robots files of `uploads.mangadex.org`, `*.mangadex.network`, `api.mangadex.network` | P2a checks first on the home server; if robots.txt is unreadable there too, the RobotsGate disallows (§7.2) and the lead asks the owner before anything else |
| O-6 | Gutenberg robot-access policy page wording | P2a quotes it in the ledger |
| O-9 | robots.txt of `3asq.online` and `www.noor-book.com` (both proxy-blocked from the cloud environment, 2026-12-19); v1's ledger claim that 3asq allows its ajax endpoint was never checked at runtime in v1 | P2b's first step on the home server; verdict per path in `docs/source-ledger/{3asq,noorbook}.md`; the fallbacks in §7.3 apply automatically because RobotsGate enforces whatever the file says |
| O-10 | Noor Book reading path: does a book page link a PDF that a plain GET can download (no CAPTCHA, login or JavaScript token), on which host, allowed by robots? | P2b on the home server, recorded in the ledger. Yes → readable via §8.3a with a `files` host class for that host (allowlist addition reviewed by the lead). No → search + work + "open on Noor Book" |

Owner decisions still needed (rev 4):

| # | Question | Recommendation | Blocks |
|---|---|---|---|
| O-7 | If Noor Book is unreachable with plain TLS from the home server, enable an **ECH-only** transport for that one host? It changes nothing about identity (honest UA, no impersonation, same robots and budgets) but it is a way past a network-level block, which may matter where the owner lives. | Decide only after P2b's home-server check; if plain TLS works the question disappears. Never impersonation either way. | Noor Book only; everything else ships |
| O-8 | 3asq and Noor Book publish no content ratings, so the per-profile content filter (§4.5) cannot act on them and every profile sees them. Add an owner-set `hidden_sources` list per profile? | **Decided 2026-12-19 (delegated to the lead, provisional, owner may change): yes.** Per-profile list, owner-only (E45), stored in `profile_settings`; contract added in phase-2 P2-0, backend P2-6, UI P2-7 (§4.5) | children's profiles seeing unrated sources |
| — | Arabic product name / wordmark | Keep "OneShelf" until the owner names it (DESIGN §15) | nothing |
| — | PDF worker hardening beyond RLIMITs (seccomp / user namespaces) | Later hardening item, scheduled when the lead next revises the roadmap | nothing in phase 1 |

### 15.1 Phase-2 owner decisions and verification items

Decided **2026-12-19**, delegated by the owner to the lead, **provisional: the owner may change any of them**
(each is a source setting or a single constant, so a change needs no redesign). Details: `docs/plan/phase-2.md` §2.

| # | Decision | Where it lands |
|---|---|---|
| O-11 | WEBTOON = link-out only: `access` default `link` (paste a URL, title/cover, open on webtoons.com). `catalog`/`read` exist behind the owner's `access` setting but the `read` code is not written until the owner chooses it | §7.4; `SOURCE_DEFAULT_SETTINGS["webtoon"]`; ledger `webtoon.md` |
| O-12 | Tapas = link-out only (same shape) | §7.4; `SOURCE_DEFAULT_SETTINGS["tapas"]`; ledger `tapas.md` |
| O-13 | Safahat: read the EPUB in OneShelf only if a plain GET with no cookie or account returns it (V-3); otherwise link-out | `SAFAHAT_BOOK_FILES_ENABLED` (False until V-3); ledger `safahat.md` |
| O-14 | Standard Ebooks = the public website, no stored credentials, user-initiated requests only | ledger `standardebooks.md` |
| O-15 | arXiv search or paste only | closed: arXiv was taken out of the app on 2026-12-24 |
| O-8 | Owner-set hidden sources per profile: yes | §4.5, E45 |

Verification items (home server, step 0 of the named package; results go into the ledger with date and exact file):
V-1 WEBTOON robots, image hosts, episode-API lock flags, age gate (P2-1) · V-2 Tapas robots, image CDN, lock flags
(P2-2) · V-3 Safahat `downloads.hindawi.org` robots and a cookie-less EPUB GET (P2-3) · V-4 arXiv
(closed, source removed 2026-12-24) · V-5 Standard Ebooks search paging and
the EPUB link form (P2-5) · V-6 3asq `/manga/page/{p}/?m_orderby=latest` allowed by robots (P2-6).

### 15.2 Phase-3 owner decisions (decided 2026-12-19 for the recommended defaults, provisional; the owner may change them)

Details and the reasons: `docs/plan/phase-3.md` §2. O-16…O-20 below are decided 2026-12-19 as the recommended
defaults, provisional until the owner says otherwise. Contracts for phase 3 (module `files/`, migration `0004`,
E46–E56, a new §8.7 "Files") are written into this document by the plan's P3-0.

| # | Question | Recommended default |
|---|---|---|
| O-16 | Which sources may be downloaded permanently | MangaDex, Gutenberg, 3asq, Safahat (when its book files are enabled), Standard Ebooks: yes · Noor Book: no (v1 rights `reader_cache_only`; owner may enable) · WEBTOON, Tapas: never (terms, not a setting) |
| O-17 | Who may queue downloads | every profile, only for units it can already open; members see/cancel only their own jobs; only the owner deletes files |
| O-18 | Who may import CBZ/EPUB/PDF files | owner only; imports appear under the source "ملفاتي · My files", hideable per profile (O-8) |
| O-19 | Nightly backup location, time, retention | `/backup` on the 1 TB disk (default `/content/.oneshelf/backups`), 04:30 server time, 7 daily + 4 weekly, database only, sessions removed from the copy |
| O-20 | Auto-download while reading; free-space floor | per profile, off by default (INV-8), next 1–3 chapters; downloads pause below 20 GiB free on the content disk |

### 15.3 Phase-4 owner decisions (decided by the lead under the owner's delegation, provisional; the owner may change them)

Details and the reasons: `docs/plan/phase-4.md` §2.

| # | Question | Decision |
|---|---|---|
| O-21 | How often a followed track is checked | every 12 h ± 1 h jitter; a full check at least every 7 days; "check now" (E69) at most once per 10 min per track |
| O-22 | Can one-shot book sources be followed | no: Gutenberg, Standard Ebooks, Safahat, Noor Book and local imports have no follow button |
| O-23 | How long notifications are kept | 90 days or the newest 500 per profile, read or unread; the hourly sweep prunes |
| O-24 | Where the inbox lives | a fifth destination «التحديثات» / "Updates" with an unread count; "Following" is reached from the Updates header and from Settings |
| O-25 | When a shrunken or changed catalogue is believed | ≥ 5 and ≥ 50 % lost → suspicious (held, re-checked in 2 h); a second agreeing complete check ≥ 30 min later confirms it; re-keyed units are absorbed without notifications |
| O-26 | Does opening a work page clear its notifications | yes: the work page calls E66 `{work_id}` once when it opens with unread notifications; opening a chapter marks nothing |
| (undo) | How long an unfollow can be undone | 10 min; the toast's Undo shows 8 s, the Following list keeps an Undo row until the window ends |
### 15.4 Phase-5 owner decisions (provisional, 2026-12-20; `docs/plan/phase-5.md` §2)

O-28 corrections are per profile · O-29 reading history on by default, per-profile pause and clear, kept until
cleared · O-30 one highlight style, no colours · O-31 one plain-text note per work, revision CAS · O-32 smart
shelves filter the profile's own library only · O-33 adding to a collection does not shelve the work. Schema:
`0006_organise.sql` (ten per-profile tables, §5.4 rules); never run it on a database before phases 3 and 4 merged.
