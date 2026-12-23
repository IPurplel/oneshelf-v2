# OpenStax ledger

Status: **implemented (P2e-1, 2026-12-22); fixtures recorded 2026-12-22 with the Firecrawl scrape tool** (`proxy:
basic`; the cloud sandbox cannot reach `openstax.org` with curl). No PDF has been fetched: live verification on the
home server is pending (`tests/live/test_live_openstax.py`). Phase 2d had recorded this source as blocked; since
PR #11 the robots gate reads a 4xx robots.txt as "no rules published" (RFC 9309 2.3.1.3), which lifts the block.

## 1. Identity and hosts
- Source id `openstax`, module `backend/oneshelf/sources/openstax.py`, https://openstax.org/ (OpenStax, Rice
  University). Textbooks, English; content type `book`; reading direction `ltr`; unrated.
- Hosts (`defaults.OPENSTAX_HOSTS`):

| class | matches | budget |
|---|---|---|
| `site` | `openstax.org` | 0.5 req/s, burst 2, concurrency 1 |
| `files` | `assets.openstax.org` | 1 req/s, burst 4, concurrency 1 (PDFs and SVG covers; raised from 0.2 on 2026-12-23 for covers) |

No published rate limit was found; the budgets are conservative defaults.

## 2. robots.txt (read 2026-12-22)
- `https://openstax.org/robots.txt`: 200 `text/plain`. `User-agent: *` disallows `/accounts`, `/admin`, `/l/`,
  `/r/`, `/confirmation/`, `/adoption-confirmation`, `/general`, `/contents`, `/extras`, `/errata`, `/resources`,
  `/apps/archive`, `/apps/archive-preview`, `/apps/cms/api/spike`. `GPTBot` is disallowed `/books/`. No
  Crawl-delay. Fixture `robots-openstax.txt`.
- `https://assets.openstax.org/robots.txt`: **403** `application/xml`, `<Code>AccessDenied</Code>` (no robots file
  is readable). `sources/robots.py` treats any 4xx except 429 as "no rules published", so the host is allowed.

| path we request | capability | verdict |
|---|---|---|
| `openstax.org/apps/cms/api/v2/pages/?type=books.Book&fields=...&limit=250&format=json` (plus `&offset=N` if the listing is cut) | search, work, catalog | allowed |
| `assets.openstax.org/oscms-prodcms/media/documents/*.pdf` | book_file | no rules published (robots 403) |

## 3. Terms and licence
`/tos/` as quoted in the round-4 research (not re-read here): "Each individual work in the Service is offered for
license to you ... on the terms and conditions set forth in the Creative Commons license associated with that
individual work." The research found no clause on bots or scraping there, and notes that site design, covers and
logos are "All Rights Reserved". The licence of each book comes from the listing's `license_url` and is shown first
in the description ("CC BY 4.0", "CC BY-NC-SA 4.0"). A book without a `creativecommons.org` BY-family URL is not
listed.

## 4. Required headers
None beyond the honest User-Agent.

## 5. Capabilities verified (against the fixtures and one read of the listing)
- The listing had 130 entries (all locales and states) and is about 1.1 MB of JSON, mostly subject texts. Listed
  books: `book_state` `live`, `meta.locale` `en`, a CC licence and a PDF link: **73** on 2026-12-22. Retired,
  deprecated, unlisted, unlicensed, Spanish and Polish entries are left out.
- The catalogue is kept in memory for `OPENSTAX_CATALOG_TTL_S` (24 h). `search` matches every query word against
  title and subject names (case and accents folded), title matches first, 20 per page.
  A failed refresh keeps the old copy, which also serves while a refresh is running; the next attempt is 10
  minutes later.
- Key = the book's slug; `resolve_url` takes `/details/books/{slug}` and `/books/{slug}/...` (parsed only, never
  requested).
- One unit (`one_shot`). `book_file` -> `pdf_url`, else `high_resolution_pdf_url` (the two were identical for every
  listed book). `fetch_book` accepts only https, host `assets.openstax.org`, folder
  `/oscms-prodcms/media/documents/`, requires the `%PDF-` magic and caps at `PDF_MAX_BYTES`.
- latest: the same listing (now also asking for `publish_date`), newest first; no extra request.
- No covers: the CMS has `cover_url` and `title_image_url`, both SVG (checked again 2026-12-22 with `fields=*` on one
  book: no raster cover field), which the app's image check does not accept; covers are also not CC licensed.

## 6. Fixtures (`backend/tests/fixtures/sources/openstax/`)
| file | origin | captured | notes |
|---|---|---|---|
| `books.json` | the listing URL above, with `license_name`, `license_version` also requested; `publish_date` added from a second read of the listing | 2026-12-22 | trimmed to 8 of 130 entries; `subject_page_content` emptied, authors cut to 4, descriptions to 300 characters |
| `robots-openstax.txt` | `https://openstax.org/robots.txt` | 2026-12-22 | verbatim |
| `tiny.pdf` | synthetic | 2026-12-22 | not from OpenStax |

## 7. Live bench numbers
None yet.

## 8. Open items
- Run the live test on the home server: the https PDF download and real file sizes are not verified. A book whose
  PDF is over `PDF_MAX_BYTES` (300 MiB) fails with `too_large`.

## Covers (2026-12-23)
The CMS listing now asks for `cover_url`: an SVG under `assets.openstax.org/oscms-prodcms/media/documents/`
(checked live on two books; `title_image_url` is SVG too, and the only raster image, `promote_image`, is a promo
picture, not a cover). The SVG never reaches the browser. `fetch_cover` downloads it (at most `SVG_MAX_BYTES`) and
`core/svg_raster.py` renders it to a PNG `SVG_RASTER_WIDTH` wide in a one-shot worker process (resvg, under memory,
CPU and no-write limits, with a timeout). An SVG with a DOCTYPE, script, foreignObject, `@import`, or an href or
`url()` that leaves the document is refused, so it gives no cover. The owner asked for the covers to show.
