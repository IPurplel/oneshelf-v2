# OneShelf v2 — Roadmap

Personal/home use only. Each phase ends with every exit criterion met, all tests green, the container
running on the home server, and the docs (ARCHITECTURE, source ledger) updated. Phases are sequential;
packages inside a phase run in parallel (see `docs/plan/phase-N.md`). Scope moves *later*, never quietly
into a running phase.

| Phase | Theme | Depends on |
|---|---|---|
| 1 | MVP: profiles (owner PIN), per-profile content filter, shelf, fast reader (pages, EPUB, **PDF**), progress sync, **MangaDex + Gutenberg + 3asq + Noor Book**, new design (`docs/DESIGN.md`) | — |
| 2 | Remaining v1 sources: WEBTOON, Tapas, Hindawi/Safahat, arXiv (removed 2026-12-24), Standard Ebooks (+ MangaDex follow-ups) | 1 |
| 3 | Files: downloads, storage, import, nightly DB backup | 1 |
| 4 | Follow & notifications (+ live events) | 1 (3 for "download new") |
| 5 | Organise: collections, tags, notes, bookmarks, highlights, history | 1 |
| 6 | Work identity across sources, Discover, comments | 1, 2 |
| 7 | Backup, restore, export | 3, 5 |
| 8 | Remote access and optional PINs for other profiles | 1 |

Revision 2026-12-19 (owner): every one of the nine v1 sources must exist in v2, 3asq (العاشق) and Noor Book
first. They moved into phase 1; the other five became phase 2 (was "More sources", phase 5); Files, Follow
and Organise moved one place later (2→3, 3→4, 4→5). PDF reading moved from Files into phase 1 because Noor
Book serves PDF. The UI/UX is redesigned per `docs/DESIGN.md`.

---

## Phase 1 — MVP

**Scope:** repo skeleton; SQLite + migrations; profiles with "Who's reading?" picker, server-side sessions,
owner-only admin guard; **owner PIN** (chosen in the first-run UI, scrypt-hashed, required to enter the owner
profile and for owner routes with a 12 h idle re-prompt, lockouts per device and per profile, change with the
current PIN, server-side reset CLI — owner answer O-3); **per-profile MangaDex content filter** set only by the
owner (default safe + suggestive — owner answer O-1); trusted-network/host/origin guards; per-profile shelf
(favourite, completed); **four sources**: MangaDex (official API), Project Gutenberg (local index of the
official offline catalogue + OPDS + EPUB), **3asq** (Arabic manga site, public HTML: search, work, progressive
chapter list, pages) and **Noor Book** (Arabic books: search and work pages; reading through the site's
public PDF link if a plain request can reach it, otherwise "open on Noor Book" — ARCHITECTURE §7.3, open items
O-7/O-10); search per source (results fill in per source; a pasted work URL also works); work page with
language tracks and chapter list; pages reader (vertical strip and paged, LTR/RTL by the *work's* direction);
EPUB reader (sanitized, sandboxed); **PDF reader** (rendered on the server into page images by sandboxed
workers, read in the pages reader — ARCHITECTURE §8.3a); per-profile progress with revision CAS, conflict
prompt and sync-on-foreground; "Continue reading" on Home; Arabic-first + English UI built to
**`docs/DESIGN.md`** (tokens, fonts, anti-slop rules, design review per PR); container.
**Fast opening is a core phase-1 goal** (owner complaint about v1, ARCHITECTURE §1 goal 6, §8.6): rate
budgets per host class instead of per source (3asq's HTML and its images get separate budgets on the same
host); strict fetch priorities with promotion (page on screen > next pages > rest of chapter > next chapter >
background); server-side prefetch of the open chapter and the next chapter's first pages; persisted page
descriptors; a **RAM cache tier** (byte-capped LRU, default 2 GiB) in front of size-capped LRU disk caches on
the **HDDs** (the server has no SSD — owner answer O-2) for pages, descriptors, EPUB/PDF files and sanitized
EPUB chapters; no database write on any read path; header-only image validation on the hot path; pooled
keep-alive / HTTP/2 connections.
**Same safety rules as v1, stricter in one place:** robots.txt enforced at runtime for every request
(v1 never checked it for 3asq), no stealth, no browser automation, no TLS fingerprint impersonation (v1's Noor
Book path used it; v2 does not), no CAPTCHA/DRM/paywall bypass, host allowlists, conservative per-host
budgets.

**Exit criteria**
1. Fresh install → setup creates the owner with a PIN the owner types (no default PIN exists anywhere) → owner
   creates a second profile → both appear in the picker on another device; the owner profile asks for the PIN
   there, the second profile does not.
2. As profile B: search MangaDex in Arabic and English, open a work, read a chapter in both modes; search
   Gutenberg, open a book, read it as EPUB.
3. **3asq**: search in Arabic, open a work, the chapter list starts showing within seconds and completes in
   the background, read a chapter right-to-left (paged) and a manhwa as a vertical strip; a pasted 3asq work
   URL opens the work.
4. **Noor Book**: search in Arabic, open a book page. If O-10 found a reachable PDF: read it (first page
   shown with a download progress line before it, pages turn like manga pages, reopening is instant). If
   not: the work shows "open on Noor Book" and nothing pretends otherwise. If the home server cannot reach
   the site at all (O-7 undecided or declined): the source shows "unavailable" with the reason, and every
   other source works.
5. Progress made on device 1 is offered on device 2 when it opens the same unit or returns to the
   foreground; a stale write from device 2 gets the conflict prompt; nothing is ever rewound silently.
6. Profile B cannot see or change profile A's shelf/progress (guard suite green) and cannot reach owner
   routes (403), nor enter the owner profile without the PIN (401 `PIN_REQUIRED`/`PIN_INVALID`, lockout after
   5 wrong tries from one device).
7. No request to a robots-disallowed path; every host class of every source stays ≤ its budget (governor tests
   with a fake clock + live checks); the robots verdict for every host of the four sources is recorded in
   `docs/source-ledger/<source>.md` (open items O-4/O-5/O-9).
8. Reading never creates permanent files; caches stay under their caps.
9. Container on the home server; LAN devices reach it; a non-LAN peer gets 403.
10. **Speed** (ARCHITECTURE §8.6): S-1 first page of a cold MangaDex chapter ≤ 2 s and **S-1a** of a cold 3asq
    chapter ≤ 2.5 s median on the home server (`scripts/bench_open.py`, numbers in the ledgers); S-2/S-3 a
    page / EPUB chapter in the RAM tier ≤ 150 ms with the network disabled; S-4/S-5 prefetch-never-blocks and
    promotion tests green; S-6 a chapter no longer in RAM opens from the HDD ≤ 400 ms p95 on idle disks;
    **S-7** a cached PDF's first page ≤ 400 ms from disk / ≤ 150 ms from RAM; a chapter read once reopens
    fully with the network unplugged.
11. **Owner PIN**: forgotten-PIN recovery works on the home server (`python -m oneshelf.cli reset-owner-pin` in
    the container); after 12 h idle the owner is asked again; the PIN appears in no log, response, config or
    file other than its hash (PIN test suite green).
12. **Content filter**: as the owner, set profile B's filter; B's search, shelf, continue row and work pages
    follow it; B cannot change it; every new profile starts at safe + suggestive. Unrated sources (3asq, Noor
    Book) are visible to every profile unless the owner's answer to O-8 adds per-profile hiding.
13. **Design**: every screen passes the DESIGN.md §14 review (screenshots at 390×844 and 1440×900, Arabic/light
    and English/dark, checklist signed off by the lead); `tokens.test.ts` and the design lint are green.

## Phase 2 — Remaining v1 sources

**Scope:** the five other v1 sources, each only after a capability check recorded in its ledger file
(robots per path, terms, rate limits, bytes opened on the home server): **WEBTOON** and **Tapas** (official
free episodes; vertical strip; no search where robots forbids it), **Hindawi / Safahat** (free Arabic books;
EPUB/PDF), **arXiv** (taken out of the app on 2026-12-24; Atom API + PDF; text PDFs may adopt pdf.js under the rules in ARCHITECTURE §8.3a),
**Standard Ebooks** (OPDS + EPUB). Plus MangaDex follow-ups (per-track preferred scanlation group) and a
"new on 3asq" row from its latest list. v1's recipes and fixtures for these sources are the starting point;
the same rules as phase 1 apply (no impersonation, no browser automation, robots enforced). A source whose
robots/terms forbid what we need is reduced (e.g. URL paste only) or left out, and the owner decides.

**Exit:** each new source has offline fixture tests, an opt-in live test, a ledger file, declared host-class
budgets, and meets the phase-1 speed targets for its kind (or the ledger says why it cannot); all nine v1
sources are present in v2 or have an owner-approved ledger entry saying why not.

**Exit status (P2-8, 2026-12-19):** done offline: fixture tests, a ledger, declared host-class budgets and local speed numbers
(`tests/integration/test_phase2_speed.py`) for all five sources; `bench_open.py` supports the five sources and S-9; all nine
sources are present (WEBTOON and Tapas at the owner-provisional level `link`; WEBTOON `read` deliberately not built, O-11).
**Not ticked until the home-server session** (`docs/source-ledger.md`, README section 8): V-1…V-6 verdicts, the two flags
(`SAFAHAT_BOOK_FILES_ENABLED`, `ARXIV_REDUCED`), live S-1b/S-8/S-9 numbers, owner answers to O-8 and O-11…O-15.

## Phase 3 — Files

**Scope:** storage roots (database on one 500 GB HDD, caches on the other, content on the 1 TB HDD — see
ARCHITECTURE §8.4), crash-safe commit journal, downloads engine
(queue, CBZ for pages, original EPUB/PDF for books, resume, retry/backoff, at BACKGROUND priority under
the same host-class budgets, so downloads never slow the reader), owner-only
"delete files" (independent of shelf/progress, INV-10), local import (CBZ/EPUB/PDF, read with the phase-1
readers), readers prefer local files (INV-11), nightly SQLite online backup with retention, optional
auto-download while reading (off by default, INV-8). **Noor Book is excluded from permanent downloads**
(v1 rights: `reader_cache_only`) unless the owner decides otherwise.

**Exit:** download a MangaDex chapter, a 3asq chapter and a Gutenberg book, unplug the network, read all
three; kill the process mid-download and restart → no half files shown (INV-16/17); an unmounted disk shows
"unavailable", not deleted (INV-18); nightly backup restores into a scratch instance.

**Plan:** `docs/plan/phase-3.md` (packages P3-0…P3-8). Downloads cover only what the reader can already open,
through the same adapters, robots rules and host-class budgets at BACKGROUND priority; WEBTOON and Tapas are
never downloadable (terms). Owner decisions O-16…O-20 (per-source download policy, who downloads, who imports,
backup location/time/retention, auto-download and the free-space floor) ship on the plan's recommended defaults
until the owner answers (ARCHITECTURE §15.2).

## Phase 4 — Follow & notifications

**Scope:** per-profile follows (work + language + track); scheduled checks (~12 h with jitter,
BACKGROUND priority, grouped by source; 3asq checks read only the first chapter-list page); trusted vs
suspicious catalogue (≥50% and ≥5 units lost needs two agreeing complete checks, INV-1); release detection
against a baseline, not "highest number"; per-profile notifications with dedupe keys (INV-22); "new chapters"
badges; SSE `/api/events` for live updates; optional "download new releases" only as an explicit per-follow
opt-in (default off, INV-9).

**Exit:** a fixture source that adds chapters produces exactly one notification per profile following it;
a collapsing catalogue produces a "suspicious" state and no false releases; unfollow undo works.

**Plan:** `docs/plan/phase-4.md` (packages P4-0…P4-12). Owner decisions O-21…O-26 (check interval, no follows for
one-shot book sources, notification retention, the Updates destination, when a changed catalogue is believed, the
work page clearing its notifications) ship as the lead's provisional defaults (ARCHITECTURE §15.3).

**Exit status (P4-12, 2026-12-20): done** on branch `phase-4` (phase 3 merged in). The three exit criteria are the
real-app tests in `backend/tests/integration/test_phase4_exit.py`: `test_adding_chapters_notifies_each_follower_exactly_once`,
`test_collapsing_catalogue_is_suspicious_and_silent`, `test_unfollow_undo_restores_the_follow`; INV-9 adds
`test_download_new_queues_jobs_only_when_opted_in` (downloads go through phase 3's eligibility and job queue). Every
command set is green and the design review screenshots are in `docs/design-review/phase-4/`. Open: owner answers to
O-21…O-26; a live check interval on the home server (the scheduler's real cadence is only exercised offline).

## Phase 5 — Organise

**Scope (all per profile):** collections (multi-membership, ordered), tags, private notes per work,
bookmarks and highlights (EPUB + pages) with operation ids, reading history and simple stats, user
corrections to work metadata (title, type, direction) that survive refresh (INV-4), smart shelves as saved
filters.

**Exit:** two profiles organise the same work differently without seeing each other's data; clearing
history deletes nothing else (INV-23).

**Exit status (P5-12, 2026-12-20):** done on branch `phase-5` (merged with phase 3; phase 4 still to merge).
Two profiles organise the same work independently (`test_exit.py`); every phase-5 id route answers 404 to another
profile's ids and changes nothing (`test_guard_404.py`); clearing history deletes nothing else (`test_inv23.py`,
INV-23); corrections survive a refresh everywhere a work title is shown, including the phase-3 downloads list
(INV-4). Every screen exists in Arabic and English and passed the DESIGN §14 review
(`docs/design-review/phase-5/README.md`). Owner decisions O-28…O-33 ship on the provisional defaults (ARCHITECTURE
§15.4). Deferred: tag rename/delete UI (E86 exists), smart-shelf counts without one evaluation per shelf, the
remaining LATER items in `docs/reviews/phase-5-*.md`.

## Phase 6 — Work identity, Discover, comments

**Scope:** manual merge/split of works across sources (never automatic, INV-3) with a review screen;
search results grouped per work (INV-27); Discover from sources' own lists ("latest", "popular") paged and
cached and filtered by the viewing profile's content filter (ARCHITECTURE §4.5), plus "from your shelf"
suggestions; household comments/reviews per work, gathered across all of
the work's tracks (so a comment on the Arabic MangaDex track and one on a WEBTOON track show together).

**Exit:** merging two tracks moves no files and keeps both profiles' progress; Discover never shows an empty
list on failure (shows the error); comments follow a merge.

## Phase 7 — Backup, restore, export

**Scope:** library backup (DB + settings, no caches/sessions, INV-19), full backup with selected files,
restore (merge or replace, preflight, never rewinding progress), one-way export to portable folders
(INV-20/21), warning when backups live on the same disk as the library.

**Exit:** restore into a clean instance reproduces both profiles' shelves and progress.

## Phase 8 — Remote access and optional PINs for other profiles

**Scope:** the owner PIN already ships in phase 1 (owner answer O-3, 2026-12-19); phase 8 adds an optional PIN
for other profiles, reusing the phase-1 hashing, lockout and session-unlock code (no schema change: `pin_hash`
already exists and is optional for non-owners); a "devices" list with per-device sign-out `[FEAT-SEC-006]`; remote access via Tailscale (recommended: nothing exposed publicly) with the trusted-network list extended to
the tailnet; only if the owner later wants a public HTTPS name: passkeys bound to that name, session cookie
`Secure`, recovery code, and the LAN trust unchanged.

**Exit:** reading from a phone outside the house over Tailscale; owner routes still require the owner PIN
remotely; a profile with its own PIN asks for it; a non-tailnet internet peer still gets 403.

---

### Open items carried by the roadmap

Resolved by the owner on 2026-12-19 (ARCHITECTURE §15): O-1 content filter → per profile, owner-set, default
`safe` + `suggestive`, in phase 1; O-2 → no SSD (all HDD, 64 GB RAM) → RAM cache tier in phase 1; O-3 → owner
PIN in phase 1; all nine v1 sources in v2, 3asq and Noor Book in phase 1; UI/UX redesign (DESIGN.md).
Still open — verification on the home server: O-4/O-5 MangaDex limits and robots, O-6 Gutenberg policy
wording, O-9 robots of 3asq and Noor Book, O-10 Noor Book's PDF download path. Still open — owner
decisions: O-7 ECH-only transport for Noor Book if plain TLS cannot reach it, O-8 per-profile hiding of
unrated sources, the Arabic product name.

### Optional hardware improvement (not planned work)

A small, cheap SSD (120–256 GB) for `/data` and the cache directory would cut disk-tier latency to ~1 ms
and remove most of the per-commit fsync cost. Nothing in the design depends on it; adding one only moves
mount points (ARCHITECTURE §8.4).

### Deliberately not planned

Public multi-tenant hosting, email/passwords, telemetry, AI recommendations, automatic source or language
switching, image-similarity matching, social features beyond household comments, browser automation or
TLS/HTTP fingerprint impersonation for any source, and any bypass of robots.txt, rate limits, logins,
paywalls, CAPTCHAs or DRM.
