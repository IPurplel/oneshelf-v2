# Safahat (صفحات, Hindawi Foundation) ledger

Status: **adapter implemented offline (P2-3, 2026-12-19); home-server checks V-3 pending.** Robots, FAQ and one book page read from the
cloud with WebFetch (summaries and short quotes). P2-3 step 0 (V-3) re-fetches on the home server.
Owner decision **O-13** (book file) depends on V-3.

## 1. Identity and hosts
- Source id `safahat` (v1 id `oneshelf.hindawi`), module `backend/oneshelf/sources/safahat.py`, homepage
  `https://www.safahat.org/`. Operator: Hindawi Foundation (a UK charity). `www.hindawi.org` redirects to
  `www.safahat.org` (`/robots.txt` answered `302 Found` → safahat, 2026-12-19; v1 recorded the same move).
  Unrated source (O-8). Content type `book`, language `ar`.
- Hosts (`defaults.SAFAHAT_HOSTS`): `www.safahat.org` (search, book pages), `downloads.hindawi.org` (covers
  under `/covers/`, book files under `/books/`).

| class | matches | budget |
|---|---|---|
| `site` | `www.safahat.org` | 0.5 req/s, burst 2, concurrency 2 (v1: 30/min) |
| `covers` | `downloads.hindawi.org` path `/covers/` | 2 req/s, burst 4, concurrency 2 |
| `files` | `downloads.hindawi.org` path `/books/` | 1 req / 5 s, burst 1, concurrency 1 |
| `files-other` | `downloads.hindawi.org` outside `/covers/` and `/books/` (robots.txt, redirects) | 1 req / 5 s, burst 1, concurrency 1 |

## 2. robots.txt per path
`https://www.safahat.org/robots.txt` (WebFetch, 2026-12-19): two `User-agent: *` groups — `Allow: /`, and
`Allow: /`, `Disallow: /kalimat/`, `/safahat/`, `/akhbar/`, `/blogs/`, `/news/`, `/press/`; a Cloudflare block
fully disallowing AI-training crawlers (GPTBot, ClaudeBot, CCBot, Google-Extended, Bytespider, …);
`Content-Signal: search=yes,ai-train=no,use=reference`; `Sitemap:https://www.safahat.org/sitemap.xml`; no
Crawl-delay. OneShelf is a personal reader, not a training crawler; it matches `*`.
`https://downloads.hindawi.org/robots.txt`: **not fetched** (client error from the cloud).

| path pattern we request | capability | verdict |
|---|---|---|
| `/search/keyword/{q}/` | search | allowed (cloud) |
| `/books/{id}/` | work, catalog | allowed (cloud) |
| `downloads.hindawi.org/covers/304x406/{id}.jpg` | covers | not verified |
| `downloads.hindawi.org/books/{id}.epub` | book_file | not verified |

## 3. Limits and budgets
No published rate limit. v1 used 30/min, concurrency 1. One book = one page request + one file download.

## 4. Required headers
`Accept: text/html` for pages; nothing else. Never a browser UA, `Cookie`, `Sec-*`.

## 5. Terms, licence, and the sign-in prompt (O-13)
- FAQ `https://www.safahat.org/faqs/` (WebFetch 2026-12-19): "مصرحٌ لكم بشكلٍ قانوني تحميلُ جميع كتب المؤسسة
  مجانًا" (you are legally permitted to download all the foundation's books for free); printing for personal
  reading only; selling or republishing books whose rights Hindawi holds is prohibited; public-domain
  translations are CC BY 4.0. Nothing about apps or automated tools.
- Book page `https://www.safahat.org/books/13808161/` (WebFetch 2026-12-19): plain links
  `https://downloads.hindawi.org/books/13808161.epub`, `.pdf`, `.kfx`; og:image
  `https://downloads.hindawi.org/covers/304x406/13808161.jpg` (JPEG; an SVG cover is also listed and is never
  used — SVG fails `core.imagecheck`). **New since v1:** the page says "قم بتسجيل الدخول ليبدأ التحميل" (sign in
  to start the download). v1's fixture (2026-09) had no such text.
- Decision rule (plan §2 O-13): OneShelf never signs in. If a cookie-less GET of the `.epub` link returns the
  EPUB (`PK` magic), the owner decides whether to read it in OneShelf (recommended yes, on the FAQ's terms);
  otherwise the unit is `external` ("open on Safahat"). OneShelf uses EPUB only (PDF and KFX ignored).
- The `https://v2.hindawi.org/en/terms` page describes Hindawi's organisational services (Booktime etc.), not
  Safahat's public library; not applied here.

## 6. Capabilities verified
Nothing in v2 yet. v1 (2026-09-20, live): five search results with authors, work (title, author, synopsis,
cover), both EPUB and PDF links, a 2.3 MB EPUB opened.

## 6a. Fixture provenance
`backend/tests/fixtures/sources/safahat/`:
- `search.html`, `book.html`: copied unchanged from `OneShelf-Adapters/adapters/official/oneshelf.hindawi/tests/fixtures/`
  (v1, recorded 2026-09 from safahat.org, book 24716913). Markup is the post-move `safahat.org` markup (v1 already
  followed the hindawi.org to safahat.org redirect).
- `book-signin.html`: **synthesized** 2026-12-19 from `book.html`: adds the sign-in text quoted in section 5
  (`قم بتسجيل الدخول ليبدأ التحميل`) and a `.kfx` link. It is not a recording; the cloud proxy blocks the source
  hosts. Re-record a real current page on the home server (V-3) and replace it.
- `robots.txt`: **reconstructed** from the WebFetch summary in section 2, not a byte copy. Re-record (V-3).
- The EPUB used in tests is generated (`tests/fixtures/epub/build.py`), never downloaded.

## 6b. As built (P2-3)
- Search: `GET /search/keyword/{quote(q, safe="")}/`, page 1 only (no pager known; a later page returns empty with
  no request). Item id from `/books/(\d+)/`, creators = every `/contributors/` link joined with "، ". Search cover =
  `https://downloads.hindawi.org/covers/304x406/{id}.jpg`, the pattern seen in og:image (section 5); the file itself
  is unverified until V-3.
- Work: `article.book .details h2`, `.author a`, `.content p` paragraphs, `og:image` (host `downloads.hindawi.org`,
  raster only; an `.svg` cover is dropped).
- Unit: one `one_shot`, key = book id. `available` only when `SAFAHAT_BOOK_FILES_ENABLED` and the page links
  `https://downloads.hindawi.org/books/{id}.epub`; otherwise `external` (the book page).
- `fetch_book`: governed GET on class `files`, body must start `PK`, else `unavailable "not an EPUB"`, file removed,
  no retry; the unit offers no file until the next catalogue refresh. No cookie, no sign-in, no other headers.

## 6c. Home-server checklist (V-3, run before flipping `SAFAHAT_BOOK_FILES_ENABLED`)
1. `curl -sI -A "OneShelf/..." https://downloads.hindawi.org/robots.txt` and the safahat.org one: record exact
   text and date here (replace the reconstructed `robots.txt` fixture). `/covers/` and `/books/` must be allowed.
2. `ONESHELF_LIVE=1 uv run pytest -m live tests/live/test_live_safahat.py -s` (robots verdicts, one search, one
   work, the unit). Check the search URL form still serves results and whether a pager exists (look for
   `rel=next` or `?page=`; if so, extend `search`).
3. Cookie-less GET of one `.epub` link: status, `Content-Type`, redirects, first bytes. Then
   `ONESHELF_SAFAHAT_EPUB=1` on the same test file. `PK` = O-13 goes to the owner; anything else = leave the flag
   False (units stay "open on Safahat").
4. Confirm `covers/304x406/{id}.jpg` returns a JPEG for a search result id (else drop the search cover).
5. Save a current book page as `book-signin.html` and re-run `pytest tests/unit/sources/test_safahat.py`.

## 7. Live bench numbers
Offline (MockTransport, fake clock, real governed stack; the network is free, so these are OUR overhead), `tests/integration/test_phase2_speed.py`, run with `-s`, 2026-12-19, 20 runs, p95:
- S-8 local half (download free): ~20-30 ms cold E29+E32+E33(0); S-3 RAM E32+E33 p95 ~6-8 ms (targets: download + 1 s; RAM <= 150 ms). One EPUB download per open, none on a repeat.

Home server (live): **not run yet** (the cloud environment cannot reach the host). Run the commands in `docs/source-ledger.md` "Phase-2 home-server session" and paste median/p95 here.
Command: `scripts/bench_open.py --source safahat` records download (from the 202 progress of E32), parse and first spine item separately;
the verdict is overhead after the download <= 1 s per run. Then `--cached` (S-3) and `--cached --cold-ram` (S-6). S-9:
`--search-timing --search-query ...` (median cold <= 3 s). Only meaningful after V-3 flips `SAFAHAT_BOOK_FILES_ENABLED`; before that the book is "open on Safahat" and nothing is timed.

## 8. Open items
- **O-13** (owner, after V-3). **O-8** (owner).
- **V-3** (P2-3 step 0): `downloads.hindawi.org/robots.txt`; cookie-less GET of one `.epub`; search URL form and
  pager; the cover URL pattern.

## 9. Downloads (phase 3)

Allowed (O-16) only when the book files are enabled (`SAFAHAT_BOOK_FILES_ENABLED`, V-3); otherwise there is nothing readable to download. Policy lives in `settings/defaults.py` (`SOURCE_DOWNLOADS_DEFAULT`, `DOWNLOADS_NEVER`), decided 2026-12-19, provisional.

## Live check 2026-12-22
From the home server, www.safahat.org answers OneShelf's requests with a Cloudflare challenge (403,
`cf-mitigated: challenge`). Not worked around (P-10): the source reports unavailable.
