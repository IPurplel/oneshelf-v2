# Phase-2 review: OneShelf v2, branch `phase-2` @ 22c8068 (P2-0…P2-7 merged; P2-8 in progress elsewhere)

Reviewer: lead/management. The scope is `git diff 40e547f..phase-2` (`origin/main` = phase-1 merge 40e547f):
23 commits, 197 files, +11 611 / −310. P2-8 (speed tests, bench, README) is being written in another worktree
and is out of scope. The spec is CLAUDE.md, docs/ARCHITECTURE.md (§4.5, §6 E43–E45, §7.4, §15.1),
docs/plan/phase-2.md (owner decisions O-8 and O-11…O-15, decided provisionally by the lead on the owner's
delegation), the five phase-2 ledgers and docs/DESIGN.md. No code was edited. Skill invoked:
`superpowers:requesting-code-review`, used to structure the review; the review itself was done directly, not
dispatched. No reference-library IDs were used: the findings rest on the spec, the code and the reproductions
below. Reproduction script and screenshots: `/tmp/p2review/` on the review machine (not committed). The owner PIN
used there was generated at runtime and never written down.

## Verdict

**One MUST-FIX before the phase-2 PR.** Tapas ships a working "read in OneShelf" level. ARCHITECTURE §7.4,
§15.1 (O-12) and plan §2 say that code is written only after the owner chooses `read`. WEBTOON follows that rule;
Tapas does not. Everything else that is non-negotiable holds:
- Every hop of every request is robots-checked, POST included, and a robots redirect never lends one origin's
  file to another.
- Crawl-delay clamps the governor.
- No cookie, User-Agent override or `Sec-*` header can be sent: a header allowlist enforces this.
- Locked and paid episodes are never `available`.
- The `link` level makes no catalogue or page request.
- Safahat book files are behind their flag, and arXiv is one request per 3 s on one connection.
- Hidden sources answer 404 at every entry point the plan lists.
- The reader hot path gained no database work on a memo hit.

The seven SHOULD-FIX items are cheap. The most visible one is a bidi bug that garbles the 3asq name in error
messages on Home.

Counts: **MUST-FIX 1 · SHOULD-FIX 7 · LATER 12.**

## 1. Checks (run fresh on 22c8068)

| Command | Result |
|---|---|
| `uv run ruff check .` | All checks passed |
| `uv run ruff format --check .` | 211 files already formatted |
| `uv run mypy oneshelf` | Success: no issues found in 87 source files |
| `uv run pytest` | 1231 passed, 0 failed, exit 0. Run twice, once while the frontend suite was running. `addopts` already has `-q`, so `-q` makes it `-qq` and pytest prints no summary line; the count comes from the progress dots. |
| `npm run lint` | Biome: 162 files, no fixes. `check-design: ok` |
| `npm run typecheck` | exit 0 |
| `npm test` | 531 passed (531) |
| `npm run build` | built in 386 ms. The largest chunk is `index` at 414 kB (129 kB gzip), `ReaderRoute` 42 kB |

- **Authorship:** all 23 phase-2 commits are by `IPurplel`, and no commit message has an AI trailer.
- **Live run:** a real backend on 127.0.0.1:8457 with `ONESHELF_FAKE_SOURCES=1` and a fresh data directory,
  serving the built SPA, driven by Chrome through Playwright.
- **API probes (§5):**
  - owner/member isolation for E45
  - the hidden-source 404 matrix
  - `include_hidden`
  - E19 access changes

---

## 2. MUST-FIX (blocks the PR; each fix starts with a failing test)

### M1: Tapas `read` is built and reachable, against O-12
- **Files:**
  - `backend/oneshelf/sources/tapas.py:107-119` (`configure`, `_level`)
  - `backend/oneshelf/sources/tapas.py:284-350` (`_read_episode`, `page_descriptor`, `fetch_page`)
  - `frontend/src/features/settings/SourcesSection.tsx:113-157` (`AccessChoice` offers `read`)
- **Problem:**
  - Once the owner picks "القراءة داخل OneShelf / Read in OneShelf" in Settings (E19 `settings.access = "read"`),
    three things change:
    - Tapas advertises `pages`.
    - Free episodes become `available`.
    - The reader fetches `/episode/{id}`, keeps signed CDN URLs, and downloads and caches the episode images.
  - Tapas' terms forbid automated "offline readers" and copies other than search engines ("not caches or
    archives"). That is why O-12 was decided as link-out.
  - ARCHITECTURE §7.4 and §15.1 and plan §2 record: "the `read` code is not written until the owner chooses it".
  - WEBTOON implements that rule (`webtoon.py:41`, `_READ_BUILT = False`). Tapas has no equivalent.
  - The two comic sources therefore behave differently behind the same radio button, and the Tapas ledger
    (`tapas.md:77`) documents the reading level as if it were decided.
- **Fix:**
  - Mirror WEBTOON.
    - Add `_READ_BUILT = False` in `tapas.py`.
    - At `read`, `list_units` uses `catalog` availability (every unit `external`).
    - `page_descriptor`/`fetch_page` raise `SourceError("capability")` without any request while the flag is
      False.
    - Either delete the image path or keep it unreachable behind the flag until the owner chooses `read`.
  - Failing test first, in `test_tapas.py`:
    - `test_read_level_fetches_nothing_until_built`: `configure({"access": "read"})` gives every unit `external`;
      `page_descriptor` raises `capability` with zero HTTP calls.
  - Update `tapas.md` §5–§6 to say "`read` not built (O-12)".
  - S1 fixes what both adapters advertise.

---

## 3. SHOULD-FIX (fix in this phase; each is cheap)

### S1: WEBTOON at `read` advertises `pages`, and the UI promises reading in OneShelf
- **Files:**
  - `backend/oneshelf/sources/webtoon.py:57-70`: `_info(level)` calls `capabilities_for(level)`, so `read` adds
    `pages`, while `list_units` uses `catalog` (`:221`).
  - `access_levels` (`:69`) lists `read`.
  - `frontend/src/i18n/strings/settings.ts:75-76, 152-153`
- **Reproduced:**
  - `PATCH /api/sources/webtoon {"settings":{"access":"read"}}` → 200.
  - E18 then reports `capabilities = catalog,pages,work`.
  - The Settings option says "Free chapters open here", but every episode still opens on webtoons.com.
- **Problem:**
  - The owner is told something that does not happen.
  - Nowhere does the UI say that `catalog`/`read` go against the source's terms. That was the reason for the
    decision.
- **Fix:**
  - Advertise only the levels that are built: `access_levels = ("link", "catalog")` while `_READ_BUILT` is
    False, for WEBTOON and, after M1, for Tapas.
  - Make `_info` use the effective level.
  - `parse_access` should still accept a stored `"read"`, mapping it to `catalog`, so an existing setting does not
    break startup.
  - Add one hint line under the `catalog` option naming the terms question ("WEBTOON's terms restrict automated
    copying; this is the owner's choice"), in en and ar.
  - Tests:
    - `test_capabilities_follow_access_level`: no `pages` while not built.
    - `SourcesSettings.test.tsx`: only the advertised levels render.

### S2: Requests to a phase-2 path that no host class covers go ungoverned
- **Files:**
  - `backend/oneshelf/sources/governor.py:152-156`: `slot()` yields at once when no class matches.
  - `backend/oneshelf/settings/defaults.py:201-207`: WEBTOON `api` only covers `m.webtoons.com` `/api/`.
  - `backend/oneshelf/settings/defaults.py:236-249`: Safahat `covers`/`files` only cover `/covers/` and `/books/`
    on `downloads.hindawi.org`.
- **Problem:**
  - Every phase-1 host had a class covering every path. Phase 2 put path-prefixed classes on their own hosts, so
    some requests pass the egress policy and robots but get no rate, burst or concurrency limit:
    - `https://m.webtoons.com/robots.txt` and any redirect hop on `m.webtoons.com` outside `/api/`;
    - `https://downloads.hindawi.org/robots.txt` and a redirect of `/books/{id}.epub` to another path.
  - Volume is small, but CLAUDE.md requires every request to respect the per-host-class budget.
- **Fix (lead, contract files):**
  - Give each such host a catch-all class: for example a WEBTOON `m-site` class on `m.webtoons.com` with
    `exclude_prefixes=("/api/",)`, and a Safahat `files-other` class with the `files` budget, excluding `/covers/`
    and `/books/`.
  - Add a startup assertion, tested in `test_phase2_contracts.py`, that for every adapter `/robots.txt` and `/`
    on every allowed host match at least one class.

### S3: Source names are interpolated into sentences without bidi isolation
- **Files:**
  - `frontend/src/i18n/translate.ts:12`: plain string replace.
  - Callers: `ErrorState vars={{ source: source.name }}` in `features/home/LatestRow.tsx:70`, and the search
    errors.
  - `features/home/LatestRow.tsx:48`: `t('home.latest.title')` + `<bdi>name</bdi>` builds the sentence from a
    fragment.
- **Reproduced (en-dark, Home, 3asq unreachable):** the message reads "Couldn't reach 3 · العاشقasq right now".
  The source name `العاشق · 3asq` is split around the RTL run.
- **Problem:** this breaks CLAUDE.md "Isolate LTR fragments … with `<bdi>` or `dir="auto"`" in the opposite
  direction. Every phase-2 name that mixes scripts (`صفحات · Safahat (هنداوي)`, `نور بوك · Noor Book`) has the
  same problem.
- **Fix:**
  - In `translate.ts`, wrap every interpolated value in U+2068 FIRST STRONG ISOLATE … U+2069 POP DIRECTIONAL
    ISOLATE. This is one line and needs no component changes.
  - Change the row title to `'home.latest.title': 'New on {source}'` / `'جديد على {source}'`.
  - Unit test in `translate.test.ts`: a value gets the isolates; an English sentence with the 3asq name keeps
    "3asq" contiguous.

### S4: E44 PUT does not clear the reader's unit memo
- **Files:**
  - `backend/oneshelf/api/works.py:97-104` (`put_track_preferences`)
  - `backend/oneshelf/reader/service.py:154-168`: neighbours are memoised with `ctx.neighbours_known`.
- **Problem:**
  - After a profile changes its preferred group, E30's `next_ref` warm-up and the memoised `prev_id`/`next_id`
    keep the old group's upload for up to `PAGE_UNIT_MEMO_TTL_S` (300 s).
  - E29 recomputes, so the visible next button is right, but the next chapter warmed in the background is the
    wrong upload. The download is wasted and the open is slow.
  - E45 already clears the memo after the owner's change (`api/profiles.py:242`).
- **Fix:**
  - Call `fetcher.unit_memo.clear()` after the PUT. A per-profile drop is nicer, but `clear()` matches E45.
  - Test in `test_track_prefs_api.py`: E30 for chapter 1, PUT `["Group B"]`, E30 again; the scheduled next ref is
    Group B's chapter 2.

### S5: arXiv reduced mode: the first abs-page fetch waits about 15 s behind robots.txt and can time out
- **Files:**
  - `backend/oneshelf/sources/arxiv.py:321-335` (`_warm_pdf_robots`, `get_work`)
  - `backend/oneshelf/sources/robots.py:102-113`: the robots fetch is charged to the `site` class.
  - `defaults.GOVERNOR_MAX_WAIT_S[INTERACTIVE] = 15`
- **Problem:**
  - `ARXIV_REDUCED` is False today, but V-4 may flip it.
  - In reduced mode, `get_work` starts the background robots warm-up and then fetches `/abs/{id}` on `arxiv.org`
    at INTERACTIVE.
  - The warm-up takes the `site` class's only token (rate 1/15 s, burst 1), so the abs request waits up to 15 s.
    INTERACTIVE gives up at 15 s, so a cold-process resolve takes about 15 s or fails with `rate_limited`.
  - Without the warm-up it is the same, because the abs request loads robots.txt itself.
  - Full mode is fine: metadata comes from `export.arxiv.org`, and the PDF is VIEW (20 s wait limit).
  - Otherwise the warm-up is sound:
    - It runs on a daemon thread at BACKGROUND and is charged like any request.
    - It runs at most once per `ROBOTS_TTL_S/2`.
    - Failures are dropped, and the request path re-checks.
- **Fix (lead decision):**
  - Either count robots.txt fetches outside the Crawl-delay clamp (RFC 9309 does not define Crawl-delay; the
    clamp would still space content requests), or give arXiv's `site` class a longer INTERACTIVE wait.
  - In reduced mode, skip `_warm_pdf_robots` in `get_work`; the abs fetch warms it.
  - Test with the fake clock in `test_arxiv_api.py`: in reduced mode, a cold E22 resolve completes.

### S6: The ledgers are stale on the decisions
- **Files:**
  - `docs/source-ledger/tapas.md:5`: "Owner decision O-12 (access level) is open".
  - `docs/source-ledger.md` (index paragraph): "The five phase-2 adapters are stubs … until P2-1…P2-5 land".
- **Fix:** P2-8 owns the index. Record O-12 as decided (link, provisional) and remove the stub sentence. After M1,
  state that Tapas `read` is not built.

### S7: The rewritten `test_pdf_pool` still has a timing assumption and patches a global
- **File:** `backend/tests/unit/reader/test_pdf_pool.py`
- **What is fine:** the dispatch-order observation is a real improvement. It records the order in which jobs leave
  the heap instead of thread wake-up order, and it waits on pool state instead of sleeping.
- **What remains:**
  1. `:137` `assert blocker.is_alive() and ahead.is_alive()` holds only if the VIEW render finishes inside the
     blocker's ~1.3 s render. Under heavy CPU load that is the same flake class the comment describes. The
     dispatch-order assertion on the next line already proves the reserved worker took VIEW while the normal
     worker was busy.
  2. `:89` patches `heapq.heappop` on the shared `heapq` module (`pdf_mod.heapq` is the module), so any other
     thread in the process that pops a heap during the test is recorded or breaks.
- **Fix:**
  - Drop the `is_alive` assertion, or replace it with "the AHEAD job's dispatch index is after VIEW's".
  - Patch a seam in `reader/pdf.py`, for example a module-level `_pop = heapq.heappop` that the pool calls,
    instead of the global.

---

## 4. LATER (P2-8 or phase 3)

1. **Progress and shelf-patch routes ignore hidden sources.**
   - Reproduced, for a member with `fake` hidden:
     - `GET /api/progress/units/{id}` → 200
     - `GET /api/progress/works/{id}` → 200
     - `PATCH /api/shelf/{id}` → 200
   - These routes also ignore the content filter (phase 1), and they touch only the profile's own rows via opaque
     ids.
   - Either list them in §4.5 next to "raw media URLs are not re-checked", or apply `work_visible` in the phase-3
     contract pass.
2. **E28 covers carry no profile check** (pre-existing, §4.5). A hidden source's cover is reachable by its id.
3. **Unbounded per-adapter memory.**
   - `tapas.py:103-104` (`_locked`, `_signed`) and `safahat.py:108-109` (`_no_file`, `_ref_book`) grow for the
     life of the process.
   - Cap them like WEBTOON's `_MAX_REMEMBERED` (`webtoon.py:49`).
4. **Standard Ebooks `fetch_book` accepts any `standardebooks.org` path** (`standardebooks.py:298`). Restrict it to
   `/ebooks/{key}/downloads/*.epub`, as Safahat does with `_EPUB_PATH`.
5. **E43 has no single-flight** (`library/latest.py:37-41`).
   - Two Home loads on a cold cache call `adapter.latest` twice. Wrap the call like the cover single-flight.
   - A cache miss also writes cover rows, the same pattern as E20. That is acceptable, but it is a write on a
     non-reader read path.
6. **E19 access change and the unit memo.**
   - `api/sources.py:89-101` marks tracks stale but leaves `fetcher.unit_memo`, so E31 for a memoised unit keeps
     its old decision until the next E26 refresh fires `on_availability_changed`.
   - This is allowed by §4.5 and covered by `test_access_change.py`; clearing the memo there costs one line.
7. **Search screen copy** (`SearchScreen.tsx:191, 242-250`).
   - "Sources without search" repeats the same sentence once per source.
   - The block stays after a link has been pasted, next to that source's own result section.
   - Fix: one line that names the sources ("WEBTOON and Tapas have no search — paste a link"), hidden while the
     query is a URL.
8. **Two tile sizes on Home at 1440.** "New on" tiles (`LatestRow.tsx:76`, `w-30 lg:w-38`) are narrower than the
   "Recently on your shelf" tiles on the same screen. Use the same width.
9. **WEBTOON cover `Referer`** (`webtoon.py:276`). ARCHITECTURE §7.2 item 5 allows it. V-1 item 5 should confirm
   the CDN needs it for `og:image` covers; drop it if not.
10. **Tapas `X-Requested-With`** (`tapas.py:244`). V-2 should record whether the episode endpoint answers without
    it; send only what is required.
11. **`CatalogService.close()` joins each worker for 2 s in turn** (`catalog.py:140-147`). Use one shared deadline
    so shutdown stays bounded.
12. **The local `main` ref in `/home/user/oneshelf-v2` is stale** (5db494f). `git diff main..phase-2` there shows
    the whole project. Fetch `origin/main` (40e547f) before preparing the PR.

---

## 5. What was checked and is fine

**Source compliance (CLAUDE.md "Sources and network"):**
- **Robots on every request.** `SourceHttp._attempt` (`sources/http.py:218-221`) runs egress policy, DNS check and
  robots for every hop, with `follow_redirects=False`.
  - The robots check is by path and ignores the method, so `post_form` is covered.
  - Robots redirects (`robots.py:83-119`) follow up to 5 hops, each through the egress policy. A cross-origin hop
    makes the original origin disallow-all, and the target's file is kept for the target only.
- **Crawl-delay** goes through `clamp_rate` on every class of the host. arXiv's `site` class is 1/15 s with
  burst 1.
- **Identity.**
  - One UA on the pooled client.
  - `cookies=None`.
  - `_ALLOWED_HEADERS` = accept, accept-language, referer, x-requested-with. A Referer off the source's allowlist
    is refused.
  - No adapter sets a UA, cookie, token or `Sec-*` header.
  - Nothing logs in, solves anything or impersonates.
- **Locked episodes.** WEBTOON `_locked` (provisional flags until V-1) and Tapas' four `data-is-*` flags lead to
  `unit_availability(..., locked=True)`, which is always `external`. Tapas also refuses a locked id in
  `_guard_read` (kept in memory; the stored `external` availability is the durable guard).
- **The `link` level makes no catalogue or page request.** WEBTOON `list_units` (`:216`) and Tapas (`:239`) return
  one external unit before any call. `get_work` reads the series page, as O-11/O-12 intend.
- **Search** is never implemented for WEBTOON or Tapas (robots), and Tapas `/mature` URLs never resolve.
- **Safahat** offers `book_file` only with `SAFAHAT_BOOK_FILES_ENABLED` (False):
  - `list_units`, `book_file` and `fetch_book` each re-check the flag.
  - A non-`PK` body is deleted and marked, with no retry.
  - SVG covers are refused by path.
- **Standard Ebooks** uses only the public pages (O-14). It picks the compatible EPUB over `_advanced`/kepub,
  checks the `PK\x03\x04` magic and stores no credential.
- **arXiv.**
  - `api` is 1 per 3 s, burst 1, concurrency 1, and the client pool is created with `max_connections` = 1.
  - Retries and 429/503 `Retry-After` re-enter the governor.
  - Atom is parsed with `defusedxml` (XXE fixture tested).
  - Size caps apply to every body.
  - PDFs are fetched only from `https://arxiv.org/pdf/{id}` (http links rewritten) and pass the `%PDF-` check.
  - The `warm_robots` thread is sound in full mode; see S5 for reduced mode.
- **SSRF and hosts.** Every URL taken from a page goes through `h.clean_url`/`attr_url` with an explicit host
  tuple. Egress allowlists are per adapter, and `check_resolved` runs on every hop.

**Isolation (reproduced on the live server, member profile with `fake` hidden by the owner):**

| Probe | Result |
|---|---|
| E45 `GET`/`PUT` as the member | 403 |
| E45 owner `PUT` with an unknown id | 422 |
| E18 (member) | `fake` absent, also with `include_hidden=true` (ignored for members; a locked owner session never reaches it, `current_profile` answers 401) |
| E18 (owner) with `include_hidden=true` | all 10 sources |
| E20, E43, E22, E23, E24, E26, E44, E29, E30, `GET /shelf/{id}` | 404 |
| `GET /shelf`, `GET /progress/continue` | 0 items; unhiding brings the shelf item back |
| E19 as the member | 403 |
| E19 owner access change | 200; `mark_source_stale` + `invalidate_source` |

- `track_prefs_repo` filters every statement by `profile_id`. The migration-0003 table cascades with the profile
  and is in the per-profile scoping test.

**Concurrency and speed:**
- **Catalogue `refreshing`** is now sampled before the stored rows (`catalog.py:464-470`) and before
  `count_units` (`:374`). A refresh commits rows and the complete flag and only then deregisters (`finally`,
  `:568-576`). So a "not refreshing" sample means the rows read next are final, and the impossible state
  `complete=False, refreshing=False` can no longer reach a poller.
- **The hidden-source check on the reader** is inside `_load` behind `unit_memo` (`reader/service.py:128`). A memo
  hit for E31 still opens no connection (P-7). E29, which is always fresh, pays one indexed `profile_settings` read
  and one `track_preferences` read.
- **No new database write on any read path.** E44 GET and navigation only read. E45 and E19 write only on owner
  actions.

## 6. Design review (DESIGN.md §2 and §14)

**Screenshots looked at:**
- The 34 committed shots in `docs/design-review/phase-2/`.
- 22 shots of my own at 390×844 and 1440×900, ar-light (owner) and en-dark (member), from the live server with
  real data, nothing stubbed. Screens:
  - Home with the "New on" rows: 3asq unreachable offline, plus the fake source's real E43.
  - The work page with the preferred-group select and the upload disclosure.
  - Search, empty and with a pasted WEBTOON link.
  - Settings, owner (access radios) and member (read-only words).
  - The hidden-sources dialog.

**Verdict: passes the anti-slop list (S-1…S-18).**
- No gradients, glows, blur (the dialog scrim is a flat dim), decorative cards or shadows, emoji icons,
  uppercase or tracked labels, placeholder copy, or third accent.
- New controls are existing components: select, switch, radios with token borders and `surface-sunk` for the
  checked option, the dialog, ErrorState, Skeleton and WorkTile.
- RTL mirrors correctly, and group names are isolated (`dir="auto"`).
- Plurals for "N more uploads" use the CLDR categories.

**Fix before sign-off:**
- S3: the garbled source name in an error message is the one visible defect.
- S1: the WEBTOON "Read in OneShelf" option promises something that does not happen.

**Polish (LATER 7 and 8):**
- The "Sources without search" block repeats its sentence.
- The "New on" tiles are a second tile size on Home.

**Shot coverage:** the committed 1440 owner Settings shot is capped at 2600 px and stops before the WEBTOON and
Tapas access radios. Re-shoot that one (or crop to the Sources section) when S1 lands.

## 7. After the fixes

M1 and S1–S5, S7 each start with the failing test named above. Then rerun both command sets and re-shoot
`settings-sources` (owner, 1440, both themes) and `home` (en-dark, 3asq unreachable) for S1/S3. S6 goes to P2-8.

---

## 8. Fix round

Skills invoked: `superpowers:test-driven-development`, `superpowers:systematic-debugging`,
`superpowers:verification-before-completion`. Base: `p2-8` merged first (431f4ef).

| Item | Outcome | Commit | Test |
|---|---|---|---|
| M1 Tapas `read` | `tapas._READ_BUILT = False`: `read` not advertised, a stored `read` runs as `catalog`, every unit `external`, `page_descriptor`/`fetch_page` make no request. The read code stays behind the flag. Ledger and ARCHITECTURE 7.4 say "built but disabled until the owner chooses `read`". P2-8's Tapas speed tests and `test_tapas*.py` enable the flag by monkeypatch, in the tests only | `fix(sources): gate Tapas read` | `tests/unit/sources/test_tapas_read_gate.py` (red first: 3 failed) |
| S1 advertised levels | `access_levels = ("link","catalog")` for WEBTOON and Tapas; `_info` uses the effective level; Settings offers two radios plus a line that the source's terms restrict automated reading (en, ar); a stored `read` shows as the chapter list. Screenshots re-shot | same commit, `fix(frontend): ... only built access levels` | `test_capabilities_follow_access_level` (webtoon, contracts), `SourcesSettings.test.tsx` |
| S2 host classes | catch-all classes `m-site` (WEBTOON) and `files-other` (Safahat); `ungoverned_probes` in `governor.py` and `assert_governed` at registry startup | `fix(sources): catch-all host classes ...` | `test_phase2_contracts.py::test_every_phase2_host_and_path_maps_to_a_class[*]`, `test_registry_refuses_a_gap_at_startup` (red first) |
| S3 bidi | `translate.ts` isolates (U+2068 ... U+2069) interpolated values whose script runs against the sentence or mixes scripts; same-script values are left alone (isolating every value broke 62 tests that read relative times and plain names, and gains nothing). Row title is `New on {source}` / `جديد على {source}` | `fix(frontend): bidi-isolate ...` | `i18n.test.tsx` (3asq name contiguous), `HomeScreen.test.tsx`. Note: the isolation code was written before the new unit tests; the 7 existing tests that failed were the red step |
| S4 memo | E44 PUT calls `fetcher.unit_memo.clear()` | `fix(api): saving a preferred group clears ...` | `test_track_prefs_api.py::test_saving_a_preferred_group_redirects_the_next_unit_warm_up` (red first) |
| S5 arXiv reduced mode | **Deferred.** `ARXIV_REDUCED` is False; revisit when V-4 may flip it | none | none |
| S6 ledgers | tapas.md O-12 decided, index stub sentence removed, ARCHITECTURE 7.4 and the webtoon and safahat ledgers list the new classes | docs commit | n/a |
| S7 pdf pool | `PoolPdfRenderer.pop` is a pool-local dispatch seam; the global `heapq.heappop` patch and the `is_alive` assertion are gone | `test(reader): pool-local dispatch seam ...` | `test_pdf_pool.py` (3 runs green) |
| LATER 1 | Hidden source gives 404 on `GET/PUT /progress/units/{id}`, `POST .../read`, `GET /progress/works/{id}` and `PATCH /shelf/{id}` | `fix(api): hidden source answers 404 ...` | `test_hidden_sources_api.py::test_progress_routes_and_shelf_patch_are_404_for_a_hidden_source` (red first) |
