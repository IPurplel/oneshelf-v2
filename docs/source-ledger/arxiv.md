# arXiv ledger

Status: **implemented offline (P2-4, 2026-12-19); home-server checks V-4 pending (§8).** Policy pages read from the cloud with WebFetch;
`arxiv.org/robots.txt` from WebFetch's stored copy dated **2026-09-25**; `export.arxiv.org/robots.txt` could
not be read. P2-4 step 0 (V-4) fetches both on the home server first; owner decision **O-15** applies only if
the API path is disallowed.

## 1. Identity and hosts
- Source id `arxiv`, module `backend/oneshelf/sources/arxiv.py`, homepage `https://arxiv.org/`. Operator:
  Cornell University (arXiv). Unrated. Content type `paper`, language `en`, direction `ltr`.
- Hosts (`defaults.ARXIV_HOSTS`): `export.arxiv.org` (Atom API `/api/query`, the host arXiv asks programs to
  use), `arxiv.org` (`/abs/{id}` metadata page in reduced mode, `/pdf/{id}` files). Always `https`: the API
  manual documents `http://export.arxiv.org/api/query` and feed links are `http://arxiv.org/pdf/…`; the adapter
  rewrites them to `https` and never makes a plain-http request.

| class | matches | budget |
|---|---|---|
| `api` | `export.arxiv.org` | 1 request / 3 s, burst 1, concurrency 1 (API ToU) |
| `site` | `arxiv.org` (`/abs` and `/pdf` together) | 1 request / 15 s, burst 1, concurrency 1 (robots Crawl-delay 15) |

## 2. robots.txt per path
`https://arxiv.org/robots.txt` (WebFetch stored copy 2026-09-25), `User-agent: *`: `Crawl-delay: 15`;
`Allow: /archive /year /list /abs /pdf /html /catchup`; `Disallow: /user /e-print /src /ps /dvi /cookies /form
/find /view /ftp /refs /cits /format /PS_cache /Stats /seek-and-destroy /IgnoreMe /oai2 /auth /tb /tb-recent
/trackback /prevnext /ct /api /search /set_author_id /show-email`. File header: "Indiscriminate automated
downloads from this site are not permitted."
`https://export.arxiv.org/robots.txt`: read from the home server on 2026-12-23. It is served as `text/html` and says
`User-agent: *` / `Disallow: /`. Since PR 58 that file is obeyed, so search stopped. **Owner exception,
2026-12-23** (decision card "Allow arXiv's official search API as a robots exception?", option "Allow the API path
only"): `defaults.ROBOTS_OWNER_EXCEPTIONS` has `https://export.arxiv.org/api/query?`, arXiv's documented API for
apps, used at its published 1 request / 3 s. Every other export.arxiv.org path stays disallowed.

| path pattern we request | capability | verdict |
|---|---|---|
| `export.arxiv.org/api/query?search_query=…` / `?id_list=…` | search, latest, work | disallowed by robots; **allowed by the owner exception** (2026-12-23) |
| `arxiv.org/abs/{id}` | work (reduced mode only) | allowed, Crawl-delay 15 |
| `arxiv.org/pdf/{id}` | book_file | allowed, Crawl-delay 15 |
| `arxiv.org/api…`, `arxiv.org/search…` | — | **disallowed**, never requested |

## 3. Limits and budgets
- Terms of Use for arXiv APIs `https://info.arxiv.org/help/api/tou.html` (WebFetch stored copy 2026-12-18):
  "make no more than one request every three seconds, and limit requests to a single connection at a time",
  across all machines you control.
- API manual `https://info.arxiv.org/help/api/user-manual.html`: default `max_results` 10, at most 2000 per
  slice and 30000 in total; "incorporate a 3 second delay"; cache results (they change once a day).
- Bulk data page `https://info.arxiv.org/help/bulk_data.html`: harvesters should use `export.arxiv.org`;
  "Please do not attempt to download the complete corpus programmatically."
- Robots page `https://info.arxiv.org/help/robots.html`: "Indiscriminate automated downloads from this site are
  not permitted"; violators are denied access.
- OneShelf: one search page = one API request (20 results); one paper = one API request (or one `/abs` page) +
  one PDF, user-initiated only; repeated searches from the 10-minute cache. The `site` class honours the
  15-second Crawl-delay, so a second paper opened right after the first waits up to 15 s.

## 4. Required headers
None beyond the honest UA and `Accept` (`application/atom+xml` for the API, `application/pdf` for files).

## 5. Terms of use
- Storing e-prints: allowed "for your own personal use, or for research purposes"; not storing and serving them
  to others. OneShelf keeps PDFs only in its evictable reader cache and serves them only to the household's own
  profiles on the LAN.
- Metadata is CC0. Do not present OneShelf as endorsed by arXiv.
- Reading: text PDFs go through the existing server-side renderer (§8.3a); pdf.js is not adopted in phase 2.

## 6. Capabilities verified
Offline only (fixtures through `FakeSourceHttp` and the real governed stack on a mock transport, fake clock):
- Full mode: `search` (all words ANDed as `all:` terms, 20 per page, up to `ARXIV_MAX_PAGE`; an id, `arXiv:id` or
  arxiv.org link as the query resolves directly), `work`, `catalog` (one `one_shot` unit, `published_at`),
  `book_file` (`https://arxiv.org/pdf/{id}`, version dropped, no request).
- Full mode `latest` (2026-12-23): `GET /api/query?search_query=submittedDate:%5B{today-7d}0000+TO+{today}2359%5D
  &sortBy=submittedDate&sortOrder=descending&start={(p-1)*20}&max_results=20` (`api` class, INTERACTIVE unless a
  ticket is given; window `defaults.ARXIV_LATEST_DAYS`, whole UTC days so the URL is stable for a day; pages
  1..`LATEST_MAX_PAGE`). The API needs some query, and a `submittedDate` range is the documented query-free form
  (user manual); `sortBy`/`sortOrder` are documented. **Not run live** (V-4 item 7). Absent in reduced mode.
- Reduced mode (`defaults.ARXIV_REDUCED`, O-15): no `search` and no `latest`; `work`/`catalog` from the `/abs/{id}` page's
  `citation_*` meta tags (`site` class); PDF unchanged.
- Parsed with defusedxml (DTD/entities rejected -> `parse_error`); bodies over `HTTP_MAX_JSON_BYTES` -> `too_large`;
  parsed papers cached in memory for 10 minutes so work + units cost one API request; `fetch_book` accepts only
  `arxiv.org/pdf/{id}` links (http rewritten to https, any other host or path -> `forbidden_host`) and removes a
  body that does not start `%PDF-` (`unavailable`, "not a PDF").
- Measured on the fake clock: first search of a day waits 3 s (the `robots.txt` fetch is charged to the `api`
  class); the first PDF waits one Crawl-delay (15 s) behind the `arxiv.org` robots fetch; a second PDF opened
  right after waits 15 s more. `get_work` now warms `arxiv.org/robots.txt` in the background (BACKGROUND priority, same
  class charge, `SourceHttp.warm_robots`), so the delay elapses while the reader is on the paper's page; opening a
  PDF with no preceding work lookup (cold process, direct unit open) still waits one Crawl-delay (<= VIEW limit 20 s).
  The reader opens books at `VIEW` (`reader/service.py`); an `INTERACTIVE` ticket (15 s limit) could not wait it out. The governor refuses to wait past the priority limit (`INTERACTIVE` 15 s, `VIEW`
  20 s) and answers `rate_limited` with `retry_after`; a robots Crawl-delay of 30 therefore cannot be served.
v1 (2026-09-21, live): search and work through the Atom API, a PDF downloaded and its `%PDF-` header checked. v1
kept version-suffixed ids as separate works; v2 strips the version (one work per paper).

## 6a. Fixture provenance
`backend/tests/fixtures/sources/arxiv/`:
- `search.xml`, `work.xml`: copied 2026-12-19 from `OneShelf-Adapters/adapters/official/oneshelf.arxiv/tests/fixtures/`
  (recorded live 2026-09-18 from `export.arxiv.org/api/query`).
- **Synthetic** (hand-written to the documented shapes; replace with recordings after V-4): `abs.html` (the
  `citation_*` meta tags of an `/abs` page, plus a `<script>` to prove it is ignored), `search-old-id.xml`
  (old-style id, 4 authors, multi-line title), `latest.xml` (two new papers, totalResults 5321), `error.xml` (API error feed), `xxe.xml` (entity attack),
  `robots-arxiv.txt` (rules recorded in §2), `robots-arxiv-30.txt`, `robots-export-allow.txt`,
  `robots-export-disallow-api.txt` (the O-15 case).
- `paper.pdf`: copy of `tests/fixtures/pdf/text.pdf` (generated by `make_fixtures.py`).

## 7. Live bench numbers
Offline (MockTransport, fake clock, real governed stack; the network is free, so these are OUR overhead), `tests/integration/test_phase2_speed.py`, run with `-s`, 2026-12-19, 20 runs, p95:
- S-7 cold first page with a new worker pool (spawn + import + info + render, download free): ~120-165 ms (target download + 1 s).
- S-7 RAM: E29+E30+E31 ~12 ms; disk tier ~15-18 ms (targets 150 / 400 ms). One PDF download per paper, none on a repeat.
- S-9 repeat search served from the 10-minute cache: ~4-5 ms, no second API request.

Home server (live): **not run yet** (the cloud environment cannot reach the host). Run the commands in `docs/source-ledger.md` "Phase-2 home-server session" and paste median/p95 here.
Command: `scripts/bench_open.py --source arxiv` (post-download overhead median <= 1 s; a paper opened within 15 s of the last
arxiv.org request waits for the Crawl-delay and shows as `download=`; recorded, not fixed) and
`--source arxiv --search-timing --search-query transformer --search-query diffusion` (S-9 median cold <= 4 s).

## 8. Open items and home-server checklist (V-4)
Run on the home server from `backend/`: `ONESHELF_LIVE=1 ONESHELF_LIVE_REPORT=/tmp/arxiv-live.json uv run pytest -m live tests/live/test_live_arxiv.py -s`
and paste the output here.
1. Exact `https://export.arxiv.org/robots.txt` and current `https://arxiv.org/robots.txt` (with date). If
   `/api` (or `/api/query`) is disallowed for `*`: stop, owner decision **O-15** -> set `ARXIV_REDUCED = True`.
2. One `search_query=all:transformer&start=0&max_results=20` over https, with its time (S-9 <= 4 s median cold).
3. One PDF over https (`1706.03762`): size, download time, first page rendered by the real renderer.
4. Whether `arxiv.org/pdf/{id}` redirects (to `...vN`) and the redirect stays inside the egress allowlist.
5. First-PDF latency after a restart (robots fetch + Crawl-delay 15) against the `VIEW` wait limit (20 s).
6. Replace the synthetic fixtures above with recordings.
7. One latest request (the `submittedDate` range above, page 1): it answers newest first and `totalResults` > 20.

## 9. Downloads (phase 3)

Allowed (O-16). PDFs are stored as the original file; fetched at BACKGROUND priority within the `site` budget (Crawl-delay 15 s still obeyed). Policy lives in `settings/defaults.py` (`SOURCE_DOWNLOADS_DEFAULT`, `DOWNLOADS_NEVER`), decided 2026-12-19, provisional.
