# Standard Ebooks ledger

Status: **implemented (P2-5, 2026-12-19) against SYNTHETIC fixtures; V-5 live verification pending on the home server.** Robots and policy pages read from the cloud with
WebFetch (robots from its stored copy of 2026-12-19). P2-5 step 0 (V-5) re-fetches on the home server and
captures the HTML fixtures. Owner decision **O-14** (website, no credential) is decided.

## 1. Identity and hosts
- Source id `standardebooks`, module `backend/oneshelf/sources/standardebooks.py`, homepage
  `https://standardebooks.org/`. Operator: Standard Ebooks L3C (volunteer project). Unrated. Content type
  `book`, language `en`. Editions are CC0 public domain.
- Host (`defaults.STANDARDEBOOKS_HOSTS`): `standardebooks.org` only.

| class | matches | budget |
|---|---|---|
| `site` | `standardebooks.org` except `/images/` | 0.5 req/s, burst 2, concurrency 2 |
| `images` | path `/images/` (covers) | 2 req/s, burst 4, concurrency 2 |

## 2. robots.txt per path
`https://standardebooks.org/robots.txt` (WebFetch stored copy 2026-12-19): `User-agent: *` disallows only
`/honeypot` (commented as a trap for badly-behaved bots). A second group for SEO crawlers and some AI user
agents (SemrushBot, AhrefsBot, chatgpt-user, claude-user, claude-web, Perplexity-User, …) disallows
`/ebooks/*/downloads/*` and `/ebooks/*/text*`. Sitemap `https://standardebooks.org/sitemap`. No Crawl-delay.
OneShelf matches `*`.

| path pattern we request | capability | verdict (cloud) |
|---|---|---|
| `/ebooks?query={q}&page={p}&per-page=24` | search | allowed |
| `/ebooks?sort=newest&page={p}&per-page=24` | latest | allowed |
| `/ebooks/{author}/{title}` | work, catalog | allowed |
| `/ebooks/{author}/{title}/downloads/{file}.epub` | book_file | allowed for `*` (disallowed only for the SEO/AI group) |
| `/images/covers/…/cover@2x.jpg` | covers | allowed |
| `/feeds/opds…`, `/feeds/atom…` (except new releases) | — | not used: members-only (§5) |

## 3. Limits and budgets
No published rate limit for the website. One search = one page request; one book = one ebook page + one EPUB.

## 4. Required headers
`Accept: text/html` for pages, `application/epub+zip` for the file. Never a browser UA or `Cookie`.

## 5. Feed policy and terms (O-14)
- `https://standardebooks.org/feeds`: only the **New Releases** Atom/RSS feeds are free for everyone; the OPDS
  feed and the full Atom/RSS feeds need Patrons Circle membership (or producer / corporate-sponsor access);
  patrons sign in with their email and an empty password.
- `https://standardebooks.org/bulk-downloads`: "Access to our bulk downloads is a benefit of Patrons circle
  membership."
- Content produced by Standard Ebooks is CC0 (public-domain dedication). No statement about automated use of
  the website was found; the robots file singles out SEO/AI agents for the download paths, which leaves ordinary
  agents allowed.
- v1 searched `/feeds/opds/all?query=` (open then); that path is now members-only, so v2 uses the public website
  the way a visitor's browser does, one request per user action, and stores no credential (recommended answer
  to O-14). The free New Releases feed could feed a later "new on Standard Ebooks" row (phase 6 Discover).

## 6. Capabilities verified
Implemented in `sources/standardebooks.py` (P2-5): `search`, `work`, `catalog`, `book_file`, `latest` (2026-12-23);
page images raise `capability`. Nothing here is live-verified yet (the cloud proxy blocks the host).
- `search(q, page)`: `GET /ebooks?query={q}&page={p}&per-page=24` (`site` class, INTERACTIVE). Cards are
  `ol.ebooks-list > li`; the book link is the first `a` whose path is `/ebooks/{a}/{t}[/{translator}]` (1 to 3
  segments below `/ebooks/`, reserved words `downloads`, `text`, `feeds` rejected, so author pages and file links
  are skipped); title `p:not(.author) [property=schema:name]`; author `p.author [property=schema:name]`; cover the
  card `img` on `/images/` (`images` class). `next_page` only from `a[rel=next]` whose `page` parameter is p+1.
- `latest(page)`: `GET /ebooks?sort=newest&page={p}&per-page=24` (`site` class, INTERACTIVE unless a ticket is
  given), the same card parser and `rel=next` rule as search, pages 1..`LATEST_MAX_PAGE`. 24 per page (the site
  offers 12/24/48), not `LATEST_ROW_LIMIT`. The `sort=newest` parameter is not live-verified.
- `get_work`: `h1`, `p.author`, `#description p` (joined), cover `[property=schema:image]` or `og:image`.
- `list_units`: one `one_shot` unit, `available` when the page has the compatible-EPUB link, else `external`.
- `book_file`: link under `/ebooks/{key}/downloads/` ending `.epub`, not `_advanced.epub`, not `.kepub.epub`, text
  "compatible" preferred. `fetch_book`: GET on `site`, `BOOK_MAX_BYTES`, `PK\x03\x04` magic; an HTML body
  (thank-you page) is `unavailable` and the file is removed. The adapter does not follow a thank-you page's link
  (form unknown, see V-5 below).

## 6a. Fixture provenance
`tests/fixtures/sources/standardebooks/`: `robots.txt`, `search.html`, `search-page2.html`, `search-empty.html`,
`ebook.html`, `ebook-no-epub.html`, `latest.html` (2026-12-23) are **SYNTHETIC** (hand-built from the markup described in section 6 and the
cloud WebFetch notes; each file says so in a leading comment). They are not captures. V-5 replaces them.

## 6b. Home-server checklist (V-5)
1. Fetch `https://standardebooks.org/robots.txt`; save as `robots.txt` and confirm `*` still allows `/ebooks`.
2. Save `/ebooks?query=sherlock&page=1&per-page=24` and `page=2` (check the paging parameter names, that
   `rel="next"` exists, the card markup, the cover path).
3. Save one ebook page; confirm `h1`, `p.author`, `#description`, the "Compatible epub" link text and path, and the
   absence/presence of `_advanced.epub`.
4. Cookie-less `GET` of the compatible-EPUB link (with our UA): is the body `PK\x03\x04`, or an HTML thank-you
   page? If HTML: record the plain link it carries and extend `book_file`; if a script/token/cookie is needed,
   `book_file` is absent and units are `external` (report to the lead).
5. Run `ONESHELF_LIVE=1 uv run pytest -m live tests/live/test_live_standardebooks.py -s`; copy the S-8/S-9 numbers
   to section 7; replace the synthetic fixtures with the captures and re-run the unit suite.

## 7. Live bench numbers
Offline (MockTransport, fake clock, real governed stack; the network is free, so these are OUR overhead), `tests/integration/test_phase2_speed.py`, run with `-s`, 2026-12-19, 20 runs, p95:
- S-8 local half (download free): ~20-45 ms cold E29+E32+E33(0); S-3 RAM E32+E33 p95 ~7-9 ms (targets: download + 1 s; RAM <= 150 ms). One EPUB download per open, none on a repeat.

Home server (live): **not run yet** (the cloud environment cannot reach the host). Run the commands in `docs/source-ledger.md` "Phase-2 home-server session" and paste median/p95 here.
Command: `scripts/bench_open.py --source standardebooks` records download (from the 202 progress of E32), parse and first spine item separately;
the verdict is overhead after the download <= 1 s per run. Then `--cached` (S-3) and `--cached --cold-ram` (S-6). S-9:
`--search-timing --search-query ...` (median cold <= 3 s).

## 8. Open items
- **V-5** (P2-5 step 0): search paging parameters, the compatible-EPUB link and what a cookie-less GET of it
  returns; if a script, token or cookie is needed, `book_file` is absent and units are external.

## 9. Downloads (phase 3)

Allowed (O-16). EPUBs are public domain and are stored as the original file, fetched at BACKGROUND priority within the existing budget. Policy lives in `settings/defaults.py` (`SOURCE_DOWNLOADS_DEFAULT`, `DOWNLOADS_NEVER`), decided 2026-12-19, provisional.

## Live check 2026-12-22
The `.epub` download URL answers 200 application/xhtml+xml "Your Download Has Started!" with a meta refresh to
`?download-token=...`; the adapter's book download fails ("not an EPUB"). Open item: find the route Standard
Ebooks intends for automated clients before following a token.
Standard Ebooks' feeds page (2026-12-22): OPDS/full feeds for ereading apps are a Patrons Circle benefit; only
the New Releases feed is open. So the token page is not followed automatically. Owner options: Patrons Circle
feed access, or Standard Ebooks as search + "open on site" only.

## Book files from GitHub (2026-12-23)
The site's `.epub` link serves a donation page to anonymous clients unless a feed account, cookie or
download token is used (`standardebooks/web` `www/ebooks/download.php`), so OneShelf does not follow it.
Books come from the CC0 source repository Standard Ebooks publishes for each title:
`https://codeload.github.com/standardebooks/<url path with / as _>/zip/refs/heads/master` (class `source`,
0.2 req/s, one request per open, then cached). codeload.github.com has no robots.txt (404, checked 2026-12-23);
the github.com `/archive/` and `/zipball/` rules are for github.com itself. The archive's `src/` folder is the
unpacked EPUB (`mimetype`, `META-INF/container.xml`, `epub/content.opf`); it is repacked with `mimetype`
first and stored, bounded by entry count and `BOOK_MAX_BYTES`. Live check (one title): 3.5 MB, 2.9 s.
Not yet checked: every title's repository uses the `master` branch.
