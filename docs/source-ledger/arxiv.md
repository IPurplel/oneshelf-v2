# arXiv ledger

Status: **draft (phase-2 lead, 2026-12-19). Not implemented.** Policy pages read from the cloud with WebFetch;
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
`https://export.arxiv.org/robots.txt`: **not read** — WebFetch refused it as robots-disallowed for its own
agent; whether `/api/query` is allowed for `OneShelf`/`*` is unknown.

| path pattern we request | capability | verdict |
|---|---|---|
| `export.arxiv.org/api/query?search_query=…` / `?id_list=…` | search, work | **unverified (V-4)** |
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
Nothing in v2 yet. v1 (2026-09-21, live): search and work through the Atom API, a PDF downloaded and its
`%PDF-` header checked. v1 kept version-suffixed ids as separate works; v2 strips the version (one work per
paper).

## 6a. Fixture provenance (planned)
`backend/tests/fixtures/sources/arxiv/`: `search.xml`, `work.xml` copied from
`OneShelf-Adapters/adapters/official/oneshelf.arxiv/tests/fixtures/` (2026-09); an `/abs/` page, a small
generated text PDF and robots files added by P2-4 with dates.

## 7. Live bench numbers
P2-8: S-9 search (target ≤ 4 s median cold), S-7 PDF (download time + first page).

## 8. Open items
- **V-4** (P2-4 step 0): exact `export.arxiv.org/robots.txt` and current `arxiv.org/robots.txt`.
- **O-15** (owner, only if V-4 finds `/api` disallowed): accept reduced mode (paste link/id, no search).
