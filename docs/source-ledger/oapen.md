# OAPEN Library ledger

Status: **implemented (P2d-2, 2026-12-22); fixtures recorded 2026-12-22 with the Firecrawl scrape tool** (the cloud
sandbox proxy refuses `library.oapen.org`). Live verification on the home server pending
(`tests/live/test_live_oapen.py`).

## 1. Identity and hosts
- Source id `oapen`, package `backend/oneshelf/sources/oapen/`, homepage `https://library.oapen.org/`. Operator: the
  OAPEN Foundation. Open-access scholarly books, licence per book; multilingual (mostly English and German, little
  Arabic). Unrated; content type `book`; reading direction from the book's language.
- Host: `library.oapen.org` only, one class `site` (0.1 req/s, burst 1, concurrency 1).

## 2. robots.txt (read 2026-12-22 with Firecrawl, live fetch; HTTP 200 `text/plain`)
`User-agent: *` disallows `/discover`, `/search-filter`, `/handle/*/*/discover`, `/handle/*/*/search-filter`,
`/mapping`, `/browse`, `/handle/20.500.12657/*/browse`, `/statistics`, `/contact`, `/feedback`, `/forgot`, `/login`,
`/register`; `Crawl-delay: 10`. No group names `OneShelf`. Fixture `robots.txt` is that group.

| path we request | capability | verdict |
|---|---|---|
| `/oai/request?verb=ListRecords...` | search, work, catalogue (harvest) | allowed |
| `/bitstream/20.500.12657/{id}/{n}/{name}.pdf` | book_file | allowed |
| `/bitstream/handle/20.500.12657/{id}/{name}.pdf?sequence=n` | book_file (redirect target) | allowed |

## 3. Terms, limits and budgets
- `https://oapen.org/librarians/metadata` (read 2026-12-22): "OAPEN enables libraries and aggregators to use the
  metadata of all available titles in the OAPEN Library for free.", "All metadata feeds are available under a CC0
  1.0 license.", and it gives `https://library.oapen.org/oai/` as "The base URL for OAI-PMH harvesting". A full
  terms-of-use page was not found.
- **Rate limit, observed 2026-12-22** on a bitstream URL from a shared cloud proxy address (HTTP 429): "We've
  detected an unusually high rate of requests from your IP address, and access has been temporarily limited for 30
  seconds. Please reduce your usage or sign in here: /password-login . Continued violations may result in a 24 hours
  restriction or permanent ban. Daily request limit is 1000." We never sign in.
- Kept by: one request per 10 s (Crawl-delay), one per-day count of our requests in
  `{sources_dir}/oapen_requests.json` (survives restarts), at least 60 s wait after a failed harvest request, and
  the shared 429/`Retry-After` cool-down. The harvest charges 1 per page (cap `OAPEN_DAILY_HARVEST_REQUESTS` = 700),
  a cover 2 (cap `OAPEN_DAILY_COVER_FETCHES` = 50 covers); both stop `OAPEN_DAILY_READING_RESERVE` = 200 short of
  `OAPEN_DAILY_REQUEST_LIMIT` = 1000. Opening a book charges 2 and is never refused by the count.
- Consequences: a cold book open can wait up to 10 s for its slot and 10 s more for the redirect hop before the
  download starts; while a book downloads the harvest waits.
- The REST API answered **403 "You address is not allowed to access this API"** during research: never used.

## 4. Required headers
The honest User-Agent from the shared client; `Accept` defaults. No cookies, no sign-in (P-10).

## 5. Capabilities verified (against the fixtures)
- Harvest: `ListRecords&metadataPrefix=xoai&set=com_20.500.12657_5` (Books; `completeListSize` 51752 on
  2026-12-22), 100 records and about 1 MiB per page, token `xoai///com_20.500.12657_5/100`. Later runs add `from=`.
  Deleted headers remove the book; the "Dark archive" sets are hidden.
- Listed only when the ORIGINAL bundle has a PDF under a Creative Commons licence (bitstream `rightsuri`/`rights`;
  `dc.rights` only when the bitstream says nothing). "All rights reserved" PDFs and EPUB-only records are skipped.
  On the first real page: 86 of 90 live records had a PDF, 5 of those "All rights reserved", 5 without bitstream
  rights.
- search / work / catalogue: from the local index, no request. One `one_shot` unit per book. Results are limited
  to the profile's content languages, in the profile's language order.
- book_file: the bitstream URL from the record, host and path checked; `%PDF-` magic required. One 376 KB
  bitstream was fetched on 2026-12-22 and served `application/pdf` on the same host after a redirect to
  `/bitstream/handle/...` (with a `;jsessionid` path parameter).
- latest: from the local index, no request, newest added first (handle number, descending). The OAI datestamp is
  only the last change (on the recorded page, a book added in 2023 carries a 2026-11 datestamp), so it is not used.
  While the first harvest runs, the list holds what has been harvested so far. Discover asks every source for its
  latest list, so the first Discover view starts the OAPEN harvest (before, only a search did).
- covers: the record's `THUMBNAIL` bitstream (`/bitstream/20.500.12657/{id}/{n}/{name}.pdf.jpg`, robots-allowed),
  host and path checked. A cover takes two request slots (redirect) of the 10 s Crawl-delay, so only work pages and
  the first page of latest offer one (search results do not), it is fetched at BACKGROUND priority whatever the
  caller asks, and not while the host is marked unreachable. A book opened while a cover request is in flight can
  still wait for that one slot. Over budget: `rate_limited`. No thumbnail has been fetched live yet.
- The index gained a `thumb_url` column (schema 2): an older index is harvested again from the start, once,
  while its old rows keep answering.

## 6. Fixtures (`backend/tests/fixtures/sources/oapen/`)
| file | source | notes |
|---|---|---|
| `list_p1.xml` | `/oai/request?verb=ListRecords&metadataPrefix=xoai&set=com_20.500.12657_5`, 2026-12-22 | 10 of 100 records, abstracts cut to 300 characters, real token. CC0 metadata |
| `list_last.xml` | derived from a real record of that page | **synthetic** records 900001-900004 (Arabic, licence only in `dc.rights`, dark archive) and an empty last token |
| `error_bad_token.xml` | written from the OAI-PMH 2.0 specification | **synthetic** |
| `robots.txt` | `https://library.oapen.org/robots.txt`, 2026-12-22 | the `*` group verbatim without comments |

## 7. Live bench numbers
Pending (home server).

## 8. Open items
- Home server: run the live test (PDF over https with our User-Agent, redirect, resume).
- Lead/owner: OAPEN also publishes whole-catalogue dumps (CSV/JSON on `memo.oapen.org`); using one would replace
  ~520 harvest requests by one, but needs that host's robots check and is not what the plan asked for.

## 9. Downloads (phase 3)
Allowed: open licences; the shared budget above applies.
