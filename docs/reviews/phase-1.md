# Phase-1 review: OneShelf v2, branch `phase-1` @ 9e8a7c4 (P0–P5, P2a/P2b/P3b merged)

Reviewer: lead/management. The scope is `git diff main..phase-1`: 71 commits, 397 files. The spec is CLAUDE.md,
docs/ARCHITECTURE.md, docs/DESIGN.md, docs/plan/phase-1.md and docs/reviews/p0.md. No code was edited. Skills
invoked: `superpowers:requesting-code-review`, used to structure the review, which was done directly rather than
dispatched. No reference-library IDs were used: the findings rest on the spec, the code and the reproductions
below. The reproduction scripts are in `/tmp/p1review/` on the review machine and are not committed.

## Verdict

**Changes are required before the PR: 4 MUST-FIX items.** All four are small and local. One is a security hole
in the owner-PIN rate limit. Two make the open path do extra upstream calls that the v1 lessons were meant to
remove; the fake-source tests cannot see them. One is a reader-settings bug that undoes the `auto` defaults
from migration 0002 for every work after one tap. The rest of the speed path is sound:
- VIEW is never queued behind prefetch, in the fetcher or in the governor.
- Each host class has its own budget, and the governor reserves the last slot and the last token for
  VIEW/NEAR/INTERACTIVE.
- Hot-path validation is header-only (one decode at most), and the full decode runs off the hot path.
- The RAM tier sits in front of the HDD tier, and a hit opens no database connection.
- Next-chapter warm-up exists.

The design passes the DESIGN.md anti-slop list. Three screen-level issues are listed under SHOULD-FIX.

Counts: **MUST-FIX 4 · SHOULD-FIX 13 · LATER 12.**

## 1. Checks (run fresh on 9e8a7c4)

| Command | Result |
|---|---|
| `uv run ruff check .` | All checks passed |
| `uv run ruff format --check .` | 165 files already formatted |
| `uv run mypy oneshelf` | Success: no issues found in 78 source files |
| `uv run pytest -q` | All passed (run alone). A second run, made while the frontend suite and build were running, had **2 failures**: `test_reader_speed.py::test_s4_view_beats_queued_ahead_and_prefetch` and `::test_s4_view_beats_a_prefetch_only_queue`. Three runs of that file alone all passed. See S7. |
| `npm run lint` | Biome: 152 files, no fixes. `check-design: ok` |
| `npm run typecheck` | exit 0 |
| `npm test` | 468 passed |
| `npm run build` | built; the largest chunk is `index` at 409 kB (128 kB gzip); `ReaderRoute` 41 kB |

Authorship: all 71 commits are by `IPurplel`, and no commit message has an AI trailer.

---

## 2. MUST-FIX (blocks the PR; each fix starts with a failing test)

### M1: The owner-PIN lockout can be bypassed by sending guesses in parallel
- **Files:**
  - `backend/oneshelf/profiles/service.py:133-135` (`select_profile`)
  - `backend/oneshelf/profiles/service.py:171-173` (`change_owner_pin`)
  - `backend/oneshelf/profiles/pin_guard.py:36-80`
- **Problem:**
  - `guard.check()` only reads the lockout state. The failure is recorded only after scrypt has run
    (`guard.failure()`). Every request that arrives while earlier guesses are still inside scrypt passes `check`.
  - ARCHITECTURE §4.3/§4.4 require that "every attempt [is] counted before scrypt runs".
  - **Reproduced** (`/tmp/p1review/pin_race.py`): 30 parallel `PUT /api/session` calls with a wrong PIN from one
    client gave 29 × `PIN_INVALID` (29 scrypt verifications) and 1 × `PIN_LOCKED`, against
    `PIN_MAX_FAILURES_PER_CLIENT = 5`.
  - With the 40-thread pool, each lockout window allows about 6–8× the designed number of guesses. The
    per-profile limit is bypassed the same way.
- **Fix:**
  - Make one attempt atomic in `PinGuard`. Add `begin(profile_id, client, pin_hash) -> Attempt` that, under the
    lock:
    1. clears the profile key on a hash change (as `check` does);
    2. raises `PIN_LOCKED` if `failures_in_window + in_flight >= limit` for the client or the profile key;
    3. otherwise increments `in_flight` on both keys.
  - `Attempt.failed()` decrements `in_flight` and records the failure (the current `_record` logic), returning
    `attempts_left`. `Attempt.ok()` decrements `in_flight` and clears both keys.
  - Use it in both call sites and in `_pin_failed`. Never run scrypt outside an `Attempt`.
  - A simpler alternative is acceptable: one `threading.Lock` per profile id held across
    check → verify → record. Scrypt takes tens of ms, so serialising owner attempts costs nothing.
- **Tests (`tests/integration/test_pin_api.py`):**
  - 20 threads send a wrong PIN for the owner from one client address. Wrap `pin_mod.verify_pin` with a
    counter. Expect at most `PIN_MAX_FAILURES_PER_CLIENT` verifications, and every other response is
    429 `PIN_LOCKED`.
  - The same test for `PUT /api/me/pin`.

### M2: Prefetched page jobs fetch the descriptor themselves (3–4 at-home calls per chapter), and VIEW can wait behind a PREFETCH on the MangaDex chapter lock
- **Files:**
  - `backend/oneshelf/reader/fetcher.py:451-483` (`_submit_alias_page`)
  - `backend/oneshelf/sources/mangadex.py:329-348` (`page_descriptor`, `_base_for`)
- **Problem:**
  - When a page job's descriptor is not cached (the next chapter on E30, or the unit itself on E29), the fetcher
    queues one "alias" task per page. Each alias task calls `adapter.page_descriptor()` itself instead of
    joining the `desc:` task that the same plan queued.
  - **Reproduced** (`/tmp/p1review/dup_desc.py`, FakeAdapter with 200 ms latency):
    - `on_page_list` with a next unit → **4** `page_descriptor` calls for the next chapter (1 descriptor
      job + 3 warm pages).
    - `on_context` (E29) → **3** calls for one cold chapter.
  - On MangaDex each call is an `/at-home/server` request in the `athome` class: 40/min, burst 3, and a low
    priority needs 2 tokens. So every chapter opened or warmed spends 3–4× its at-home budget.
  - Each of those calls also holds `MangaDexAdapter._lock(chapter)` for the whole governor wait plus the HTTP
    call, at PREFETCH priority. A VIEW request for the same chapter that has to call `_base_for`/`_athome`
    then blocks on that lock. It cannot raise the holder's ticket, which is a priority inversion of P-6.
  - The S-4/S-5 tests use FakeAdapter, which has no such lock and no at-home budget, so they cannot see this.
- **Fix:**
  - Remove the alias task. Make the descriptor job carry its follow-up: give `Job`/`_Task` an optional
    `then_pages: tuple[int, ...]`.
  - When `_run_descriptor` stores the descriptor, it calls `self._schedule_one(Job("page", unit, t.ticket.priority,
    i, t.origin))` for each index. This keeps the descriptor's current (possibly raised) priority, and these
    jobs then find the descriptor in the cache.
  - `on_context`/`on_page_list` then emit a single descriptor job with `then_pages`, not separate page jobs.
  - Do **not** make a worker wait on another queued task: with `_low_limit` workers all waiting, that
    deadlocks.
  - In `mangadex.py`, memoise the whole at-home answer `(base, hash, files, dataSaver)` per chapter for
    `ATHOME_BASEURL_TTL_S`. `page_descriptor` then returns from the memo when it is fresh, so a descriptor right
    after `_base_for`, or the other way round, costs no second call. See S3 for the remaining lock inversion.
- **Tests:**
  - `tests/unit/reader/test_fetcher.py`: the reproduction above. Exactly **1** `page_descriptor` call for the next
    unit and 1 for an E29 warm-up, and the warm pages are still fetched.
  - `tests/unit/sources/test_mangadex.py`: `page_descriptor` then `fetch_page` within the TTL makes one at-home
    request (FakeSourceHttp call log).

### M3: Opening an uncached EPUB/PDF calls `book_file()` on the request thread, then calls it again in the download job
- **Files:**
  - `backend/oneshelf/reader/service.py:74-95` (`_classify`, called by `_load` on every E29 with `fresh=True`
    and on every memo miss of E30–E34)
  - `backend/oneshelf/reader/fetcher.py:353-357` (`_run_book`)
  - `backend/oneshelf/sources/gutenberg/adapter.py:191-195`
  - `backend/oneshelf/sources/noorbook.py:277-284`
- **Problem:**
  - For a book-first unit whose file is not cached, `_classify` calls
    `registry.get(source).book_file(unit_key).format` only to learn "epub" or "pdf". That call is a network
    request: Gutenberg fetches the OPDS entry and Noor Book fetches the book page, both at INTERACTIVE. It runs
    synchronously inside E29.
  - The download task (`_run_book`) then calls `book_file()` again before downloading.
  - The Gutenberg class is 0.5/s with burst 1, so on a cold open the second OPDS call and the EPUB download
    each wait about 2 s for a token. That is ≥ 4 s of pure budget wait plus three round trips before the first
    spine item. Noor Book has the same pattern (site class 0.5/s).
  - If `book_file` raises (robots, network down, `capability`), the whole E29 fails with 409/503 instead of
    returning a context. The reader then shows an error rather than "preparing" or "unavailable".
  - FakeAdapter's `book_file` is free, so no test notices.
- **Fix:**
  - Keep one `FileRef` per unit. Add `ReaderFetcher.book_ref(unit, priority) -> FileRef`, memoised in memory
    (`unit_id → (FileRef, expires)`, TTL = `ATHOME_BASEURL_TTL_S` or a new `BOOK_REF_TTL_S` in `defaults.py`).
  - `_run_book` uses the memo and fetches it only on a miss.
  - Better still for `_classify`: let `SourceInfo` declare `book_format: Literal["epub", "pdf"] | None`. It is
    `"epub"` for Gutenberg and `"pdf"` for Noor Book. The fake source stays `None`, and only then is
    `book_file` asked. With that, `_classify` needs no network for the real sources.
  - Wrap any remaining `book_file` call in `_classify` so that a `SourceError` yields `kind="unavailable"` (with
    the error code logged), not a failed E29.
- **Tests (`tests/integration/reader/test_reader_epub.py`):**
  - Use a counting adapter whose `book_file` sleeps and counts. A cold E29 → E32 → E33 makes **1**
    `book_file` call.
  - E29 with `book_file` raising `SourceError("unavailable")` → 200 with `kind == "unavailable"` (or the agreed
    kind), not 503.

### M4: The reader settings sheet stores mode, direction and fit for the whole profile, with no way back to Auto
- **Files:**
  - `frontend/src/features/reader/SettingsSheet.tsx:31-58`
  - `frontend/src/features/reader/PagesReader.tsx:268-271` (`changeSettings`), `:410-416`
- **Problem:**
  - `changeSettings` PATCHes `reader_pages` to `/api/me/settings` for every change.
  - The sheet offers only `paged | vertical` for mode and `width | height | original` for fit. `auto`, the
    stored default since migration 0002, is not an option. The sheet also shows the *resolved* mode, so `auto`
    can never be displayed or chosen again.
  - Result: switching one webtoon to "strip" makes **every** manga open as a strip from then on, and choosing
    "width" on a phone also forces width on the desktop. Setting direction to "rtl" for one mis-tagged comic
    makes every LTR comic RTL.
  - DESIGN §11: direction is "overridable per reader session", never stored for the profile.
  - The P5 screenshots (settings sheet, ar-light 390) show the trap: Mode has no Auto and Fit has no Auto.
- **Fix:**
  - Add `auto` as the first option of the Mode and Fit segmented controls (`reader.settings.mode.auto`,
    `reader.settings.fit.auto`, en + ar). Show the stored value (`settings.reader_pages.mode/fit`), not the
    resolved one.
  - Direction: keep the change in `local` only (session state, as `local.direction` already is) and do not
    PATCH it. The stored `direction` stays `auto`.
  - Optional, if cheap: a quiet line under Mode, "يُطبَّق على كل الأعمال" / "Applies to all works", so the scope
    of the stored choice is clear.
- **Tests (`PagesReader`/`SettingsSheet` Vitest):**
  - Choosing Auto PATCHes `{reader_pages: {mode: 'auto'}}`.
  - Choosing a direction PATCHes nothing, and the reader flips.
  - A profile with `mode: 'auto'` shows Auto selected.

---

## 3. SHOULD-FIX (fix in this phase; each is cheap)

1. **A PDF worker is killed after about 60 s of total render CPU, and the error says "broken book".**
   - Where: `reader/pdf_worker.py:73` sets `RLIMIT_CPU` for the whole process lifetime; `reader/pdf.py:136-152`
     never recycles a worker; `reader/service.py:165-169` maps every `PdfError` to 502 `BOOK_INVALID`.
   - Effect: after a few hundred rendered pages a worker gets SIGXCPU in the middle of a render. The user sees
     a broken-book error for a transient failure.
   - Fix:
     - The worker reports `time.process_time()` in each response header. The slot restarts its worker after a
       job once that value exceeds half of `PDF_WORKER_CPU_S`.
     - Map `PdfError` `timeout`/`crashed` to 503 `SOURCE_UNAVAILABLE` with `retry_after`. Keep
       `encrypted`/`invalid`/`too_many_pages` as `BOOK_INVALID`.
   - Test: set `PDF_WORKER_CPU_S` low and render N pages; all succeed.
2. **HDD stat storm on the request thread after a restart.**
   - Where: `reader/service.py:271` (E30) and `:353-355` (every E31 with `hint=view`) call
     `caches.pages.contains()` for **every page of the chapter**. `fetcher._schedule_one` then checks each job
     again.
   - Effect: until `DiskCache`'s background scan finishes (minutes for a 20 GB cache on an HDD, while the scan
     itself is walking the disk), each `contains` is an `is_file()` stat. That is 2 × N cold stats per view,
     before the response is sent. This is exactly the S-6 window ("after a restart"), and CI disks hide it.
   - Fix:
     - Add `DiskCache.contains_known(key) -> bool | None` that answers from the RAM tier or the index and
       returns `None` before the scan.
     - The planner treats `None` as "not cached", and `_fetch_page_now` already re-checks with `get()` in the
       worker, off the request path.
     - Do the E31 scheduling after the response (Starlette `BackgroundTask`), or at least only over the NEAR
       window.
   - Test: patch `Path.is_file` to raise during a VIEW request with `_scanned = False`.
3. **MangaDex chapter lock inversion (remainder of M2).**
   - Where: `mangadex.py:339-348`. `_base_for` holds `_lock(chapter)` across the governor wait of whichever
     ticket arrived first. After the base-URL TTL, an AHEAD page task can hold it while VIEW for the same
     chapter waits.
   - Fix: keep a per-chapter in-flight record with the holder's `Ticket`. A second caller calls
     `holder.raise_to(my_priority)` before it waits on the lock (the governor listener then re-orders the
     holder).
   - Test: a holder at AHEAD with a slow fake at-home call, then VIEW arrives; the holder's ticket becomes VIEW.
4. **Gutenberg has one class with concurrency 1, so nothing can be reserved for VIEW.**
   - Where: `settings/defaults.py:157` and `gutenberg/catalog_index.py:137`.
   - Effect: the weekly `pg_catalog.csv.gz` download at BACKGROUND holds the only slot for its whole transfer.
     A book open waits behind it and fails with `rate_limited` after `GOVERNOR_MAX_WAIT_S[INTERACTIVE]` = 15 s.
   - Fix (lead decision, defaults file): either set concurrency to 2 at the same 0.5/s rate (the reservation
     rule then keeps one slot for VIEW/INTERACTIVE), or move `/cache/epub/feeds/` into its own class.
5. **A VIEW page whose slot is granted late can still answer 503.**
   - Where: `reader/service.py:345` waits `GOVERNOR_MAX_WAIT_S[priority]` for the task, which is exactly the
     governor's own maximum wait. A request granted at 19 s whose fetch takes 2 s times out at 20 s while the
     task succeeds.
   - Fix: use `GOVERNOR_MAX_WAIT_S[p] + HTTP_READ_TIMEOUT_S`, the same pattern as `descriptor_ex` (`+ 5`).
6. **Migration 0002 can write `null` into settings.**
   - Where: `db/migrations/0002_reader_auto.sql:4-9`. When `$.mode` or `$.fit` is missing, the `CASE … ELSE
     json_extract(...)` yields NULL and `json_set` inserts `"mode": null`. Verified in sqlite3: it gives
     `{"direction":"rtl","mode":null}`. `GET /api/me/settings` then fails validation with a 500.
   - Fix: two guarded statements, for example
     `UPDATE … SET value_json = json_set(value_json,'$.mode','auto') WHERE key='reader_pages' AND
     json_extract(value_json,'$.mode')='vertical'`, and the same for `$.fit`/`'width'`. The migration has not
     shipped (main holds no code), so editing 0002 in place is allowed.
   - Test: in `test_migrate.py`, a row without `mode` is left untouched.
7. **The S-4 speed tests are flaky under CPU load.**
   - Where: `tests/integration/reader/test_reader_speed.py:246,271` assert a wall-clock bound of
     `took <= LATENCY + 0.05`. Both failed when run alongside the frontend checks.
   - Fix: keep the ordering assertion (`started_at <= n0 + 1`) as the proof of S-4. Bound the wait using the
     response's `Server-Timing: wait;dur` (≤ 50 ms) instead of the end-to-end wall time, or loosen the
     wall-clock bound to `LATENCY + 0.25`.
8. **Fixed PIN literals in tests** (CLAUDE.md: "tests use `factories.random_pin()`").
   - Where:
     - `backend/tests/integration/test_pin_api.py:209, 322-333, 340`
     - `backend/tests/unit/db/test_migrate.py:113`
     - `backend/tests/unit/test_cli.py:127`
     - `frontend/src/features/profiles/ProfilePickerScreen.test.tsx:67`
   - Some of these even set the owner PIN to a fixed value. Replace them with `random_pin()`/`wrong_pin()` and a
     frontend `randomPin()` helper in `src/test/`.
9. **An Arabic description shows left-to-right in the English UI.**
   - Where: `features/work/WorkScreen.tsx:244`. The description `<p>` has no `dir="auto"`, so in the English UI
     an Arabic description is laid out LTR. In the screenshot (work-manga en-dark 390) the paragraph's full
     stop lands on the left.
   - Fix: add `dir="auto"` to the description paragraph. Audit the other block-level source text (search result
     descriptions, if any) the same way.
10. **Paged reader at 390 with fit=width: the page is top-aligned and leaves a dead canvas below it.**
    - Where: `features/reader/PagedView.tsx:136-142`. In the ar-light 390 screenshot about 260 px of black sits
      under page 1.
    - Fix: when the fitted page is shorter than the viewport, centre it on the block axis. For example, make the
      scroller `grid place-items-center` (or use `my-auto` on the page wrapper) while `!scrolls`.
11. **Settings screen hierarchy.**
    - Where: `features/settings/SettingsScreen.tsx`, `ProfileForm.tsx` and `profiles/pickers.tsx`.
    - The field labels use two styles: "Name/Avatar/Colour" in strong text, "Or two letters/Language/Appearance"
      in muted text (settings-owner en-dark 1440).
    - The device-local **Appearance** control sits right under the profile form's "Save changes", so it reads
      as part of the form.
    - Fix: use one `Field` label style everywhere, and move Appearance into its own section headed "هذا الجهاز" /
      "This device" (it is stored in `localStorage`, not on the profile).
12. **PIN values stay in the TanStack mutation cache.**
    - Where: `features/profiles/useSelectProfile.ts:11-15`, `features/settings/ChangePinSection.tsx:67` and
      `features/profiles/SetupScreen.tsx:93`.
    - After a failed attempt the PIN stays in `mutation.state.variables` for the mutation `gcTime`.
      ARCHITECTURE §4.4: never in a query cache.
    - Fix: set `gcTime: 0` on these three mutations and call `reset()` in `onSettled`.
13. **P0 SHOULD-4 is still open.**
    - Where: `core/errors.py:102-106` maps every `StarletteHTTPException` to `NOT_FOUND`.
    - Fix: 404/405 → `NOT_FOUND`, 400 → `VALIDATION_FAILED`, anything else → `INTERNAL`.

---

## 4. LATER (P6 / phase 2)

1. **Robots on each MangaDex@Home node.** Every cold chapter usually lands on a new `*.mangadex.network` node.
   Its `robots.txt` fetch is a serial round trip before page 0, which counts against S-1. P6: measure it with
   `bench_open.py`. If it is significant, warm the node's robots at the same ticket as soon as the at-home
   answer arrives (`robots.py:55-70`).
2. **Robots redirects.** `RobotsGate._load` treats a 3xx as a failure and disallows the whole origin for 1 h.
   RFC 9309 §2.3.1.2 asks crawlers to follow at least 5 redirects. Check the 3asq and Noor Book ledgers on the
   home server.
3. **E29 counts as opening a unit.** `reader/service.py:256` calls `fetcher.opened()` in E29. The work-page
   warm-up and the end-card next-unit peek therefore count as "opening" and drop the current unit's queued jobs,
   including the next unit's third warm page. Only E30/E32 should call `opened`.
4. **The warm-up set survives a profile switch.** `features/work/prefetch.ts:4` keeps `warmed` across profile
   switches, so after a switch the new profile's work page does not re-warm (the query cache was cleared). Clear
   it wherever `queryClient.clear()` runs.
5. **`hidden_by_filter` is almost always 0 for MangaDex keyword search,** because the filter goes upstream
   (`library/catalog.py:199`). The "some results hidden" note therefore appears almost only for URL lookups.
   Document this in the plan, or say the note is URL-only.
6. **Tailscale.** The default `TRUSTED_NETWORKS` (`settings/defaults.py:41`) has no `100.64.0.0/10`, and
   `HostGuard` rejects MagicDNS names. The P6 README must show `ONESHELF_TRUSTED_NETWORKS` and
   `ONESHELF_ALLOWED_HOSTS` for Tailscale use. `OriginCheck` also compares `scheme://host`, so a TLS-terminating
   proxy (phase 8) will need forwarded-scheme handling.
7. **SPA headers.** SPA responses (`app.py` `_mount_spa`) send no `X-Content-Type-Options` and no
   `Content-Security-Policy: frame-ancestors 'self'`. The inline pre-paint script in `index.html` needs a hash
   in the CSP.
8. **Egress ports.** `EgressPolicy.check_url` (`sources/policy.py`) accepts any port on an allowlisted host.
   Restrict it to the default 443.
9. **3asq covers.** 3asq covers are fetched at INTERACTIVE in the same `uploads` class as page images
   (`library/catalog.py:510`). A results screen full of covers drains that bucket for a few seconds. Consider
   AHEAD for covers that are not on screen.
10. **Shutdown.** `CatalogService` background threads (`library/catalog.py:435`) are never stopped in the
    lifespan shutdown.
11. **Content-filter memo.** `set_content_filter` does not clear `fetcher.unit_memo`, so E30–E34 keep the old
    decision for up to `PAGE_UNIT_MEMO_TTL_S`. This is allowed by §4.5 (raw URLs are not re-checked), but write
    it down.
12. **Design polish:**
    - Shelf grid titles at 390 use the large serif size and wrap to two lines ("Solo / Leveling"). Use body size
      with a 2-line clamp (`features/shelf/WorkTile.tsx`).
    - The EPUB settings sheet shows raw "1" / "1.6" for text size and line spacing. Show text size as a
      percentage.

---

## 5. Speed path: what was checked and is fine

- **Governor `_POLL_S = 0.25`:** not a latency source. Every release calls `notify_all`, ticket promotion wakes
  waiters through the listener, and token waits sleep exactly the computed hint. The poll is only a fallback.
- **`need_slots = 2` / `need_tokens = 2` for AHEAD and below:** this correctly implements "the last slot and the
  last token are reserved". Side effect: classes with concurrency 2 (`athome`, both 3asq classes, Noor Book
  `site`) run at most one prefetch in flight. That is acceptable, because NEAR (raised by the client preloads)
  is not limited by it. MangaDex `nodes` (concurrency 4) allows 3.
- **Fetcher:**
  - Workers are split so that prefetch can never fill them: `_low_limit = 4 of 8`.
  - A VIEW join raises a queued task in place, and the S-5 path is a single upstream call.
  - Old prefetch expires and the queue is bounded.
- **Host classes:** CDN and image hosts (`nodes`, `uploads`; 3asq `uploads` vs `site` via `exclude_prefixes`)
  have budgets separate from the API hosts. `/at-home/server` is charged to `api` + `athome`.
- **Validation:** hot-path validation is `imagecheck` only, header-only. The full decode runs in `reader/verify.py`
  at BACKGROUND, reading from the RAM tier. There is no second decode on the request path.
- **Cache tiers:** a RAM-tier hit touches neither disk nor database. A disk hit is promoted to RAM. The
  `books` namespace never loads the body (P0 M2 fixed). The unit and session memos keep a cached page request
  free of database connections.
- **Next chapter:** the descriptor plus `NEXT_UNIT_WARM_PAGES` are warmed at PREFETCH, after the open chapter's
  AHEAD work. The only problem is the duplicated descriptor calls in M2.
- **Threads and SQLite:**
  - Sync handlers on AnyIO's 40-thread pool are enough for one household. A VIEW request blocks a thread for at
    most `GOVERNOR_MAX_WAIT_S[VIEW]`.
  - SQLite runs WAL + `busy_timeout=5000`, and there are no writes on read paths.
  - The session-activity flush runs in the background every 600 s.

## 6. Integration seams: what was checked

- **Registry `bind_http` / `bind_stack`:** 3asq and Noor Book get registry-built stacks from their own
  `host_classes`. `check_caps` runs in `SimpleRegistry.__init__` for every adapter. `close()` releases the pools.
  OK.
- **Migration 0002:** the intent is right (old stored defaults become `auto`), but it has the null edge (S6) and
  the reader UI undoes it (M4).
- **Query keys:** `readerContextQuery` is shared by the work-page warm-up, the reader route and the next-unit
  peek (one cache entry, 60 s stale). OK; see LATER 3 for the server-side effect of that peek.
  `queryClient.clear()` runs on profile switch, setup and sign-out, so no profile sees another's cached data.
- **`hidden_by_filter`:** computed from the server-side re-check only (LATER 5). The frontend sums it across
  sources and shows one note. OK.
- **Profile isolation:**
  - Every shelf/progress/settings statement filters by `profile_id`, and the routes take the profile only from
    the session. Another profile's object answers 404.
  - The owner routes (profiles CRUD, content filter, PIN change, sources PATCH, Gutenberg rebuild) all depend on
    `require_owner`, which re-checks the PIN unlock.
  - PIN fields are `SecretStr`, validation errors carry only `loc`/`msg`, and the CLI refuses a non-TTY stdin.
  - Cookies are `HttpOnly; SameSite=Lax`, with `Secure` on HTTPS.
  - `OriginCheck` covers all unsafe methods.
- **EPUB:**
  - Sanitised with nh3: a tag allowlist, no `style`/`class`, `url_schemes=set()`, links rewritten to
    `#os:` fragments, and images limited to in-book resources that pass `check_image`.
  - Served with `sandbox allow-same-origin` (no scripts), and the iframe also has `sandbox="allow-same-origin"`.
- **PDF worker:** started with `-I`, with rlimits applied before pypdfium2 is imported and no form environment.
  The sandbox is only as strong as the rlimits (no seccomp). That is accepted for phase 1.
- **SSRF and robots:** https only, allowlist, no IP literals, every DNS answer must be public, every redirect
  hop is re-checked, and bodies are size-capped. Robots is enforced for every method and host, and
  `Crawl-delay` clamps the governor.

## 7. Design review (DESIGN.md §14)

Screens taken with system Chrome and playwright-core at 390×844 and 1440×900, in Arabic/light and English/dark:
setup, picker, PIN, home (and empty), search (and a failing source), shelf, work (manga and book), settings
(owner and member), and the reader. Reader scenarios: paged RTL manga, LTR comic, strip, end card, EPUB paper,
sepia and night, the settings sheets, PDF page and preparing, and the progress conflict. The paged reader was
shot twice: once with the mock's explicit `fit: width`, and once with the stored defaults `mode/fit = auto`.

**Pass against the anti-slop list S-1…S-18:**
- **Surfaces:** no gradients, glass, glows or shadows on cards. Surfaces are flat paper and ink. Colour comes
  from the covers and the single accent, which is used only for the primary action, progress and the ribbon.
- **Emoji and icons:** no emoji in UI copy (emoji appear only as user-picked avatars), and icons always come
  with labels.
- **Layout:** Home opens on "تابع القراءة" under the profile's name, with no hero. Lists are lists. Content is
  start-aligned; centring is used only on the setup, picker and PIN screens.
- **Errors:** errors are inline with icon and text ("Couldn't reach العاشق right now. The other sources still
  work.").
- **Arabic and numerals:** Arabic copy reads naturally (for example the dual "نتيجتان"). Numerals are Western.
- **Reader:**
  - The PIN keypad is LTR in both languages.
  - The scrubber starts on the work's side.
  - The paged reader opens immersive, and `auto` gives the whole page on desktop.
  - The end card focuses its primary action.
  - The EPUB column and themes are calm and readable.

Issues: M4 (the settings sheet), S9 (description direction), S10 (paged page alignment on a phone), S11
(settings hierarchy) and LATER 12.

## 8. After the fixes

Re-run the full command set and add the new tests from M1–M4. P6 must record `bench_open.py` numbers for S-1,
S-1a and S-6 on the home server, including a run right after a restart (S2).

---

## 9. Fix round

Branch `phase-1`, commits after c1cc2d8. Each fix started with a failing test (red seen before the change). Skills invoked: `superpowers:test-driven-development`, `superpowers:verification-before-completion`. No reference-library IDs were used.

| Item | Commit | Test(s) |
|---|---|---|
| M1 PIN attempts counted before scrypt (`PinGuard.begin` / `Attempt`) | cc1b61d | `test_pin_api.py::test_parallel_wrong_pins_cannot_exceed_the_client_limit`, `::test_parallel_wrong_current_pins_cannot_exceed_the_client_limit` |
| M2 one descriptor call per chapter warm-up (`Job.then_pages`, alias task removed); whole at-home answer memoised | 09ec71b | `test_fetcher.py::test_next_unit_warm_up_costs_one_descriptor_call`, `::test_context_warm_up_of_a_cold_unit_costs_one_descriptor_call`; `test_mangadex.py::test_page_then_descriptor_within_ttl_is_one_athome_call` |
| M3 no request-thread `book_file`; `SourceInfo.book_format`; memoised `book_ref` | 0bec777 | `test_book_preparing.py::test_cold_open_asks_the_source_for_the_book_file_once`, `::test_context_never_asks_the_source_on_the_request_thread_for_a_declared_format`, `::test_context_with_a_failing_book_file_is_unavailable_not_an_error` |
| M4 Auto for mode/fit, stored values shown, direction session-only | e34c556 | `ReaderRoute.test.tsx`: "choosing Auto for the mode patches E12 with auto…", "a profile with mode and fit on auto shows Auto selected…", "a direction choice applies to this session only…" |
| S1 PDF worker recycled before RLIMIT_CPU; timeout/crashed to 503 | 6c1b848 | `test_pdf_pool.py::test_a_worker_is_recycled_before_its_cpu_limit_and_every_page_succeeds`; `test_book_preparing.py::test_a_transient_pdf_worker_failure_is_unavailable_not_a_broken_book` |
| S2 `DiskCache.contains_known`, no HDD stat on request threads | 9487c23 | `test_reader_speed.py::test_view_request_stats_no_disk_before_the_index_scan_has_finished`; `test_diskcache.py::test_contains_known_never_touches_the_disk_and_is_none_before_the_scan` |
| S3 at-home holder ticket raised by a waiting VIEW | 09ec71b | `test_mangadex.py::test_a_waiting_view_raises_the_ticket_of_the_at_home_holder` |
| S4 Gutenberg concurrency 2 at the same rate | c94f35b | `test_governor.py::test_gutenberg_background_download_leaves_a_slot_for_a_book_open` |
| S5 VIEW timeout = max wait + HTTP read timeout | 929621e | `test_reader_speed.py::test_view_page_granted_a_slot_late_does_not_time_out_while_its_fetch_runs` |
| S6 migration 0002 guarded per key | 093b77b | `test_migrate.py::test_0002_turns_legacy_reader_defaults_into_auto_and_keeps_explicit_choices` (rows p4, p5) |
| S7 S-4 tests: order assertion kept, wall clock bound is `LATENCY + 0.5 s` | 6c4022e | `test_reader_speed.py::test_s4_*` |
| S8 random PINs (backend and frontend `src/test/pin.ts`) | 4571665, 41cd8cb | all PIN tests |
| S9 `dir="auto"` on the description | 3174fb4 | `WorkScreen.test.tsx`: "lays an Arabic description out right-to-left…" |
| S10 short fit-width page centred | c2df495 | `ReaderRoute.test.tsx`: "a fit-to-width page is centred on the block axis…" |
| S11 one field-label style; "This device" section | a284f21 | `SettingsScreen.test.tsx`: "the device-local appearance control sits in its own…", "every field label uses one style…" |
| S12 PINs dropped from the mutation cache after each attempt | 41cd8cb | `ProfilePickerScreen.test.tsx`: "a failed attempt leaves no PIN…"; `ChangePinSection.test.tsx`: "PIN_INVALID shows the tries left" |
| S13 HTTP exception code mapping | 62c2a52 | `test_errors.py::test_405_is_not_found_and_keeps_allow_header`, `::test_other_http_exceptions_map_to_stable_codes` |

Contract files touched: `sources/base.py` (`SourceInfo.book_format`), `settings/defaults.py` (`BOOK_REF_TTL_S`, Gutenberg concurrency 2), `core/diskcache.py` (`contains_known`), `docs/source-ledger/gutenberg.md` (concurrency).
Deviation from M2: pages that follow a descriptor keep their planned priority (PREFETCH), not the descriptor's possibly raised one, so prefetch never becomes VIEW/NEAR (P-6).
