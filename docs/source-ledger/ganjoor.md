# Ganjoor ledger

## 1. Identity and hosts
- Source id `ganjoor`, https://ganjoor.net/, classical Persian poetry and some prose.
- One host requested: `api.ganjoor.net` (host class `api`). `ganjoor.net` appears only as the link to a work's page
  and as a pasted URL the adapter reads locally.

## 2. robots.txt per path
`https://api.ganjoor.net/robots.txt`, read 2026-12-23 with curl (HTTP 200, `text/plain`, whole file):

    User-agent: *
    Disallow: /User/
    Disallow: /Admin/
    Disallow: /login
    Disallow: /SignUp
    Disallow: /ResetPassword

    Sitemap: https://ganjoor.net/sitemap.xml

| Path we request | Verdict | Capability |
|---|---|---|
| `/api/ganjoor/poets`, `/api/ganjoor/book-catalog` | allowed | search |
| `/api/ganjoor/cat/{id}?poems=false` | allowed | work, catalog |
| `/api/ganjoor/cat/{id}?poems=true&mainSections=true` | allowed | book_file |
| `/api/ganjoor/poem/{id}?…` (every optional part switched off) | allowed | book_file (prose) |
| `/api/ganjoor/poet/image/{slug}.gif` | allowed | covers |

No Crawl-delay. The login, `/api/users/…`, export (`/api/ganjoor/sqlite/export/…`, needs an account) and search
endpoints are never requested.

## 3. Limits, licence and terms
- One book open by a reader (anything more urgent than a background job) makes at most
  `GANJOOR_OPEN_MAX_REQUESTS` (40) requests, categories and poems together, and answers `too_large` beyond that.
  Single books still open; a poet's whole collection, or a long prose book, may be too large to open this way.
  A background download keeps the larger `GANJOOR_BOOK_*` caps.
- No published rate limit found. Budget: `api` 0.5 req/s, burst 2, concurrency 1. The two lists are read at most
  once per 24 h (`GANJOOR_LIST_TTL_S`); after a failed refresh the old lists are kept for 10 minutes.
- Licence, `github.com/ganjoor/ganjoor-data` README, read 2026-12-23: "Except where otherwise noted, the Ganjoor
  dataset is licensed under the [Creative Commons Attribution-NonCommercial-ShareAlike 4.0 International License
  (CC BY-NC-SA 4.0)]" and "please credit [Ganjoor (گنجور)](https://ganjoor.net/) and include a link to this
  repository". "It does not restrict the use of underlying public-domain literary works or supersede the licenses
  of third-party materials." Use here is one household, non-commercial. Each EPUB names Ganjoor, the licence, the
  work's page and the repository link.
- The API's Swagger document names `https://ganjoor.net/contact` as its terms of service. That page is on a host
  not requested from the build machine: not read (open item).

## 4. Required headers
- Honest OneShelf User-Agent and `Accept` only. No Referer, Cookie or key. No login.

## 5. Capabilities verified (2026-12-23, curl)
- search: `/poets` (248 poets, 118 KB), `/book-catalog` (204 books, 28 KB). Poets' root categories are not in the
  book catalogue, so both lists are searched. Poem full-text search is not used (an empty `term` answers 500).
- work / catalog: `cat/9` (Hafez).
- book_file: `cat/24` (495 ghazals, 1.8 MB, one request), `cat/25`, `cat/1665` (Golestan), `cat/1666`, `cat/2112`,
  `poem/41293`–`41295`.
- **Prose is not in the listing.** `mainSections` holds only verse sections: the Golestan preface has prose
  paragraphs (`div.n`) that only `/poem/{id}` returns. The adapter reads a category's poems one by one when any
  excerpt does not start the listed verse text (or a poem has no section), and any poem with several sections.
  Checked: 0 of 495 ghazals and 0 of 34 fragments need it; all 41 poems of Golestan chapter 1 do. Residual risk:
  a category where every poem opens with verse and has one section but holds later prose would lose that prose.
- Cost: a verse book is one request per category; Golestan is roughly one request per story (minutes at this
  budget). Caps: 200 categories, 800 single poems, 20M characters, else `too_large` (a poet's whole collection can
  pass them; the single books still open).
- covers: `poet/image/hafez.gif` (3.5 KB, `image/gif`).

## 6. Fixture provenance (`backend/tests/fixtures/sources/ganjoor/`, all api.ganjoor.net, 2026-12-23)
- `poets.json` (4 of 248 poets), `book-catalog.json` (5 of 204 books): recorded, unused fields removed.
- `cat-9.json` (2 children kept), `cat-24.json` (3 poems), `cat-25.json` (2), `cat-1665.json` (1 child),
  `cat-1666.json` (2 poems): recorded, then trimmed of unused fields and of metre and related records; the poet
  description is cut to 300 characters.
- `poem-41293.json` (first blocks of `htmlText` only), `poem-41294.json`, `poem-41295.json`: recorded, trimmed to
  id, title, URL and `htmlText`.
- `hafez.gif`: the poet image as served.

## 7. Live bench numbers
- Not measured. The live test was tried on the build machine 2026-12-23 and stopped at the egress policy's DNS lookup, before any request.

## 8. Open items
- Read https://ganjoor.net/contact for terms.
- Run `tests/live/test_live_ganjoor.py` on the home server (robots gate, EPUB and cover download).
