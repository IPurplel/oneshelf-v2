# Arabic Wikisource ledger

Status: **implemented offline, NOT verified against the real export (P2d-1, 2026-12-22).** The listing,
`SHA256SUMS` and XML layouts are assumptions; the fixture is hand-made. Do not treat the source as done until the
live test passes on the home server (section 8).

## 1. Identity and hosts
- Source id `wikisource`, package `backend/oneshelf/sources/wikisource/`, operator Wikimedia Foundation. Content
  type `book`, language `ar`, reading direction `rtl`, unrated.
- Only host contacted: `dumps.wikimedia.org`, class `dumps` (0.2 req/s, burst 1, concurrency 1).
- `ar.wikisource.org` appears only in links shown to the reader and is never requested. The live `/w/` API is not
  used.

## 2. robots.txt
`https://dumps.wikimedia.org/robots.txt` answered **404** on 2026-12-22 (Firecrawl scrape, cached copy): no rules.
The same result is in the research notes (`research/round4/arabic-books.md` section 1).

| path we request | capability | verdict |
|---|---|---|
| `/other/mediawiki_content_current/arwikisource/` | index build | allowed (robots 404) |
| `.../<date>/xml/bzip2/SHA256SUMS` | index build | allowed (robots 404) |
| `.../<date>/xml/bzip2/arwikisource-<date>-p<a>p<b>.xml.bz2` | index build | allowed (robots 404) |

## 3. Terms and limits (quoted from the research notes, not re-read by this package)
- "we are now enforcing the Wikimedia Foundation User-Agent Policy for dumps downloads. Downloads are also rate
  limited and capped at 3 connections per-IP." We use 1 connection and the OneShelf User-Agent, whose contact is
  the project URL.
- One build = listing + `SHA256SUMS` + one file (274,863,537 bytes for 2026-12-01), at most monthly. A run with
  no `SHA256SUMS` is treated as incomplete and the previous one is used.
- A run whose download fails its checksum or the size cap is recorded (`wikisource_failed.json`) and not fetched
  again for a month. A failed refresh is retried no sooner than 6 h later (10 minutes when there is no index).

## 4. Required headers
Honest User-Agent and `Accept`. No cookie, no token.

## 5. Capabilities
`search`, `work`, `catalog`, `book_file`, all served from the local index
`{sources_dir}/wikisource_catalog.sqlite`. The export is downloaded to `{sources_dir}/wikisource-export/`
(preemptible, resumable), checked against its SHA-256, parsed, then deleted.

- Work = a main-namespace title without `/`, together with its sub-pages. It is **one unit** (`one_shot`) and one
  EPUB: the top page's text, then each sub-page as its own section, in the order the top page links them, then
  by natural title order; nested sub-pages follow their parent. The unit key is `b<n>` for the work `w<n>`, so a
  reordered export does not change it, and a book cached or downloaded under an earlier page key is not served for
  it. The `p<n>` page keys of earlier versions still open the whole book; those rows are marked missing at the next
  complete listing, and each one that is opened caches its own copy. Bounds: `WIKISOURCE_BOOK_MAX_SECTIONS` pages,
  `WIKISOURCE_BOOK_MAX_TEXT_BYTES` of wikitext and the book size cap; later sections are left out and the book
  ends with a line saying that the rest is on Wikisource. Fixed 2026-12-22 after a live test on the home server found
  EPUBs holding only the top page (usually a table of contents).
- An index built before this change lacks the text of table-of-contents top pages (table `tops`) until the next
  export is indexed; all sub-pages are already in it.
- Skipped: other namespaces, redirects, disambiguation pages, pages with no renderable text.
- **Known gap:** texts that only transclude scans (`<pages index=...>`, ProofreadPage) have no text of their own
  and are left out. How many is not measured.
- EPUB: headings, paragraphs, list lines, verse lines. Templates are dropped except a short verse/centring list;
  nothing is expanded or executed; all text is escaped.

## 6. Licence
Export readme: "This textual data is provided with a Creative Commons Attribution-Share-Alike 4.0 License."
legal.html: text under GFDL and CC BY-SA 4.0, and dumps "may contain some copyright infringements" (both as
quoted in the research notes). Each EPUB carries `dc:rights`, `dc:source` and a closing credit line.

## 7. Fixture provenance (`tests/fixtures/sources/wikisource/`)
- `export_sample.xml`: **hand-made**, invented titles and text, shaped after the MediaWiki `export-0.11` XML
  format as remembered, not copied from any file. The directory listing and `SHA256SUMS` in the test are invented
  too. No real capture: this build session could not reach `dumps.wikimedia.org` (network policy).
- `export_book.xml`: **hand-made**, invented text: works split over sub-pages (linked out of id order, unlinked,
  nested, no top page) and a one-page work.

## 8. Open items
- Run `ONESHELF_LIVE=1 uv run pytest -m live tests/live/test_live_wikisource.py -s` on the home server. It checks
  the listing format, the `SHA256SUMS` location and format, and the XML schema.
- Check template names against real pages: verse (`بيت`, `بيت شعر`), centring (`مركز`, `وسط`, `توسيط`), author
  parameter (`مؤلف`, `المؤلف`), disambiguation (`توضيح`, `صفحة توضيح`).
- Measure the number of works, the scan-only share, the overlap with OpenITI, index size and build time.

## 9. Downloads (phase 3)
Allowed by the licence (`defaults` entry `wikisource: True`, set by the lead).
