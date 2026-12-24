# Wikisource and Wikibooks ledger

One adapter (`sources/wikisource/`), twelve source ids. Sections 1-9 are Arabic Wikisource (`wikisource`) and,
unless sections 10 and 12 say otherwise, hold for the others.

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
`search`, `latest`, `work`, `catalog`, `book_file`, all served from the local index
`{sources_dir}/wikisource_catalog.sqlite`. The export is downloaded to `{cache_dir}/build/wikisource/`
(preemptible, resumable), checked against its SHA-256, parsed, and deleted when the build completes (see
**Resumable build** below).

- Work = a main-namespace title without `/`, together with its sub-pages. It is **one unit** (`one_shot`) and one
  EPUB: the top page's text, then each sub-page as its own section, in the order the top page links them, then
  by natural title order; nested sub-pages follow their parent. The unit key is `b<n>` for the work `w<n>`, so a
  reordered export does not change it, and a book cached or downloaded under an earlier page key is not served for
  it. The `p<n>` page keys of earlier versions still open the whole book; those rows are marked missing at the next
  complete listing, and each one that is opened caches its own copy. Bounds: `WIKISOURCE_BOOK_MAX_SECTIONS` pages,
  `WIKISOURCE_BOOK_MAX_TEXT_BYTES` of wikitext and the book size cap; later sections are left out and the book
  ends with a line saying that the rest is on Wikisource. Fixed 2026-12-22 after a live test on the home server found
  EPUBs holding only the top page (usually a table of contents).
- **Scan transclusion (ProofreadPage).** Many texts have no words of their own, only
  `<pages index="X.pdf" from=".." to=".." />`; the words are in the Page namespace (`صفحة:X.pdf/3`, number read
  from the export's `<siteinfo>`, 104 if absent). While the index is built, the tag (`from`, `to`, `include`,
  `exclude`, `onlysection`, `fromsection`, `tosection`) and the plain `{{صفحة:...}}` form are replaced by those
  pages' bodies without their `noinclude` header and footer (each leaf once, in page order; `onlysection` gives
  nothing from a leaf without that section; sections are `<section begin/end>` or `## name ##` lines). Bounds: `WIKISOURCE_TAG_MAX_PAGES`,
  `WIKISOURCE_TRANSCLUDE_MAX_PAGES`, `WIKISOURCE_EXPANDED_MAX_BYTES`, and `WIKISOURCE_EXPANDED_TOTAL_MAX_BYTES`
  over the whole build (later pages are then not transcluded); no recursion. `header`, `step` and
  Page templates that only build layout are ignored (templates are dropped as everywhere). Scan bodies are kept
  in the staging file until the build completes.
- **Resumable build** (2026-12-23, after the home-server finding that each deploy restarted the `enwikisource`
  build: 86 minutes without finishing, staging 12.8 GB). Three steps, each committed every
  `WIKISOURCE_BUILD_COMMIT_PAGES` pages together with its checkpoint:
  1. reading: `<id>-export/staging.sqlite` records per part how many pages are stored and whether it is done. A
     done part is not opened again. For a half-read part it also records where to take it up (table `positions`,
     2026-12-23, after the home-server finding that an `enwikisource` restart re-read 2,828,000 saved pages and
     6 minutes between deploys added nothing): the byte at which a bz2 stream starts, the XML bytes before it
     (counted towards `<ID>_XML_MAX_BYTES`) and the number of `<page>` tags from there to pass over. On resume the
     header (root and `<siteinfo>`) is read again from the start of the file, then the reader seeks to that stream.
     Pages passed over are found by their tag in the decompressed bytes and are not parsed.
     **Whether the real part files have more than one bz2 stream was not checked.** With one stream the offset is 0:
     the file is decompressed from its start again (only the parsing is saved). The log line
     `taking <part> up at byte N` tells which it is (N = 0: one stream up to there).
     A staging file written before this has no position: its first resume parses from the start as before, saving a
     position every `WIKISOURCE_BUILD_COMMIT_PAGES` pages passed, so a further restart does not start over;
  2. linking (transclusion and parsing): the last page id linked, and the transclusion budget left;
  3. sorting: the half-written index `<id>_catalog.sqlite.tmp` records the last work written, in the same
     transaction as the work. The checkpoint table is dropped before the swap, so the index schema is unchanged.

  A shutdown or failure keeps both files and at most one chunk is redone. They are deleted when the build
  completes, or when the newest export run, its files or `SCHEMA_VERSION` changes (a change to the parsing rules
  during a build therefore needs a `SCHEMA_VERSION` bump), or when SQLite reports them damaged. Room already held
  by them counts towards `<ID>_MIN_FREE_BYTES`. A staging file from before this change has no checkpoint and is
  built again (the downloaded export is kept). A build still starts only when the source is next asked for.
- **Disks** (2026-12-23, after "database is locked" on `oneshelf.db` during builds on the home server). The
  export, `staging.sqlite` and the index `.tmp` live in `{cache_dir}/build/<id>/`, on the cache disk (the
  `<id>-export/` and `.tmp` paths above are in that directory). Only the finished index is put in `sources_dir`
  (`sources/build_io.py`: fsync, then a rename, or across disks a copy flushed every `BUILD_COPY_SYNC_BYTES` and
  an atomic rename). The two scratch databases run with `synchronous=OFF` (journal on, so a restarted server
  still resumes; a power cut may damage them and they are then built again). An export or half-finished build in
  the old `sources_dir` location is moved over once. `WIKISOURCE_BUILD_COMMIT_PAGES` is now 10000.
  `<ID>_MIN_FREE_BYTES` is checked on the cache disk; the
  copy to another disk also needs the index size plus `BUILD_KEEP_FREE_BYTES` free on the data disk.
- **Time left**: the step (1 to 3), its percentage and the time left in that step, from the speed measured since
  the process took it up (bytes of the export in step 1, pages in steps 2 and 3). Later steps are not estimated.
  It is logged every `WIKISOURCE_BUILD_LOG_S` seconds and is in the `catalog_building` error detail. The interface
  does not show it yet: its `CATALOG_BUILDING` text is fixed and says "a few minutes".
- **latest** (added 2026-12-23, so the source shows on Discover): only the wikis whose language is in
  `WIKI_LATEST_BUILD_LANGUAGES` (ar, en) have the capability; the other six Wikisources are not on Discover. For
  those that have it: no request; the listed works of the index,
  newest first by page id (a work's key is `w` + the id of its top page, or of its first sub-page when there is
  no top page; MediaWiki gives ids in creation order, so a higher id is a newer page). Hidden short works and
  empty works are left out exactly as search leaves them out; items are the same listings search gives (no
  covers: Wikisource has none). `LATEST_ROW_LIMIT` per page up to `LATEST_MAX_PAGE`; `catalog_building` until the
  index exists. No index schema change (the order is read from the key).
- Skipped: other namespaces, redirects, disambiguation pages, pages with no renderable text.
- A work with no paragraph, verse or list text (lines that are only a link do not count) is left out and its keys
  answer `not_found`. A work with less than `WIKISOURCE_MIN_TEXT_CHARS` is kept but not listed in search, unless at
  least half of its text is verse lines (a short poem); it still opens by its key or page address.
- The index carries a schema version (`PRAGMA user_version`, now 4; 4 reads the `أبيات` and `قصيدة1` verse templates). An older index keeps answering while the
  same or a newer export is downloaded and indexed again, once (a still-present, checksum-matching export file is
  reused; a successful build deletes it, so normally it is downloaded again). A version 3 index is not corrected
  in place: pages that held only verse templates were left out of it.
- **Verse templates** (one verse per line in the EPUB, both hemistichs): `بيت`, `بيت شعر` (arguments are the
  hemistichs); `أبيات` (one row per line, hemistichs split by `\\`); `قصيدة1` (positional arguments, taken in
  pairs; empty ones skipped). Named parameters are ignored; a template inside a line is reduced to its last
  positional argument. Found live 2026-12-22: of 43,501 works only 2,740 were listed, because the last two
  were not read (39,415 hidden pages use `أبيات`, 528 use `قصيدة1`).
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
- `export_scans.xml`: **hand-made**, invented text: a `<siteinfo>` namespace list, `<pages>` tags with ranges,
  sections, include/exclude, Page-namespace leaves, and works with no or too little text.
- `export_book.xml`: **hand-made**, invented text: works split over sub-pages (linked out of id order, unlinked,
  nested, no top page) and a one-page work.

## 8. Open items
- Run `ONESHELF_LIVE=1 uv run pytest -m live tests/live/test_live_wikisource.py -s` on the home server. It checks
  the listing format, the `SHA256SUMS` location and format, and the XML schema.
- Check template names against real pages: verse (`بيت`, `بيت شعر`; `أبيات` and `قصيدة1` were seen), centring (`مركز`, `وسط`, `توسيط`), author
  parameter (`مؤلف`, `المؤلف`), disambiguation (`توضيح`, `صفحة توضيح`).
- Check `<pages>`, Page-namespace and section forms against the real export (written from the ProofreadPage
  format as remembered).
- Measure the number of works, the share kept but not listed for being short (the live test prints it), the overlap with OpenITI, index size and build time.

## 9. Downloads (phase 3)
Allowed by the licence (`defaults` entry `wikisource: True`, set by the lead).

- 2026-12-22: `{{أبيات/…}}` sub-templates (only `أبيات/ملعب`, Imru' al-Qais's mu'allaqa w64436) are read as `أبيات`. No schema bump: the work is listed after the next monthly export refresh rebuilds the index.

## 10. The wiki family (P2f-1, 2026-12-23)
Status: **implemented offline; the three new exports were never downloaded or parsed.** Fixtures are hand-made.

| source id | export db | language | part files, 2026-12-01 run (bytes) | work namespaces | EPUB |
|---|---|---|---|---|---|
| `enwikisource` | `enwikisource` | en | `p1p4924841` 3,339,225,450; `p4924842p5295196` 197,000,756 | 0 | ltr |
| `arwikibooks` | `arwikibooks` | ar | `p1p58021` 8,759,904 | 0 | rtl |
| `enwikibooks` | `enwikibooks` | en | `p1p487407` 261,448,999 | 0, 110 (Wikijunior) | ltr |

- **Read on 2026-12-23** (Firecrawl scrape): the run listing of `enwikisource` (runs 2026-08-01 to 2026-12-01)
  and the `2026-12-01/xml/bzip2/` listings of all three (the sizes above; each has a `SHA256SUMS`, whose content
  was not read). The run listings of the two Wikibooks were not read. A direct download from the build session
  was refused by its network policy.
- **robots** (section 2): `dumps.wikimedia.org/robots.txt` 404, no rules. Same paths as section 2 with the db name
  swapped in. The wiki hosts (`en.wikisource.org`, `ar.wikibooks.org`, `en.wikibooks.org`) only appear in links
  shown to the reader and are never requested.
- **Licence**: CC BY-SA 4.0 (section 6; not re-read per wiki). Credit line, `dc:rights` and `dc:source` per wiki.
- **Connections**: Wikimedia caps an address at 3 (section 3). All four ids share one lock, so one request is in
  flight at a time, listing and checksum requests included. A first build of a small wiki therefore waits while
  `enwikisource` is downloading.
- **Files on disk**: `{sources_dir}/<id>_catalog.sqlite` and `<id>_failed.json`; scratch in
  `{cache_dir}/build/<id>/` (section 5). The registry must
  pass `data_dir` and `work_dir`; without it the index lives in a temporary directory and is rebuilt after a restart.
- **Limits** (`defaults`, a limit not set per wiki is `WIKISOURCE_*`): enwikisource 5 GiB per part, 64 GiB of XML
  per part, 24 GiB of transcluded copies, 12 GiB of compressed text in the index (later works are left out, with a
  warning). These are estimates from the compressed sizes; build time, index size and peak disk use are not
  measured.
- **Index size cap**: `ENWIKISOURCE_INDEX_MAX_BYTES` cuts works in root-title (alphabetical, by code point) order:
  once the limit is reached, every work later in that order is left out, whatever its interest.
- **Free disk**: a build needs `<ID>_MIN_FREE_BYTES` free before downloading and again before staging (enwikisource
  24 GiB (measured peak 20.9 GB), counting what the build already holds; it builds on the cache disk when that has the room beside the caches' caps, else on the data disk, enwikibooks 4 GiB, Arabic Wikisource 2 GiB, Arabic Wikibooks 1 GiB); otherwise it fails as `unavailable`
  and is retried like any failed build.
- **Books**: a top page plus its sub-pages (section 5). Sub-pages named `Print version`, `Printable version`,
  `طباعة`, `نسخة للطباعة` are left out. The English Cookbook (namespace 102, single recipes) is not read.
  English sibling sub-pages that the top page does not link sort by Roman numeral value.
- **English templates** (`wikitext.ENGLISH`): `ppoem` is verse; `di`/`dropinitial`/`dropcap`/`SIC` show their first
  argument; size, small-caps and centring templates and `hws` show their last; `hwe` shows nothing. `author` and
  `override_author` name the author; `versions`, `translations`, `disambiguation` pages are skipped. Template names
  are as remembered and were not checked against real pages. Namespace numbers: `Page` is read from `<siteinfo>`
  (104 if absent); Wikijunior 110 is as remembered.
- **Known limits**: everything else in braces is dropped, except a formula or code inside it. `<math>` is shown as one
  line of plain text, not drawn; code blocks keep their lines and indentation.

## 11. Open items for the family
- Run `ONESHELF_LIVE=1 uv run pytest -m live tests/live/test_live_wikibooks.py -s` on the home server (~9 MB).
- After the first `enwikisource` build, record time, index size, peak disk use and whether a limit was hit.

## 12. Wikiquote and six more Wikisources (P2h, 2026-12-23)
Status: **implemented offline; none of these eight exports was listed, downloaded or parsed** (the build session
cannot reach `dumps.wikimedia.org`). Fixtures `export_<id>.xml` are hand-made with invented text.

| source id / export db | language, direction | whole export, compressed (research 2026-12) | Page namespace name (fallback number) | free disk needed |
|---|---|---|---|---|
| `arwikiquote` | ar, rtl | 14.2 MB | none | 512 MiB |
| `enwikiquote` | en, ltr | not looked up; assumed near 200 MB | none | 3 GiB |
| `eswikisource` | es, ltr | 262 MB | `Página` (102) | 4 GiB |
| `dewikisource` | de, ltr | 615 MB | `Seite` (102) | 8 GiB |
| `itwikisource` | it, ltr | 464 MB | `Pagina` (108) | 6 GiB |
| `fawikisource` | fa, rtl | 49 MB | `برگه` (104) | 1 GiB |
| `trwikisource` | tr, ltr | 27 MB | `Sayfa` (104) | 768 MiB |
| `urwikisource` | ur, rtl | 11 MB | `صفحہ` (250) | 512 MiB |

- **robots, licence, connections, files on disk**: as sections 2, 6 and 10 (same host and paths with the db name
  swapped in; CC BY-SA 4.0, not re-read per wiki; one shared download lock for all wiki ids). The wiki hosts appear
  only in links shown to the reader.
- **Limits** are set in proportion to the compressed size; decompressed size, build time and index size are not
  measured. No index size cap.
- **Wikiquote**: a work is one main-namespace page of quotes about a person or topic; bulleted quotes are list
  lines. `quote` and, in Arabic, `اقتباس` show their first argument.
- **From memory, not checked against any real wiki** (`project.py`): the Page, File and Category namespace names and
  numbers above, the pseudo-namespace prefixes skipped (Author, Portal, Index), the author parameters (`autor`,
  `autore`, `yazar`, `مؤلف`, `نویسنده`, `پدیدآورنده`, `مصنف`) and the disambiguation templates. The export's
  `<siteinfo>` gives the number of a namespace whose name matches; a wrong name means the fallback number is used,
  and if that is wrong too, texts held in scans come out empty and are not listed.
- **Known limits**: verse templates of these wikis are unknown, so verse held only in a template is dropped;
  German Wikisource's `{{#lst:...}}` section transclusion is not resolved and its author pages sit in the main
  namespace, so they may be listed as works; search does not fold Turkish dotless `ı` to `i`, nor Arabic `ي`/`ك` to
  Persian `ی`/`ک`.

## 13. Open items (P2h)
- After the first real build of each: does the Page namespace name match, how many works are listed, how much of
  the text is missing, and were any limits hit.
