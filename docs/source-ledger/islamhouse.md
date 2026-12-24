# دار الإسلام (IslamHouse) ledger

> **Off by the owner's content rule (2026-12-24):** wholly religious, so switched off once at startup (`defaults.SOURCES_OFF_BY_POLICY`; see `docs/source-ledger.md`, "What belongs"). The owner can switch it back on in Settings.

Status: **implemented (P2f-2, 2026-12-23)**. Robots files, the API documentation and sample responses read
2026-12-23 with curl and the honest User-Agent `OneShelf/2 (self-hosted reader; …)`; the owner allowed
`api3.islamhouse.com` and `d1.islamhouse.com` for the build machine that day. The adapter's own HTTP stack has not
run against the site (no local DNS on the build machine): live check pending on the home server
(`tests/live/test_live_islamhouse.py`).

## 1. Identity and hosts
- Source id `islamhouse`, module `backend/oneshelf/sources/islamhouse.py`, homepage `https://islamhouse.com/`.
  Islamic books as PDF. Content type `book`; languages `ar`, `en`; unrated; reading direction `rtl` for Arabic,
  `ltr` for English.
- Hosts (`defaults.ISLAMHOUSE_HOSTS`): `api3.islamhouse.com`, `d1.islamhouse.com`. `islamhouse.com` is only linked
  to (the work's source URL), never requested.

| class | matches | budget |
|---|---|---|
| `api` | `api3.islamhouse.com` | 1 req/s, burst 2, concurrency 1 |
| `files` | `d1.islamhouse.com` | 0.5 req/s, burst 1, concurrency 1 |

No published rate limit was found (API documentation, the hub's README and recipes); the budgets are
conservative.

## 2. robots.txt (read 2026-12-23, fixtures `robots-api.txt`, `robots-files.txt`, verbatim)
- Both hosts (200, `text/plain`), a Cloudflare managed block followed by the site's own group:
  `User-agent: *` / `Content-Signal: search=yes,ai-train=no,use=reference` / `Allow: /`; named training crawlers
  (ClaudeBot, anthropic-ai, GPTBot, CCBot and others) have `Disallow: /`. OneShelf is none of those.
- The site's group: api3 `User-agent: *` / `Disallow:` (empty); d1 `User-agent: *` / `Disallow: /tasks/`.
  No Crawl-delay.

| path we request | capability | verdict |
|---|---|---|
| `api3 …/v3/{key}/main/books/{ar/ar,en/en}/{page}/50/json` | search (index) | allowed |
| `api3 …/v3/{key}/main/get-item/{id}/{ar,en}/json` | work, catalogue, book_file | allowed |
| `d1 /data/…/*.pdf` | book_file | allowed (only `/data/` is ever requested) |
| `d1 /data/…/*.{jpg,png,webp}` | covers | allowed |

## 3. Terms and licence (quotes)
Official hub `github.com/IslamHouse-API/multilingual-quran-hadith-islamic-content-database-api-hub`, README
(read 2026-12-23):
- Allowed: "Downloading and republishing the content.", "Storing it for offline use.", "Using it in apps and
  websites." "You do not need prior permission if you follow the conditions below."
- Conditions: "Do not alter the original text", "Cite the source clearly: IslamHouse.com … together with the
  author, translator, or publisher when available.", "Update your copy".
- The API key is printed there and in `openapi/islamhouse.json`: "Public key, the same for every developer."
  (`defaults.ISLAMHOUSE_API_KEY`; not a secret.)

How the adapter meets them: titles and descriptions are shown as the API gives them (outer spaces trimmed); PDFs
are served unmodified to the renderer; every description ends with the credited author / translator / publisher
and «المصدر: IslamHouse.com» (`Source: IslamHouse.com`); each work links its IslamHouse page; the index is
refreshed weekly and a work is read again after an hour.

## 4. Data and capabilities
- The API has **no search**. The two book lists (interface language = source language, so only books written in
  that language) are walked in the background: 2026-12-23 Arabic 5,136 books (103 pages of 50), English 810
  (17 pages), about 120 requests and two minutes. Saved as `islamhouse_index.json` when the adapter has a data
  directory; refreshed after 7 days, the old copy answering meanwhile. A walk that sees fewer than 95 % of the
  list's `total_items`, or any page that is not a list, fails the build (retry after 10 minutes).
  Until the first build ends, search answers `catalog_building`.
- Only items with `type = books`, `source_language` = the list's language and at least one PDF attachment under
  `d1 /data/` are listed; DOC and DOCX attachments are ignored.
- `search`: title and author names (Arabic folding; the API stores some hamzas decomposed, which the folding
  composes). Arabic results first, title matches before author matches.
- Work key `{ar|en}-{id}`; one unit per PDF, `{work}-{n}` (most books have one; volumes and courses have several).
- `get-item` answers `{"error":"Error: There is no Data"}` with status 200 for an unknown id: `not_found`.
  It names the content language `translation_language`, the list `translated_language`.
- Covers: the only cover field is `image` (string or null), which the adapter uses. Checked again 2026-12-23
  (home server: about 1% of books have a cover): list items have no `thumb`, `thumbnail` or per-locale image
  (`locales` is empty), `get-item` adds none, and attachments are only PDF, DOC and DOCX with no image type.
  Arabic: 0 of 100 sampled list items (pages 1 and 60) and the 2 `get-item` answers read had an `image`;
  English: 22 of the 50 newest, all of them accepted by the adapter. So the missing covers are missing at the
  source; no file name is guessed on `d1`.
- `latest`: from the index, both languages together, newest `add_date` first (then highest id); no request. The
  contract passes no profile language to `latest`, so it is not filtered by it. An index saved before
  `add_date` was kept orders by id until its next refresh. `resolve_url` accepts
  `https://islamhouse.com/{ar,en}/books/{id}/`.
- Every file URL is checked: https, `d1.islamhouse.com`, under `/data/`, no query, port, dot segment or encoded
  separator. `fetch_book` also requires the `%PDF-` magic. A range request on one PDF answered 206
  `application/pdf` (2.3 MB file).

## 5. Fixtures (`backend/tests/fixtures/sources/islamhouse/`)
| file | source | notes |
|---|---|---|
| `books-ar-1.json` | `…/main/books/ar/ar/1/50/json`, 2026-12-23 | trimmed to 3 items (one with three PDFs, one with a DOC); `links` rewritten to one page |
| `books-en-1.json` | `…/main/books/en/en/1/50/json`, 2026-12-23 | trimmed to 3 items; `links` rewritten to one page |
| `item-ar-2847294.json` | `…/main/get-item/2847294/ar/json`, 2026-12-23 | complete |
| `robots-api.txt`, `robots-files.txt` | the two robots files | verbatim |
| `tiny.pdf` | synthetic | one blank page, not from the source |

## 9. Downloads (phase 3)
Allowed (`islamhouse: True`): the terms permit storing for offline use.

## Home-server finding (2026-12-23)
List pages carry whole book texts in `full_description` (Arabic page 40: 81.5 MB), so `get_json`'s cap failed
every build with `too_large`. The walk now streams each page into a temporary file under
`ISLAMHOUSE_LIST_MAX_BYTES` (256 MiB), parses it and drops `full_description`; the index is refreshed every 30 days
instead of weekly, since a walk downloads several hundred MB. No lighter list endpoint is documented.
