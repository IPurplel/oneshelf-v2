# Phase 2 — Implementation plan (remaining v1 sources)

> **For agentic workers:** every package follows CLAUDE.md "How agents work here" (skills invoked explicitly with
> the Skill tool, reference library via `REFERENCE_INDEX.md` + grep). Implement package by package with
> `superpowers:subagent-driven-development` (one Sonnet worker per package, lead review per PR) or
> `superpowers:executing-plans`. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** the five remaining v1 sources (WEBTOON, Tapas, Safahat/Hindawi, arXiv (removed 2026-12-24), Standard Ebooks) exist in v2
at the capability level their robots.txt and terms allow, plus two follow-ups: a per-track preferred scanlation
group (MangaDex) and a "new on 3asq" row on Home.

**Architecture:** unchanged from phase 1 (ARCHITECTURE §2, §7, §8). Each source is one first-party adapter
module behind the `sources/base.py` contract, talking only through `SourceHttp` (egress → robots → governor →
pooled client), declaring its host classes in `settings/defaults.py`. Comics reuse the pages pipeline, books
reuse the EPUB and server-side PDF pipelines (§8.3, §8.3a); nothing new on the reader hot path.

**Tech stack:** as phase 1 (Python 3.13, FastAPI, httpx, selectolax, defusedxml, pypdfium2; React 19, TanStack
Query, Tailwind 4). **No new dependency** (Atom/OPDS XML via `defusedxml`, HTML via `selectolax`).

**Spec:** `docs/ROADMAP.md` "Phase 2", `docs/ARCHITECTURE.md` (§7, §8, §15), `CLAUDE.md`, this plan, the
ledgers `docs/source-ledger/{webtoon,tapas,safahat,arxiv,standardebooks}.md`. `docs/plan/phase-1.md` stays the
reference for every contract this plan does not change (§3 HTTP contract, §4 internal contracts, §5 FE).

Revision 1, 2026-12-19 (lead). Capability check done from the cloud with WebFetch (the shell proxy refuses
every source host); results in §1 and in each ledger. Everything marked **unverified** is checked on the home
server in each package's step 0 before any code depends on it.

---

## 0. How the work runs

```
P2-0 lead: contracts + stubs (sequential, small) ── merged into branch phase-2
        │
        ├── P2-1 WEBTOON adapter ──────────────┐
        ├── P2-2 Tapas adapter ────────────────┤
        ├── P2-3 Safahat (Hindawi) adapter ────┤
        ├── P2-4 arXiv adapter ────────────────┤  parallel, one branch + worktree each,
        ├── P2-5 Standard Ebooks adapter ──────┤  unit tests on FakeSourceHttp from day one
        ├── P2-6 backend: track preferences,   │
        │        latest row, core fixes ───────┤
        └── P2-7 frontend: preferred group,    │
                 Home latest row, sources UI ──┘
                         │ all merged
                         ▼
        P2-8 integration, live checks, bench, ledgers (sequential)
```

- **Base branch is `phase-2`** (cut from `phase-1` @ 68c8074; phase 1's PR #1 into `main` is still open).
  Package branches `p2-<n>-<slug>` (e.g. `p2-1-webtoon`) start from `phase-2` after P2-0 is merged into it, and
  PR into `phase-2`. If PR #1 merges first, the lead rebases `phase-2` on `main`; packages rebase after.
- Workers: Sonnet (medium). Lead: Opus (high) — owns contracts, reviews every PR against this plan,
  ARCHITECTURE and CLAUDE.md, takes owner decisions (§2) to the owner.
- **Skills (mandatory, say so in the PR):** `superpowers:test-driven-development` before any implementation code
  (each selector / mapping from a fixture first); `superpowers:systematic-debugging` on any failure or
  fixture/live mismatch; `superpowers:verification-before-completion` before saying done (paste the CLAUDE.md
  command output); `superpowers:requesting-code-review` when the package is complete.
- **References:** each package's line below names the starting IDs (all verified present in `/home/user/refs`
  on 2026-12-19). No library has an ID for scanlation-group preference; do not invent one.
- Merge order: P2-0 → P2-6 → P2-1…P2-5 (any order) → P2-7 → P2-8. File ownership (§3) makes conflicts
  impossible except `uv.lock`/`package-lock.json`, which no package touches (no new dependency).
- **Contract files are read-only for P2-1…P2-7** (phase-1 list, plus `sources/access.py`, `sources/html.py`,
  `sources/registry.py`, `db/migrations/0003_*`). Wrong contract → stop and report to the lead.
- Definition of done per package: acceptance tests exist and pass; CLAUDE.md commands pass for the side touched
  (output pasted); no file outside the package's ownership changed; ledger sections filled; new UI strings in
  `en` and `ar`; PR has **References** and **Skills** sections.

### 0.1 Global constraints (every package)

- CLAUDE.md "Sources and network" verbatim: robots.txt obeyed per path incl. Crawl-delay; honest UA
  `OneShelf/2.0 (self-hosted personal reader; +https://github.com/IPurplel/oneshelf-v2)`; never a browser UA,
  `Cookie`, `Sec-*` or client hints; no impersonation, headless browser, CAPTCHA, login automation, paywall/coin
  bypass (P-10). Only episodes/books a signed-out visitor can open are ever fetched.
- A capability robots forbids is **absent** and recorded in the ledger; a capability the source's terms forbid
  is behind an owner decision (§2) and ships at the reduced level until the owner answers.
- `https` only (arXiv's Atom API documents `http://` — the adapter always requests `https://` and upgrades
  `http://arxiv.org/...` links it reads; never plain http).
- Budgets only in `settings/defaults.py` (§4.1); they are caps; Crawl-delay clamps them further at runtime.
- Every new source is **unrated** (`rating_scheme = None`, ARCHITECTURE §4.5); O-8 applies (§2).
- No database write on any read path; source content is untrusted (images through `core.imagecheck`, EPUB
  sanitized, PDF in the sandboxed workers).
- Tests never touch the network; fixtures under `backend/tests/fixtures/sources/<id>/`, provenance in the ledger.

### 0.2 Review focus (failure modes no single happy-path test covers; each has a test in its owner package)

1. **A paid/locked episode in a free series** (WEBTOON Fast Pass / Daily Pass, Tapas wait-until-free or coin
   episodes): must become an `external` unit and never be fetched → P2-1 `test_locked_episode_is_external_and_never_fetched`,
   P2-2 `test_wait_or_pay_episode_is_external_and_never_fetched`.
2. **A pasted URL for a source without search** (WEBTOON, Tapas, and arXiv if O-15 lands reduced): the user
   expects the work to open, not "search not available" → P2-0 `test_url_paste_works_without_search_capability`.
3. **The owner lowers a source's access level** while units are `available` and cached: units must turn
   `external`, the reader must answer `UNIT_NOT_READABLE`, nothing is fetched → P2-6
   `test_access_change_marks_tracks_stale_and_units_follow`.
4. **A book file URL that answers HTML** (Safahat sign-in page, Standard Ebooks thank-you page): must be
   refused as `unavailable`, never stored as a book, never retried with other headers → P2-3
   `test_fetch_book_refuses_html_body`, P2-5 `test_download_answering_html_is_unavailable`.
5. **Two uploads of one chapter with the preferred group missing on one of them**: navigation must still move
   forward exactly one chapter (no skip, no loop) → P2-6 `test_preferred_group_missing_falls_back_without_skipping`.

---

## 1. Capability check (cloud, 2026-12-19) and verdicts

The shell proxy refused every source host (`connect_rejected`); robots files and terms were read with WebFetch,
which returns a summary or short quotes, sometimes from its own stored copy (dates below). The exact files are
re-fetched with the OneShelf UA over plain httpx in each package's step 0 and stored in the ledger.

| Source | robots.txt (`User-agent: *`) | Terms / API policy | Verdict (proposed) |
|---|---|---|---|
| **WEBTOON** (`www.webtoons.com`, `m.webtoons.com`) | www: `Disallow: /*/search`, `Disallow: /*/*/*/list?title_no=*&page=1` (the episode list page *with* `&page=1`), login/account/favorite paths; viewer pages not disallowed for `*`; no Crawl-delay. m.: only `/favorite`, `/member/*` disallowed — `/api/v1/…` allowed. Image CDN robots **unverified**. | Terms §6(b)(iii): users may not "engage in unauthorized “crawling,” “scraping,” or harvesting of content"; §4(b) licence is for personal, non-commercial viewing. `https://www.webtoons.com/en/terms` | **reduced** (owner decision O-11): search absent (robots); default access `link`; `catalog` / `read` only if the owner accepts the terms risk |
| **Tapas** (`tapas.io`) | `Allow: /`, `Disallow: /search`, `/mature`, `/profile`, `/account/`, `/rss/`, `*/subscribers` …; `/series/*/info`, `/series/*/episodes`, `/episode/` allowed; Sitemap line; no Crawl-delay (stored copy 2026-12-19). CDN `us-a.tapas.io` robots **unverified**. | ToS "General Use" 4: no automated system "including … robots, spiders, offline readers" used to fake pageviews/subscribers; 5: spiders allowed for public search engines only, "but not caches or archives of such Content". `https://help.tapas.io/hc/en-us/articles/115005545248-Terms-of-Service` | **reduced** (owner decision O-12): search absent (robots), mature series absent (`/mature` disallowed and login-only); default access `link` |
| **Safahat / Hindawi** (`www.safahat.org`, files `downloads.hindawi.org`) | safahat: `Allow: /`; disallows `/kalimat/ /safahat/ /akhbar/ /blogs/ /news/ /press/`; AI-training crawlers (GPTBot, ClaudeBot …) fully disallowed; `Content-Signal: search=yes,ai-train=no,use=reference`; no Crawl-delay. `www.hindawi.org/robots.txt` 302 → safahat. `downloads.hindawi.org/robots.txt` **unverified** (client error from cloud). | FAQ: "مصرحٌ لكم بشكلٍ قانوني تحميلُ جميع كتب المؤسسة مجانًا" (legally permitted to download all books free), personal reading only, no resale/republishing; public-domain translations CC BY 4.0. `https://www.safahat.org/faqs/`. **New since v1:** book pages say "قم بتسجيل الدخول ليبدأ التحميل" (sign in to start the download) next to plain links `downloads.hindawi.org/books/{id}.epub|.pdf|.kfx`. | **full for search/work; book file pending** V-3 / O-13: read the EPUB only if a plain cookie-less GET returns it; otherwise "open on Safahat" |
| **arXiv** (API `export.arxiv.org`, files `arxiv.org`) | arxiv.org (stored copy 2026-09-25): `Crawl-delay: 15`, `Allow: /abs /pdf /html /list`, `Disallow: /api /search /e-print /src /oai2 …`. `export.arxiv.org/robots.txt` **unverified** (WebFetch reported its own agent robots-disallowed). | API ToU: "make no more than one request every three seconds, and limit requests to a single connection at a time" (all machines); retrieving/storing e-prints "for your own personal use" allowed, not serving them to others; metadata CC0; no implied endorsement. `https://info.arxiv.org/help/api/tou.html`; manual `https://info.arxiv.org/help/api/user-manual.html` (base `http://export.arxiv.org/api/query`, `max_results` ≤ 2000/slice, PDF link `title="pdf"`); bulk/harvest page asks programmatic users to use `export.arxiv.org` `https://info.arxiv.org/help/bulk_data.html`. | **full** (search, work, catalog, PDF) **if** V-4 finds `/api/query` allowed on export.arxiv.org; else **reduced** (O-15): ID/URL paste, metadata from `/abs/{id}`, PDF from `/pdf/{id}`, no search |
| **Standard Ebooks** (`standardebooks.org`) | `User-agent: *` disallows only `/honeypot`; a second group for SEO and AI user agents (incl. claude-user, chatgpt-user) disallows `/ebooks/*/downloads/*` and `/ebooks/*/text*`; Sitemap; no Crawl-delay (stored copy 2026-12-19). | Feeds page: only the New Releases Atom/RSS feeds are free; **OPDS and full Atom feeds are a Patrons Circle benefit** (sign-in with patron email). Bulk downloads also patrons-only. Content CC0. `https://standardebooks.org/feeds`, `https://standardebooks.org/bulk-downloads` | **changed from v1** (owner decision O-14): v1's OPDS path is now members-only → use the public website (search page, ebook page, its EPUB link), one request per user action; no stored credentials |

Phase-2 follow-ups (no new host): **MangaDex preferred scanlation group** per profile and track (`groups_json`
already stored); **"new on 3asq"** from `/manga/page/{p}/?m_orderby=latest` (v1 fixture `latest.html`; robots for
that path is part of phase-1 O-9, still unverified).

---

## 2. Owner decisions and verification items

Owner decisions (plain terms; recorded in ARCHITECTURE §15.1 and the ledger). **Decided 2026-12-19, provisional,
owner may change** (the owner delegated these to the lead): **O-11** WEBTOON = link-out only · **O-12** Tapas =
link-out only · **O-13** Safahat EPUB read in OneShelf only if a plain GET with no cookie or account returns it,
else link-out · **O-14** Standard Ebooks = public website, no stored credentials · **O-15** arXiv: if
`export.arxiv.org` robots disallows `/api`, paste a link or id only · **O-8** owner-set hidden sources per profile:
yes. The table below keeps the original question and recommendation; the "Default until answered" column is now
the **decided** value.

| # | Question for the owner | Recommendation | Default until answered |
|---|---|---|---|
| **O-11** | WEBTOON's terms forbid "unauthorized crawling, scraping or harvesting". Robots allows the pages we would need. How far should OneShelf go? **link**: paste a series URL → OneShelf shows the title/cover and an "open on WEBTOON" button. **catalog**: also lists the episodes (from WEBTOON's own episode API), each opening on webtoons.com. **read**: also shows the free episodes' images inside OneShelf (proxied and cached). | **link** — reading in-app means copying their images, which the terms forbid; WEBTOON has a free official site and app | `link` (decided) |
| **O-12** | Same question for Tapas. Its terms ban automated tools "including … offline readers" and allow copying only to search engines, "not caches or archives". | **link** (same reasons) | `link` (decided) |
| **O-13** | Safahat's book pages now say "sign in to start the download", while the EPUB link itself is a plain public URL and the FAQ says every book may be downloaded free for personal reading. If a plain GET (no cookie, no account) returns the EPUB, may OneShelf download it to read it? | **yes, if** the home-server check (V-3) shows the file answers without any cookie; if it needs an account, no (book stays "open on Safahat") | "open on Safahat" (decided; EPUB only if V-3 shows a plain GET works) |
| **O-14** | Standard Ebooks' catalogue feed (used by v1) is now for paying Patrons Circle members. Use the public website instead (search page, book page, the book's EPUB link — what a visitor's browser loads), or give OneShelf your patron email for the feed? | **public website**, user-initiated only, no credentials stored; robots allows it for ordinary agents | website (decided) |
| **O-15** | Only if `export.arxiv.org/robots.txt` forbids `/api` for us (V-4): arXiv search would be impossible without breaking our robots rule (arXiv's docs designate that host for programs, but robots wins). Accept "paste an arXiv link or id" only? | **yes** — never call the API against robots; ask arXiv only if search is important to you | reduced (no search) (decided, only if V-4 finds `/api` disallowed) |
| **O-8** (phase 1) | Five more unrated sources join (WEBTOON/Tapas comics included). Add an owner-set list of hidden sources per profile? | **yes** (one setting, owner-only, like the content filter) | **decided: yes** (E45, §4.3); contract in P2-0, backend P2-6, UI P2-7 |

The access level of WEBTOON and Tapas is an owner-only **source setting** (`access`, E19), so the owner can
change it later without a code change; `defaults.SOURCE_DEFAULT_SETTINGS` carries the recorded answer. Code for
the `read` level is written only after the owner chooses `read` (P2-1/P2-2 tasks marked **[read]**).

Verification items (home server, step 0 of the named package; results in the ledger with date and exact file):

| # | Check | Package |
|---|---|---|
| V-1 | WEBTOON: robots of `www.`/`m.webtoons.com` and the image host(s) seen in a viewer page (`webtoon-phinf.pstatic.net`?); episode-API fields marking paid/locked episodes; whether `list?title_no=` (no `page`) or `/episodeList?titleNo=` is the work page; series age gate behaviour | P2-1 |
| V-2 | Tapas: robots of `tapas.io` and the image CDN host(s); the `data-is-wait-or-pay` / `data-is-wuf` / `data-is-charging` flags still mark locked episodes | P2-2 |
| V-3 | Safahat: `downloads.hindawi.org/robots.txt`; a cookie-less GET of one `/books/{id}.epub` (status, content type, magic `PK`), redirects; search URL `/search/keyword/{q}/` still serves results; og:image is JPEG | P2-3 |
| V-4 | arXiv: `export.arxiv.org/robots.txt` (exact) and current `arxiv.org/robots.txt` (the cloud copy is from 2026-09-25); one API query and one PDF over https | P2-4 |
| V-5 | Standard Ebooks: search page paging parameter (`?query=&page=&per-page=`), ebook page EPUB link form, whether that link answers the EPUB or a thank-you page (and if so, the plain link it carries) | P2-5 |
| V-6 | 3asq `/manga/page/{p}/?m_orderby=latest` allowed by robots (with phase-1 O-9) | P2-6 |

---

## 3. File ownership

| Package | Owns |
|---|---|
| P2-0 (lead) | `backend/oneshelf/settings/defaults.py`; `oneshelf/sources/{governor,html,registry_core}.py` (caps for the five sources; `build_host_classes` accepts a per-class `hosts`; shared `StubAdapter`); `oneshelf/profiles/settings_repo.py` (`get_hidden_sources`); `oneshelf/sources/{mangadex,noorbook,threeasq}.py` and `gutenberg/adapter.py` (a `latest` that raises `capability` — 3asq's real one is P2-6) ; `oneshelf/sources/{base,access,fake,registry}.py`; `oneshelf/sources/{webtoon,tapas,safahat,arxiv,standardebooks}.py` **stubs** (replaced by their owners); `oneshelf/api/schemas.py`; `oneshelf/db/migrations/0003_track_preferences.sql`; `oneshelf/library/catalog.py` (URL-paste change only, then handed to P2-6); `oneshelf/core/errors.py` (if a code is added); `tests/unit/sources/{test_access,test_phase2_contracts}.py`; `tests/unit/profiles/test_hidden_sources.py`; `frontend/src/api/keys.test.ts`; `tests/unit/test_profile_scoping.py` (adds the new table); `tests/unit/db/test_migration_0003.py`; `tests/integration/test_url_paste.py`; `frontend/src/api/{types,keys}.ts`; `docs/ARCHITECTURE.md` (§6 rows, new §7.4, §15); `docs/source-ledger.md` |
| P2-1 | `oneshelf/sources/webtoon.py`; `tests/unit/sources/test_webtoon.py`; `tests/integration/test_webtoon_api.py`; `tests/fixtures/sources/webtoon/**`; `tests/live/test_live_webtoon.py`; `docs/source-ledger/webtoon.md` |
| P2-2 | `oneshelf/sources/tapas.py`; `tests/unit/sources/test_tapas.py`; `tests/integration/test_tapas_api.py`; `tests/fixtures/sources/tapas/**`; `tests/live/test_live_tapas.py`; `docs/source-ledger/tapas.md` |
| P2-3 | `oneshelf/sources/safahat.py`; `tests/unit/sources/test_safahat.py`; `tests/integration/test_safahat_api.py`; `tests/fixtures/sources/safahat/**`; `tests/live/test_live_safahat.py`; `docs/source-ledger/safahat.md` |
| P2-4 | `oneshelf/sources/arxiv.py`; `tests/unit/sources/test_arxiv.py`; `tests/integration/test_arxiv_api.py`; `tests/fixtures/sources/arxiv/**`; `tests/live/test_live_arxiv.py`; `docs/source-ledger/arxiv.md` |
| P2-5 | `oneshelf/sources/standardebooks.py`; `tests/unit/sources/test_standardebooks.py`; `tests/integration/test_standardebooks_api.py`; `tests/fixtures/sources/standardebooks/**`; `tests/live/test_live_standardebooks.py`; `docs/source-ledger/standardebooks.md` |
| P2-6 | `oneshelf/library/{catalog,catalog_write,track_prefs_repo,track_prefs,latest,shelf_repo}.py`; `oneshelf/api/{profiles,shelf,progress}.py` and `oneshelf/profiles/service.py` (E45 and hidden-source filtering only); `oneshelf/progress/**` (hidden-source filter on "Continue reading" only); `tests/integration/test_hidden_sources_api.py`; `oneshelf/api/{sources,works}.py`; `oneshelf/reader/{navigation,service}.py`; `oneshelf/sources/{threeasq,robots}.py`; `oneshelf/app.py` (lifespan shutdown line only); `tests/unit/library/test_{track_prefs,latest}.py`; `tests/unit/reader/test_navigation_prefs.py`; `tests/unit/sources/{test_threeasq_latest,test_robots_redirects}.py`; `tests/integration/test_{track_prefs_api,latest_api,access_change}.py`; `tests/integration/reader/test_open_semantics.py`; `docs/source-ledger/3asq.md` (latest section) |
| P2-7 | `src/features/{home,work,search,settings}/**`; `src/features/shelf/WorkTile.tsx`; `src/features/reader/settings/**` (text-size display only, LATER 12); `src/i18n/strings/{home,work,search,settings,reader}.ts`; `docs/design-review/phase-2/**` |
| P2-8 | `backend/scripts/bench_open.py` (new `--source` values); `README.md` (sources section); `docs/ROADMAP.md` (phase-2 exit tick); `tests/integration/test_phase2_speed.py`; integration fixes anywhere, each named in the PR |

---

## 4. Contract changes (P2-0, lead, before any other package)

### 4.1 `settings/defaults.py` (additions; every figure is a cap)

```
# WEBTOON (ledger webtoon.md; access O-11; V-1). Image hosts are exact, not *.pstatic.net: an image elsewhere
# fails with forbidden_host for that page and the lead adds the host after reading the ledger.
WEBTOON_HOSTS = ("www.webtoons.com", "m.webtoons.com", "webtoon-phinf.pstatic.net", "swebtoon-phinf.pstatic.net")
WEBTOON_CLASSES = {
  "site":   {hosts: ("www.webtoons.com",), rate_per_s: 1/3, burst: 2, concurrency: 2},   # v1: 20/min
  "api":    {hosts: ("m.webtoons.com",), path_prefix: "/api/", rate_per_s: 0.5, burst: 2, concurrency: 1},
  "images": {hosts: ("webtoon-phinf.pstatic.net", "swebtoon-phinf.pstatic.net"), rate_per_s: 2, burst: 4, concurrency: 2},
}
WEBTOON_EPISODES_PAGE = 30; WEBTOON_MAX_LIST_PAGES = 60
WEBTOON_LANGS = ("en", "fr", "es", "de", "id", "th", "zh-hant")   # first path segment of a series URL = track language
# Tapas (ledger tapas.md; access O-12; V-2)
TAPAS_HOSTS = ("tapas.io", "us-a.tapas.io")
TAPAS_CLASSES = {
  "site":   {hosts: ("tapas.io",), rate_per_s: 1/3, burst: 2, concurrency: 2},          # HTML + episodes XHR; v1: 20/min
  "images": {hosts: ("us-a.tapas.io",), rate_per_s: 2, burst: 4, concurrency: 2},
}
TAPAS_EPISODES_PAGE = 20; TAPAS_MAX_LIST_PAGES = 200
# Safahat / Hindawi (ledger safahat.md; book file O-13 / V-3)
SAFAHAT_HOSTS = ("www.safahat.org", "downloads.hindawi.org")
SAFAHAT_CLASSES = {
  "site":   {hosts: ("www.safahat.org",), rate_per_s: 0.5, burst: 2, concurrency: 2},   # v1: 30/min
  "covers": {hosts: ("downloads.hindawi.org",), path_prefix: "/covers/", rate_per_s: 2, burst: 4, concurrency: 2},
  "files":  {hosts: ("downloads.hindawi.org",), path_prefix: "/books/", rate_per_s: 0.2, burst: 1, concurrency: 1},
}
# arXiv (ledger arxiv.md; ToU: <= 1 request / 3 s, one connection; arxiv.org Crawl-delay 15; O-15 / V-4)
ARXIV_HOSTS = ("export.arxiv.org", "arxiv.org")
ARXIV_CLASSES = {
  "api":  {hosts: ("export.arxiv.org",), rate_per_s: 1/3, burst: 1, concurrency: 1},
  "site": {hosts: ("arxiv.org",), rate_per_s: 1/15, burst: 1, concurrency: 1},          # /abs and /pdf share one budget
}
ARXIV_SEARCH_PAGE = 20; ARXIV_MAX_PAGE = 10
# Standard Ebooks (ledger standardebooks.md; website path O-14 / V-5)
STANDARDEBOOKS_HOSTS = ("standardebooks.org",)
STANDARDEBOOKS_CLASSES = {
  "site":   {rate_per_s: 0.5, burst: 2, concurrency: 2, exclude_prefixes: ("/images/",)},
  "images": {path_prefix: "/images/", rate_per_s: 2, burst: 4, concurrency: 2},
}
STANDARDEBOOKS_SEARCH_PER_PAGE = 24
SAFAHAT_BOOK_FILES_ENABLED = False   # lead sets True only after V-3 + owner answer O-13
ARXIV_REDUCED = False                # lead sets True only if V-4 finds /api disallowed (O-15)
SOURCE_ACCESS_LEVELS = ("link", "catalog", "read")
SOURCE_DEFAULT_SETTINGS += {"webtoon": {"access": "link"}, "tapas": {"access": "link"}, "safahat": {},
                            "arxiv": {}, "standardebooks": {}}
SOURCE_ORDER = ("mangadex", "3asq", "noorbook", "safahat", "gutenberg", "standardebooks", "arxiv", "webtoon", "tapas")
LATEST_CACHE_TTL_S = 600; LATEST_ROW_LIMIT = 20          # E43, in the search cache (memory only)
TRACK_PREF_MAX_GROUPS = 5; TRACK_PREF_GROUP_MAX_CHARS = 80
TARGET_FIRST_PAGE_COLD_WEBCOMIC_S = 2.5                   # S-1b (only at access "read")
TARGET_BOOK_FILE_OVERHEAD_S = 1.0                         # S-8: first EPUB spine item <= download time + 1 s
TARGET_SEARCH_FIRST_ANSWER_S = 3.0; TARGET_SEARCH_FIRST_ANSWER_ARXIV_S = 4.0   # S-9 medians, live
```

**As built in P2-0** (differences from the listing above; the code in `defaults.py` is authoritative): the class
tables are plain dicts with a per-class `"hosts"` key (`html.build_host_classes` honours it; WEBTOON, Tapas,
Safahat and arXiv put classes on different hosts); `governor._CAPS` gained the five sources so a declared budget
above the defaults is a startup error; added `LATEST_MAX_PAGE = 10` (E43 `page` bound) and `HIDDEN_SOURCES_MAX = 32`;
`SOURCE_ACCESS_LEVELS` is mirrored by the `AccessLevel` literal (a test keeps them equal).

### 4.2 `sources/base.py` and `sources/access.py`

- `Capability` gains `"latest"`; `SourceAdapter` gains
  `def latest(self, page: int, *, ticket: Ticket | None = None) -> SearchResult` (a source's own "latest" list;
  INTERACTIVE by default; raises `SourceError("capability")` where absent). `FakeAdapter` implements it over its
  works (newest first, 2 per page) and records calls; `FakeAdapter(access_levels=True)` (tests only) takes an
  `access` setting through `access.py` so P2-6 can test access changes without a real adapter.
- New `sources/access.py` (pure, no I/O):
  `AccessLevel = Literal["link", "catalog", "read"]`;
  `def parse_access(settings: Mapping[str, Any], default: AccessLevel) -> AccessLevel` (ValueError on an unknown
  value → E19 `VALIDATION_FAILED`);
  `def capabilities_for(level: AccessLevel, *, has_search: bool) -> frozenset[Capability]`
  (`link` → {work, catalog}; `catalog` → {work, catalog}; `read` → {work, catalog, pages}; plus search if
  `has_search`);
  `def unit_availability(level: AccessLevel, *, locked: bool) -> Literal["available", "external"]`
  (`available` only at `read` and not locked).
  `SourceInfo` gains `access_levels: tuple[AccessLevel, ...] = ()` (non-empty only for WEBTOON/Tapas). An adapter
  with access levels rebuilds `self.info` in `configure()`; the registry already reads `adapter.info` per call.
- Stubs `sources/{webtoon,tapas,safahat,arxiv,standardebooks}.py`: correct `info` (id, name, kinds, languages,
  capabilities as in §6, `rating_scheme=None`, `book_format` for book sources), `host_classes` from defaults,
  `bind_stack()`, `status() = ("unavailable", "not implemented")`, every method `SourceError("disabled")`.
  `registry.py` registers all five in `SOURCE_ORDER` with `build_http(id, config, HOSTS, classes)`.
- Names: `webtoon` "WEBTOON"; `tapas` "Tapas"; `safahat` "صفحات · Safahat (هنداوي)"; `arxiv` "arXiv";
  `standardebooks` "Standard Ebooks". Attribution strings name the source and its licence (Safahat: "مؤسسة
  هنداوي"; arXiv: "arXiv.org — metadata CC0"; Standard Ebooks: "CC0 public-domain editions").

### 4.3 HTTP contract (`api/schemas.py`, mirrored in `types.ts`)

- `Capability` gains `"latest"`; `SourceInfo` gains `access_levels: AccessLevel[]` (`[]` for most sources).
- **E43** `GET /api/sources/{id}/latest?page=` — profile, filter, O-8 when approved. `page` 1–10. →
  `SearchPage` (`query = ""`). Cached in the search cache under `latest:{id}:{page}` for `LATEST_CACHE_TTL_S`.
  Errors: `CAPABILITY_UNAVAILABLE`, `SOURCE_*`, `ROBOTS_DISALLOWED`. Package P2-6.
- **E44** `GET /api/tracks/{id}/preferences` → `TrackPreferences {track_id: Id, preferred_groups: string[],
  groups: string[]}` (`groups` = distinct names in the track's units, most units first). `PUT` with
  `TrackPreferencesWrite {preferred_groups: string[]}` (≤ `TRACK_PREF_MAX_GROUPS`, each 1–80 chars after trim,
  deduplicated, order kept) → `TrackPreferences`. Profile, filter (404 outside it; another profile never sees
  them). Package P2-6.
- **E20 change** (P2-0, in `library/catalog.py`): an `https` URL query is resolved for every source with the
  `work` capability, with or without `search`; a non-URL query on a source without `search` stays
  `CAPABILITY_UNAVAILABLE`.
- **E45** `GET/PUT /api/profiles/{id}/hidden-sources` — owner (`require_owner`), O-8. `HiddenSources
  {source_ids: string[]}` (≤ `HIDDEN_SOURCES_MAX`, each 1–40 chars, deduplicated, order kept); unknown ids → 422;
  the profile must exist (404). Stored as profile setting `hidden_sources` (`profile_settings`, **no migration**);
  read side `settings_repo.get_hidden_sources(conn, profile_id) -> frozenset[str]` is already in P2-0. A profile
  with a source hidden: E18 omits it; E20/E22/E25/E26/E43 and the reader entry points of its works answer 404
  (like the content filter, §4.5); shelf and "Continue reading" hide its works (never deleted). **P2-6** implements
  the endpoint, the service and the filtering in `catalog`/`works`/`shelf`/`progress` queries; **P2-7** the owner UI
  (a per-profile "hidden sources" list in Settings → Profiles) and the key `keys.hiddenSources(profileId)`.
- **E19**: changing `settings.access` validates via `configure()`, clears that source's search/latest cache and
  marks its tracks stale (P2-6), so E26 refreshes units to the new availability.
- No new error code.

### 4.4 Migration `0003_track_preferences.sql`

```sql
CREATE TABLE track_preferences (
    profile_id            TEXT NOT NULL REFERENCES profiles(id) ON DELETE CASCADE,
    track_id              TEXT NOT NULL REFERENCES tracks(id),
    preferred_groups_json TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(preferred_groups_json)),
    updated_at            TEXT NOT NULL,
    PRIMARY KEY (profile_id, track_id)
) STRICT, WITHOUT ROWID;
```
Per-profile table: added to the per-profile list checked by `tests/unit/test_profile_scoping.py`.

### 4.5 Frontend contract (`types.ts`, `keys.ts`)

`AccessLevel`, `TrackPreferences`, `TrackPreferencesWrite`; `SourceInfo.access_levels`; `Capability` + `"latest"`.
Keys: `keys.sources.latest(sourceId, page)` (`['sources', id, 'latest', page]`; `keys.sources` stays the phase-1
array and `keys.sources.all` its alias), `keys.tracks.preferences(trackId)`, `keys.tracks.units`, `keys.hiddenSources(profileId)`;
types `HiddenSources`. Invalidation: PUT E44 →
`preferences(trackId)` and `units(trackId)`; E19 → `sources.all` and every `sources.latest`/`search` key of that id.

### 4.6 P2-0 acceptance tests

- `test_access.py`: `parse_access({}, "link") == "link"`; unknown value → ValueError; `capabilities_for("read",
  has_search=False) == {"work", "catalog", "pages"}`; `unit_availability("read", locked=True) == "external"`.
- `test_migration_0003.py`: applies on a phase-1 database; deleting a profile cascades its rows; per-profile
  scoping test lists the table.
- `test_url_paste.py::test_url_paste_works_without_search_capability`: FakeAdapter with search removed — E20 with
  `https://fake.test/works/fake-manga` → one item; with `q="manga"` → 409 `CAPABILITY_UNAVAILABLE`.
- Registry test: E18 lists nine sources in `SOURCE_ORDER`, the five stubs `unavailable` / "not implemented".
- ARCHITECTURE: §6 rows E43/E44, new §7.4 "Phase-2 sources" (one paragraph + host-class table each, pointing at
  the ledgers), §15 O-11…O-15 and V-1…V-6, LATER 5 and 11 written down (§7 below).

---

## 5. Speed targets per kind

| Kind | Sources | Target | Proof |
|---|---|---|---|
| Comic pages, cold (access `read` only) | WEBTOON, Tapas | **S-1b** first page ≤ 2.5 s median (episode HTML at VIEW on `site` + first image on `images`; episode list already stored) | `bench_open.py --source webtoon\|tapas` on the home server (P2-8) |
| Comic pages, cached | WEBTOON, Tapas | S-2 (RAM ≤ 150 ms), S-6 (HDD ≤ 400 ms p95) unchanged | `test_phase2_speed.py` runs the S-2/S-6 assertions over the WEBTOON adapter with fixtures and the adapter offline |
| EPUB, cold | Safahat, Standard Ebooks | **S-8** first spine item ≤ download time + 1 s | local: fixture EPUB through the real stack on MockTransport; live: bench records download and sanitize separately |
| EPUB, cached | Safahat, Standard Ebooks | S-3 (RAM ≤ 150 ms) unchanged | `test_phase2_speed.py` |
| PDF (text) | arXiv | S-7 unchanged (≤ 400 ms disk / ≤ 150 ms RAM; cold ≤ download + 1 s). A second paper opened within 15 s of the last arxiv.org request waits for the Crawl-delay — recorded, not "fixed" | local S-7 test with an arXiv-shaped text PDF fixture; live bench |
| Search first answer | all with search | **S-9** ≤ 3 s median cold (arXiv ≤ 4 s: one API call behind a 1 req/3 s budget); repeats from the 10-min cache | live, P2-8 |
| Latest row | 3asq | first answer ≤ 3 s cold, ≤ 50 ms cached | `test_latest_api.py` (cached path, adapter offline) + live |

**arXiv and pdf.js (ARCHITECTURE §8.3a "Later"):** decided for phase 2 — arXiv PDFs go through the existing
server-side renderer; pdf.js is **not** adopted (no new frontend PDF engine, no new dependency, same cache tiers
and prefetch). Selectable text stays deferred; revisit only if the owner asks for text selection or search.

---

## 6. Work packages

### P2-0 — Lead: contracts and stubs

**Skills & references:** TDD, verification, code review. API-PROVIDER-001 (adapter interface), API-PROVIDER-003
(capability registry and fallback), API-EVOL-001 (additive changes), DB-MIGRATION-001.

- [x] Write the §4.6 tests (fail), then §4.1–§4.5, then the URL-paste change in `catalog.search`; run the full
  backend and frontend command sets; commit `feat(contracts): phase-2 sources, latest, track preferences`.
- [x] ARCHITECTURE and `docs/source-ledger.md` updates; commit `docs: phase-2 contracts`.
- Done 2026-12-19 on `phase-2`. The E43/E44/E45 **routes** are not in P2-0 (schemas, types, keys only); P2-6 adds
  them. Skipped from the listing: nothing; added: O-8 contract (E45), `latest` stubs on the phase-1 adapters.

### P2-1 — WEBTOON (`sources/webtoon.py`)

**Owns:** §3. **Consumes:** §4.1–§4.2 (`access.py`, `html.py`, `HttpClientLike`), `FakeSourceHttp`, the `Rig`
helper in `tests/unit/sources/_http_helpers.py`.
**Skills & references:** TDD, systematic-debugging, verification, code review. API-PROVIDER-001/003/004,
API-SEC-005/008, PERF-API-001, LIB-MANGA-002 (WEBTOON), LIB-UX-017 (vertical strip as the series' mode).
v1 material: `OneShelf-Adapters/adapters/official/oneshelf.webtoon/{source,manifest}.yaml`, `recipes/*.yaml`,
`tests/fixtures/{list.html,viewer.html,episodes.json}`; v1 ledger rows I-21/I-22 (episode API instead of the
list page; season/episode numbering).

**Step 0 (home server, V-1):** robots of `www.webtoons.com`, `m.webtoons.com` and every image host in one
viewer page (exact files into the ledger); one series page, the first two episode-API pages, and the field(s)
that mark paid/locked episodes (Fast Pass, Daily Pass, `isFree`-like flags); a series behind an age gate →
record what a signed-out GET returns. A disallowed path → stop and report.

**Adapter:** id `webtoon`, kinds `("comic",)`, languages `WEBTOON_LANGS`, `access_levels = SOURCE_ACCESS_LEVELS`,
`progressive_catalog = True` at `catalog`/`read`, capabilities from `capabilities_for(level, has_search=False)`
(search is robots-disallowed: **never** implemented).
- `resolve_url(url) -> str | None`: `https://www.webtoons.com/{lang}/{genre}/{slug}/list?title_no={n}` (also
  `m.webtoons.com`, an episode `…/viewer?title_no={n}&episode_no={e}`) → `source_key = "{lang}:{n}"`; anything
  else → None. Language must be in `WEBTOON_LANGS`.
- `get_work(key)` → `GET https://www.webtoons.com/{lang}/…/list?title_no={n}` as resolved from the URL the user
  pasted (store the canonical path in `source_url`; never add `&page=1`, which robots disallows) →
  `og:title` / `h1.subj`, `og:image` (cover), `og:description`; `content_type = "comic"`,
  `reading_direction = "vertical"`. An age-gate or login answer → `SourceError("unavailable", "age gate")`.
- `list_units(key, lang)`:
  - `link`: no request; one `one_shot` unit `source_key = "series"`, `availability = "external"`,
    `external_url` = the series page, title = the work title. `complete = True`.
  - `catalog`/`read`: `GET https://m.webtoons.com/api/v1/webtoon/{n}/episodes?pageSize=30&cursor={c}` (`Accept:
    application/json`, `api` class), `c` from `result.nextCursor`, stop when `episodeList` is empty or
    `nextCursor` is absent, or at `WEBTOON_MAX_LIST_PAGES`; `progress(batch)` per page; first
    `CATALOG_INTERACTIVE_PAGES` at the caller's ticket, the rest BACKGROUND. Unit: `source_key = str(episodeNo)`,
    title `episodeTitle`, number from `Ep\.?\s*([0-9.]+)`, volume from `Season\s*([0-9]+)` (v1 I-22),
    `published_at` from `exposureDateMillis`, `external_url` = `https://www.webtoons.com{viewerLink}`,
    availability `unit_availability(level, locked=<V-1 flag>)`. Order = API order (reading order).
- **[read]** `page_descriptor(unit_key)` → `GET` the viewer URL (`site`, VIEW/PREFETCH ticket) →
  `#_imageList img._images@data-url` (trimmed) → items = image URLs on `WEBTOON_HOSTS` images hosts (off-host →
  that index `forbidden_host`), `version` = first 12 hex of SHA-256 over the items, `quality = "orig"`.
  `fetch_page` → `get_bytes(item, Referer: https://www.webtoons.com/)` on `images` (the CDN answers 403 without
  it — v1). `unit_key = "{lang}:{n}:{episodeNo}"`.
- `fetch_cover(url)` on `images` (or `site` for an og:image on www).

**Acceptance tests** (`test_webtoon.py` on `FakeSourceHttp`; fixtures = v1's three files copied unchanged plus
step-0 captures):
- `test_resolve_url_cases`: list URL, mobile URL, viewer URL → same key; `/search?` URL, other host, `http:` →
  None; unknown language → None.
- `test_work_mapping`: title/cover/description from `list.html`; `reading_direction == "vertical"`; the request
  URL has no `page=` parameter.
- `test_link_level_makes_no_catalog_request`: `list_units` at `link` → one external unit, zero calls.
- `test_catalog_level_lists_episodes_in_order`: from `episodes.json` — first unit key `"1"`, number `"0"`,
  volume `"1"`, all `external` at `catalog`; cursor paging stops on an empty page; `progress` once per page;
  pages ≥ 3 at BACKGROUND; every call charged to `api` with `Accept: application/json`.
- `test_locked_episode_is_external_and_never_fetched` (Review Focus 1): a locked fixture entry stays `external`
  at `read`; `page_descriptor` for it raises `capability` and makes no call.
- `test_capabilities_follow_access_level`: `configure({"access": "read"})` → `pages` present; `{"access": "x"}`
  → ValueError; no level ever has `search`.
- **[read]** `test_descriptor_from_viewer` (≥ 6 items from `viewer.html`, `data-url` trimmed, version stable);
  `test_fetch_page_sends_site_referer_on_images_class`; `test_off_host_image_is_forbidden_for_that_index_only`.
- `test_no_adapter_sets_user_agent_or_cookie`.
- `test_webtoon_api.py` (Rig + MockTransport + robots fixtures): E20 with a pasted URL → one listing; E22
  resolve; E26 at `link` (one external unit) and at `catalog` (progressive, complete); a robots fixture
  disallowing `/api/` → `list_units` raises `robots_disallowed` and the work falls back to the `link` unit;
  **[read]** E29 `kind = "pages"`, direction `vertical`.
- `tests/live/test_live_webtoon.py` (`@pytest.mark.live`): robots verdicts; one series, episode-list page 1 with
  timings; **[read]** first image decoded by Pillow. Results to the ledger.

### P2-2 — Tapas (`sources/tapas.py`)

**Owns/Consumes/Skills:** as P2-1, with LIB-MANGA-003 (Tapas). v1 material: `oneshelf.tapas/{source,manifest}.yaml`,
`recipes/*.yaml`, `tests/fixtures/{series-info.html,episode.html,episodes.json}`.

**Step 0 (V-2):** robots of `tapas.io` and every image host in one episode page; one `/series/{id}/info`, the first
two `/series/{id}/episodes` pages; confirm the lock flags on a series with wait-until-free episodes; what a
signed-out GET of a mature series returns (expected: not reachable — record and treat as `not_found`).

**Adapter:** id `tapas`, kinds `("comic",)`, languages `("en",)`, access levels and capabilities as WEBTOON
(search is robots-disallowed), `progressive_catalog = True` at `catalog`/`read`.
- `resolve_url`: `https://tapas.io/series/{slug-or-id}` (+ `/info`, `/episodes`), `https://tapas.io/episode/{id}`
  is **not** a work URL (→ None; the user pastes the series). Paths under `/mature` → None.
- `get_work(key)` → `GET /series/{key}/info` → title `.section__top .thumb img@alt`, cover `…@src`, description
  `.description__body`; `content_type = "comic"`, direction `vertical`.
- `list_units`: `link` → one external unit (series page). `catalog`/`read` →
  `GET /series/{key}/episodes?page={p}&sort=OLDEST&max_limit=20` (`Accept: application/json`,
  `X-Requested-With: XMLHttpRequest`, `Referer` = series page) → JSON `data.body` parsed as HTML →
  `li.body__item`: `data-id` key, `a.info__title` title, `a.info__label` number (display only), `data-permalink`
  → `external_url`; **locked** when any of `data-is-wait-or-pay`, `data-is-wuf`, `data-is-wuf-plus`,
  `data-is-charging` is `"true"` (V-2 confirms) → always `external`. Stop on an empty page or
  `TAPAS_MAX_LIST_PAGES`.
- **[read]** `page_descriptor` → `GET /episode/{id}` → `img.content__img@data-src` (on `TAPAS_HOSTS` images
  host); `fetch_page` on `images` with the episode `Referer`.

**Acceptance tests:** `test_tapas.py` mirrors P2-1 (resolve cases incl. `/mature` → None; work from
`series-info.html` — title "Groovy, Kinda"; `link` makes no catalog call; `catalog` from `episodes.json` — first
key `"3477"`, number `"1"`, oldest first, POST-free GETs with the three headers, charged to `site`;
`test_wait_or_pay_episode_is_external_and_never_fetched` (Review Focus 1, a fixture row with
`data-is-wait-or-pay="true"`); capabilities per level; **[read]** descriptor ≥ 6 items from `episode.html`).
`test_tapas_api.py` and `test_live_tapas.py` as P2-1.

### P2-3 — Safahat / Hindawi (`sources/safahat.py`)

**Skills & references:** as P2-1, with LIB-EBOOK-006 (Safahat), API-SEC-008 (EPUB untrusted). v1:
`oneshelf.hindawi/{source,manifest}.yaml`, `recipes/*.yaml`, `tests/fixtures/{search.html,book.html}`; v1
ledger §1a (a page that renders nothing is not evidence of JavaScript — use a book id that exists).

**Step 0 (V-3):** `www.safahat.org/robots.txt` and `downloads.hindawi.org/robots.txt` (exact); one search
`/search/keyword/{q}/` with an Arabic query; one book page; a **cookie-less** GET of its `.epub` link (status,
`Content-Type`, first bytes, redirects). Record the sign-in text on the page. If the file needs a session →
O-13 answers itself ("open on Safahat"); if it answers `PK…`, the lead takes O-13 to the owner.

**Adapter:** id `safahat`, kinds `("book",)`, languages `("ar",)`, capabilities `search, work, catalog` +
`book_file` only when `defaults.SAFAHAT_BOOK_FILES_ENABLED` (False until the lead records V-3 and O-13), `book_format = "epub"`, `rating_scheme = None`.
- `search(q, page)` → `GET /search/keyword/{quote(q)}/` (page 1 only unless step 0 finds a pager) →
  `.searchResults ul.list li`: `a[href*='/books/']` → id (`/books/(\d+)/`) and title, `a[href*='/contributors/']`
  creator; cover = `https://downloads.hindawi.org/covers/304x406/{id}.jpg` **only if** step 0 confirms that
  pattern, else none until the work page gives `og:image`.
- `resolve_url`: `https://www.safahat.org/books/{id}/` (and `www.hindawi.org/books/{id}/`, which 302s to it) →
  `{id}`.
- `get_work(id)` → `/books/{id}/` → `article.book .details h2` title, `.author a` creator, `.content p`
  description, `og:image` cover (JPEG; an `.svg` cover is ignored — SVG never passes `core.imagecheck`);
  `content_type = "book"`.
- `list_units` → one `one_shot` unit (`source_key = id`): `available` when `book_file` is offered and the page
  has an `.epub` link, else `external` with `external_url` = the book page.
- `book_file(id)` → `FileRef(url="https://downloads.hindawi.org/books/{id}.epub", format="epub")` (the link as
  found on the page, host-checked); `fetch_book` downloads on `files` with `BOOK_MAX_BYTES`; a body that is not
  `PK` (HTML sign-in page, error page) → `SourceError("unavailable", "not an EPUB")`, nothing stored, no retry
  with other headers, the unit offers no book file until the next catalogue refresh.

**Acceptance tests:** `test_safahat.py`: search mapping from `search.html` (Arabic titles intact, ids, creators);
work from `book.html`; `.svg` og:image → no cover; one unit `external` without the flag, `available` with it;
`test_fetch_book_refuses_html_body` (Review Focus 4); `too_large` over `BOOK_MAX_BYTES`; resolve cases incl.
the hindawi.org form; covers charged to `covers`, files to `files`, pages to `site`. `test_safahat_api.py`:
E20 Arabic query, E22, E26; with the flag: E29 `kind = "epub"`, E32 `202 preparing` then the manifest;
`test_live_safahat.py`: robots, one search, one book page, and (only if O-13 = yes) one EPUB opened.

### P2-4 — arXiv (`sources/arxiv.py`)

**Skills & references:** as P2-1, with LIB-RESEARCH-001 (arXiv), API-PROVIDER-004 (per-provider rate limits),
PERF-CACHE-004 (single-flight). v1: `oneshelf.arxiv/{source,manifest}.yaml`, `recipes/*.yaml`,
`tests/fixtures/{search.xml,work.xml}`.

**Step 0 (V-4):** `https://export.arxiv.org/robots.txt` and `https://arxiv.org/robots.txt` (exact, with date).
`/api/query` disallowed for our token or `*` → **stop, report; O-15** (implement the reduced mode below only).
One `https://export.arxiv.org/api/query?search_query=all:transformer&start=0&max_results=20` and one PDF over
https, with timings.

**Adapter:** id `arxiv`, kinds `("paper",)`, languages `("en",)`, capabilities `search, work, catalog,
book_file` (`book_format = "pdf"`); in **reduced** mode (`defaults.ARXIV_REDUCED`, set by the lead from V-4 / O-15):
`work, catalog, book_file` only.
- Atom parsed with `defusedxml.ElementTree` (namespaces `atom`, `arxiv`, `opensearch`), body capped at
  `HTTP_MAX_JSON_BYTES`.
- `search(q, page)` → `GET https://export.arxiv.org/api/query?search_query=all:{q}&start={(page-1)*20}&max_results=20`
  (`api` class; never more than one in flight — concurrency 1) → entries: key = id after `/abs/` **without**
  the version suffix (a work = the paper; v1 kept versions as separate ids — v2 does not), title (whitespace
  collapsed), first three authors joined as creator, summary, `content_type = "paper"`,
  `source_url = https://arxiv.org/abs/{id}`; `next_page` while `start + 20 < opensearch:totalResults` and
  `page < ARXIV_MAX_PAGE`. An arXiv identifier or `arxiv.org/abs|pdf/` URL as the query → resolved directly.
- `resolve_url`: `https://arxiv.org/abs/{id}[vN]`, `/pdf/{id}[vN][.pdf]`, old-style ids (`hep-th/9901001`) → id.
- `get_work(id)` → `GET …/api/query?id_list={id}` (full mode) or `GET https://arxiv.org/abs/{id}` (reduced;
  `citation_title`, `citation_author`, `citation_abstract` meta tags) → `WorkMeta` (`reading_direction = "ltr"`).
- `list_units` → one `one_shot` unit (`source_key = id`), `available`, `published_at` from `published`.
- `book_file(id)` → `FileRef(url=f"https://arxiv.org/pdf/{id}", format="pdf")` (an `http://` link from the feed is
  rewritten to `https`, a non-arxiv.org host is refused); `fetch_book` on `site` with `PDF_MAX_BYTES`; body not
  `%PDF-` → `SourceError("unavailable", "not a PDF")`.
- Metadata is CC0; the PDF lives only in the reader cache (ToU: personal use; never served to anyone else —
  OneShelf only serves it inside the household LAN to its own profiles).

**Acceptance tests:** `test_arxiv.py`: search URL exact (https, `start`, `max_results=20`); mapping from
`search.xml` (ids without version, collapsed titles, creators, next page from totalResults); a version-suffixed
id and an `http://arxiv.org/pdf/…` link normalise to the same key and an `https` FileRef; resolve cases incl.
old-style ids; `test_api_calls_are_never_concurrent` (two threads searching → the second starts after the first
ends, fake clock shows ≥ 3 s between starts); non-PDF body refused; reduced mode: no `search` capability, work
from an `/abs/` HTML fixture. `test_arxiv_api.py`: E20, E22, E26, E29 `kind = "pages"` with
`page_source = "pdf"`, E30 `202 preparing` then pages (real stack, fixture PDF, FakePdfRenderer); a robots
fixture with `Crawl-delay: 15` on arxiv.org → two PDF downloads 15 s apart on the fake clock.
`test_live_arxiv.py`: robots, one search, one PDF first page rendered by the real renderer.

### P2-5 — Standard Ebooks (`sources/standardebooks.py`)

**Skills & references:** as P2-1, with LIB-EBOOK-002 (Standard Ebooks). v1 OPDS fixtures are **not** usable
(members-only feed now); fixtures are captured in step 0 (synthetic markup until then, marked in the ledger).

**Step 0 (V-5):** `standardebooks.org/robots.txt` (exact); one search page (`/ebooks?query=sherlock`, page 2 if a
pager exists), one ebook page, its compatible-EPUB link and what that link returns to a cookie-less GET (EPUB, or
an HTML thank-you page — then record the plain file link that page carries). If reaching the file needs a
script, a token or a cookie → `book_file` absent, units `external`, report to the lead.

**Adapter:** id `standardebooks`, kinds `("book",)`, languages `("en",)`, capabilities `search, work, catalog,
book_file`, `book_format = "epub"`.
- `search(q, page)` → `GET /ebooks?query={q}&page={p}&per-page=24` (parameters as V-5 records) → result list:
  link `/ebooks/{author}/{title}` → `source_key = "{author}/{title}"` (may contain a translator/illustrator
  segment; keep the whole path), title, author, cover `/images/covers/…/cover@2x.jpg` (`images` class);
  `next_page` when the pager has a next link.
- `resolve_url`: `https://standardebooks.org/ebooks/{a}/{t}[/{more}]` → key.
- `get_work(key)` → the ebook page → title, author, description, cover; `content_type = "book"`.
- `list_units` → one `one_shot` unit, `available` when the page has a compatible-EPUB link.
- `book_file(key)` → the compatible EPUB link from the ebook page (not the "advanced" EPUB), following one
  plain link on a thank-you page if V-5 found that form; `fetch_book` on `site`, `BOOK_MAX_BYTES`, `PK` magic.

**Acceptance tests:** search mapping and paging; multi-segment keys round-trip; cover on `images`, pages and
downloads on `site`; `test_download_answering_html_is_unavailable` (Review Focus 4); compatible EPUB chosen over
`_advanced.epub`. `test_standardebooks_api.py`: E20, E22, E26, E29 `kind = "epub"`, E32. `test_live_standardebooks.py`.

### P2-6 — Backend: track preferences, latest row, core fixes

**Owns:** §3. **Consumes:** §4.3–§4.4, phase-1 `library`, `reader`, `sources/threeasq.py`.
**Skills & references:** TDD, systematic-debugging, verification, code review. DB-CONSTR-005 (cascade per
profile), DB-MODEL-003, API-REST-006, PERF-CACHE-006 (versioned keys), FEAT-MEDIA-002 (next up),
DISC-MANGA-005 (MangaDex browse lists). No reference ID exists for scanlation-group preference.

1. **Track preferences (E44).** `library/track_prefs_repo.py`: `get(conn, profile_id, track_id) -> list[str]`,
   `put(conn, profile_id, track_id, groups: list[str]) -> None` (upsert; empty list deletes the row); every
   statement filters by `profile_id`. `library/track_prefs.py`: `groups_for_track(units) -> list[str]` (distinct,
   most units first, ties by first appearance), validation per §4.3. Route in `api/works.py` (where
   `/api/tracks/...` lives), filter applied like E26.
2. **Navigation honours preferences.** `reader/navigation.neighbours(units, current_id, preferred: Sequence[str]
   = ())`: among duplicate uploads of the next/previous chapter (equal non-null `number`, as today), pick the
   first preferred group present, then the current unit's group (phase-1 rule), then the first in source order.
   `reader/service.py` reads the profile's preferences for the track once per E29 (read only; no write).
3. **LATER 3:** only E30/E32 call `fetcher.opened()`; E29 warms without dropping the current unit's queue.
4. **Latest (E43).** `sources/threeasq.py`: `latest(page)` → `GET /manga/page/{p}/?m_orderby=latest` (page 1
   `/manga/?m_orderby=latest`; robots V-6) → listings from `latest.html`'s cards (same mapping as search);
   capability `latest` added to 3asq's info. `library/latest.py`: `LatestService.latest(conn, profile_id,
   source_id, page)` with the search cache, filter/O-8, cover registration at INTERACTIVE for the first 6 and
   PREFETCH for the rest (**LATER 9**); route in `api/sources.py`.
5. **Access changes.** E19 with a changed `access`: `catalog_write.mark_source_stale(conn, source_id)` sets
   `catalog_fetched_at = NULL` on that source's tracks (one owner action = one commit); caches cleared.
6. **LATER 2:** `RobotsGate._load` follows up to `HTTP_MAX_REDIRECTS` redirects, each hop through the egress
   policy; a cross-origin hop applies the *target* file to the target origin only, the original origin is
   treated as 404 (allow-all per RFC 9309 §2.3.1.2 only when the redirect stays on the same origin; otherwise
   disallow-all, the stricter reading) — test both.
7. **Hidden sources (O-8, E45).** `GET/PUT /profiles/{id}/hidden-sources` (owner) and the filtering described in
   §4.3; `test_hidden_sources_api.py`: a hidden source is absent from E18, E20/E43 → 404, its works vanish from the
   shelf and come back when unhidden; another profile is unaffected; a member cannot PUT (403); unknown id → 422.
8. **LATER 10:** `CatalogService.close()` stops its threads; called in the lifespan shutdown (`app.py`, one line).

**Acceptance tests:** `test_track_prefs.py` (validation, ordering, dedupe); `test_track_prefs_api.py` (GET
default `[]` with groups from fake-manga — "Group A", "Group B"; PUT round-trip; another profile sees `[]`; a
track outside the filter → 404; six groups → 422); `test_navigation_prefs.py`
(`test_preferred_group_chosen_among_duplicates`, `test_preferred_group_missing_falls_back_without_skipping` —
Review Focus 5, `test_no_preferences_keeps_phase1_behaviour`); `test_open_semantics.py` (E29 for unit B leaves
unit A's queued AHEAD jobs in place; E30 for B drops them); `test_threeasq_latest.py` (URLs, mapping from
`latest.html`, `site` class, INTERACTIVE); `test_latest_api.py` (E43 first call hits the adapter once, second is
served from cache with the adapter offline in ≤ 50 ms; unknown capability → 409); `test_access_change.py`
(`test_access_change_marks_tracks_stale_and_units_follow` — Review Focus 3, with the fake adapter's access
levels: units flip `available` → `external` on the next E26, E31 → `UNIT_NOT_READABLE`, zero adapter page calls);
`test_robots_redirects.py` (same-origin redirect followed; cross-origin → disallow-all; > 5 hops → disallow-all;
an off-allowlist hop never fetched).

### P2-7 — Frontend: preferred group, Home latest row, sources UI, polish

**Owns:** §3. **Consumes:** §4.3, §4.5; phase-1 components only (DESIGN.md §13). **Read `docs/DESIGN.md` in full
first.** **Skills & references:** TDD, systematic-debugging, verification, code review; UX-MEDIA-003 (a
horizontal row: never the only way to reach content), UX-ERROR-002, LIB-UX-001 (rows on Home), DISC-MANGA-005; DESIGN.md §2/§14 anti-slop review.

1. **Work screen:** when a track's units carry ≥ 2 groups, a "المجموعة المفضلة / Preferred group" control
   (existing select/segmented component) bound to E44; the chapter list shows one row per chapter number (the
   preferred upload, other uploads behind a per-row "N more uploads" disclosure) with an "all uploads" toggle;
   Start/Continue picks the preferred upload. Group names render with `dir="auto"`.
2. **Home row** per enabled source with `latest` in its capabilities and `status = ok` ("جديد على العاشق" / "New on
   3asq"): first `LATEST_ROW_LIMIT` items of E43 page 1 as cover tiles (the shelf tile component), skeleton on
   first load, `ErrorState` with retry, hidden when empty; tapping resolves (E22) and opens the work.
3. **Search:** a query that is an `https` URL goes to every enabled source with `work` (not only those with
   `search`); sources without `search` show no section for text queries and one line in the source list:
   "لا يتيح هذا المصدر البحث؛ الصق رابط العمل" / "This source has no search — paste a link to a work".
4. **Settings → Sources (owner):** for a source with `access_levels`, a three-option control (link / catalogue /
   read in OneShelf) with one sentence each, saved via E19; members see the level read-only.
5. **LATER 4:** clear the work-page warm-up set wherever `queryClient.clear()` runs (profile switch).
   **LATER 12:** shelf tile titles in body size with a 2-line clamp; EPUB text size shown as a percentage.
6. **Hidden sources (O-8):** owner-only control per profile in Settings → Profiles (multi-select of sources,
   saved via E45, key `keys.hiddenSources`); test "owner hides a source for a profile and E45 is called".
7. Strings in `home/work/search/settings/reader.ts` (en + ar). Screenshots per DESIGN.md §14 (390×844 and
   1440×900, Arabic/light and English/dark) of Home with the row, the work screen with duplicates, the sources
   settings, under `docs/design-review/phase-2/`.

**Acceptance tests (Vitest + Testing Library):** `WorkScreen.test.tsx` — "a track with two groups offers a
preferred-group choice and PUTs E44", "the list shows one row per chapter with the preferred upload", "Start
opens the preferred upload"; `HomeScreen.test.tsx` — "shows a New on 3asq row from E43", "hides the row when the
source is unavailable or the list is empty", "error state retries"; `SearchScreen.test.tsx` — "a pasted URL is
sent to sources without search", "a text query skips sources without search"; `SourcesSettings.test.tsx` —
"owner changes WEBTOON access and E19 is called with settings.access", "a member sees the level read-only";
`prefetch.test.tsx` — "warm-up set is cleared on profile switch". `npm run lint && npm run typecheck && npm test &&
npm run build` green; design review signed off by the lead.

### P2-8 — Integration, live checks, bench, ledgers (after P2-0…P2-7 merge)

1. Rebase, run every command set; fix seams (each named in the PR).
2. `tests/integration/test_phase2_speed.py`: S-2 and S-6 over the WEBTOON adapter at access `read` (fixtures,
   adapter offline after warming), S-3 over a Safahat fixture EPUB, S-7 over an arXiv-shaped text PDF fixture —
   same methods as phase-1 `test_reader_speed.py`.
3. `bench_open.py --source webtoon|tapas|safahat|arxiv|standardebooks` (book sources record download time and
   first-spine/first-page overhead separately; comic sources only at `read`). Run on the home server; medians
   and p95 into each ledger §7; S-9 search timings likewise.
4. Run every `tests/live/test_live_<source>.py` on the home server (`ONESHELF_LIVE=1`); ledgers §2/§5 filled from
   the results; `docs/source-ledger.md` index verdicts and dates final.
5. README "Sources" section: the nine sources, what each can do at its recorded access level, and why
   (robots/terms), in Arabic and English.
6. ROADMAP phase-2 exit: each source has offline fixture tests, a live test, a ledger, declared budgets and its
   speed numbers (or the ledger says why not); all nine v1 sources present or owner-approved as reduced.

---

## 7. Phase-1 review LATER items (`docs/reviews/phase-1.md` §4)

| # | Item | Phase 2 |
|---|---|---|
| 1 | Robots fetch per MangaDex@Home node before page 0 | **Remaining** — measure first with `bench_open.py` on the home server (phase-1 P6 numbers not recorded yet); if significant, warm the node's robots at the at-home answer's ticket (one-line change in `mangadex.py`, lead-assigned then) |
| 2 | Robots redirects treated as failure | **P2-6** item 6 |
| 3 | E29 counts as opening a unit | **P2-6** item 3 |
| 4 | Warm-up set survives a profile switch | **P2-7** item 5 |
| 5 | `hidden_by_filter` ≈ 0 for MangaDex keyword search | **P2-0** documents it in ARCHITECTURE §4.5: the note is shown for URL lookups (and any source whose filter is re-checked locally) |
| 6–8 | Tailscale README, SPA headers, egress ports | **Done** in phase-1 P6 (2439f77) |
| 9 | 3asq covers at INTERACTIVE drain `uploads` | **P2-6** item 4 (latest row) — search covers keep INTERACTIVE for the first 6, PREFETCH for the rest |
| 10 | `CatalogService` threads not stopped | **P2-6** item 7 |
| 11 | Content-filter change and `unit_memo` | **P2-0** documents it (allowed by §4.5; raw URLs not re-checked) |
| 12 | Design polish (shelf titles, EPUB text size) | **P2-7** item 5 |

Phase-1 verification items still open and **not** owned by phase 2: O-4/O-5 (MangaDex limits, robots), O-6
(Gutenberg policy wording), O-9/O-10 (3asq and Noor Book robots, Noor Book PDF path), O-7 (owner). P2-8 runs
their live checklists in the same home-server session as V-1…V-6 if they are still open.

## 8. Exit criteria (ROADMAP phase 2)

1. Each of WEBTOON, Tapas, Safahat, arXiv, Standard Ebooks: ledger complete (robots per path with the exact
   file, terms quote, budgets, capabilities verified live, fixture provenance, bench numbers), offline fixture
   tests, an opt-in live test, host classes in `defaults.py`.
2. O-11…O-15 (and O-8) answered by the owner and recorded; each source runs at the recorded level; anything
   absent says why in the UI (no search, open on the source).
3. MangaDex: a profile picks a preferred group per track; the list, Start and next/previous follow it; another
   profile is unaffected.
4. Home shows "New on 3asq" when the source is reachable and robots allows the path (V-6).
5. Speed: S-1b (if `read`), S-8, S-9 recorded on the home server; S-2/S-3/S-6/S-7 local tests green for the new
   kinds; no new database write on a read path.
6. Frontend design review (DESIGN.md §14) signed off; all command sets green on `phase-2`.
