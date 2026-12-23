# حكايات ض (DADD Initiative) ledger

Status: **implemented (P2e-2, 2026-12-22)**. Robots and data files read 2026-12-22 with the Firecrawl scrape tool
(`proxy: basic`; the cloud proxy refuses both hosts to curl). Live verification on the home server pending
(`tests/live/test_live_dadd.py`).

## 1. Identity and hosts
- Source id `dadd`, module `backend/oneshelf/sources/dadd.py`, homepage `https://dadd-initiative.org/library/`.
  Operator: DADD-Initiative e.V. (Dortmund, VR 7276). Illustrated children's stories as PDF. Content type `book`;
  languages `ar`, `en`; unrated; track direction `auto` (the reader turns an Arabic PDF right-to-left).
- Hosts (`defaults.DADD_HOSTS`): `dadd-initiative.org`, `daddwebmedia.blob.core.windows.net`.

| class | matches | budget |
|---|---|---|
| `site` | `dadd-initiative.org` | 0.5 req/s, burst 2, concurrency 1 |
| `files` | `daddwebmedia.blob.core.windows.net` | 0.5 req/s, burst 1, concurrency 1 |

No published rate limit was found; the budgets are conservative defaults.

## 2. robots.txt (read 2026-12-22, live fetch)
- `https://dadd-initiative.org/robots.txt` (200, `text/plain`): `User-agent: *` / `Allow: /` /
  `Disallow: /docs/` / `Disallow: /admin/` / `Disallow: /qodwa/jury-review/`. No Crawl-delay. Fixture
  `robots-site.txt`.
- `https://daddwebmedia.blob.core.windows.net/robots.txt`: **401** `NoAuthenticationInformation` (Azure blob
  storage, no robots file). A 4xx other than 429 means no rules are published (RFC 9309 2.3.1.3;
  `sources/robots.py` since PR #11). The story files themselves are served without authentication.

| path we request | capability | verdict |
|---|---|---|
| `dadd-initiative.org/assets/js/stories1-data.js`, `stories2-data.js` | search, work, catalogue | allowed |
| `daddwebmedia.blob.core.windows.net/library/dadd-stories-{1,2}/NNN-{name}/{file}.pdf` | book_file | no rules published |
| the same folders, `{file}.webp` | covers | no rules published |

## 3. Terms and licence (quotes)
- Impressum (`/impressum/`): "Die Kinderbücher und Kurzgeschichten der DADD-Initiative e.V. sind, sofern nicht
  anders angegeben, unter der Creative-Commons-Lizenz CC BY-SA 4.0 veröffentlicht."
- Library (`/library/`): "جميع المواد متاحة للقراءة والتحميل مجاناً، وتخضع كل مجموعة لترخيص Creative Commons خاص
  بها موضّح في صفحتها."
- Collection 2 (`/library/dadd-stories-2/`): "القصص متاحة رقمياً وقابلة للطباعة المنزلية، وجميعها مرخصة بـ
  CC BY-SA 4.0".
- No terms-of-use page was found; the pages above contain no restriction on automated access (the privacy pages
  were not read).
- Per story (collection 1 data file): 83 `CC BY-SA 4.0`, 17 `CC BY-NC-SA 4.0`. Household, non-commercial use.
  A story with any other or no licence value is not listed (collection 2 has no field: the statement above
  applies). The work description shows the licence and names author, illustrator and translator.

## 4. Data and capabilities
- Each data file is `window.DADD_STORIES_N={…};` (about 250 KB and 130 KB, 100 and 39 stories). The text after
  `=` is parsed as JSON; anything else after the object, or another shape, is `parse_error`. Nothing is executed.
  Both are kept in memory for `DADD_CATALOG_TTL_S` (one day); a failed refresh keeps the old copy, which also serves
  while a refresh is running. A data file that cannot be parsed leaves the other collection listed (and keeps its
  own old entries on a refresh); it is read again after 10 minutes. A PDF or cover is offered only from the
  story's own `dadd-stories-N/NNN-…` folder.
- `search`: over title, summary, category and contributor names (Arabic folding). There are **no English titles**
  in the data: English stories are found and shown by their Arabic title.
- Work key `{collection}-{id:03d}`; one `one_shot` unit per language, `{work}-ar` / `{work}-en`. Collection 1 uses
  `pdfs.arabic` and `pdfs.english` (German PDFs are not offered), collection 2 `pdfs.reading` (not `print`).
- Every file URL from the data is checked: https, that blob host, `/library/dadd-stories-N/NNN-…/….pdf|webp`,
  no query, port or encoded separator. `fetch_book` also requires the `%PDF-` magic.
- `latest` (2026-12-23): the data files carry no date per story (only one `generated` date per file) and do not
  state that `id` follows publication, so the list is the catalogue in the files' own order, not a dated "new"
  list: collection 2 (original Arabic stories, the later collection) first, then collection 1, each in file order.
  It reuses the catalogue in memory (no request when it is loaded, else the same two data files as search), pages
  by `LATEST_ROW_LIMIT` up to `LATEST_MAX_PAGE`, with the same fields as search, covers included.
- No per-story web page: `source_url` is the collection page; `resolve_url` accepts a story
  file link.
- Sample PDF (`dadd-stories-1/002-…/القصة.pdf`): 200, `application/pdf`, 21 pages. Its Arabic text layer
  extracts badly, which does not matter for server-rendered pages.
- Overlap: at least one collection 1 story translates an African Storybook title; no source we have carries these
  Arabic editions.

## 5. Fixtures (`backend/tests/fixtures/sources/dadd/`)
| file | source | notes |
|---|---|---|
| `stories1-data.js` | the data file, 2026-12-22 | trimmed to stories 1, 2, 3 and 19 (a BY-NC-SA one); re-serialised compact |
| `stories2-data.js` | the data file, 2026-12-22 | trimmed to stories 1-3 and one contributor bio; re-serialised compact |
| `robots-site.txt` | `dadd-initiative.org/robots.txt` | verbatim |
| `tiny.pdf` | synthetic (Pillow) | one blank page, not from the source |

## 9. Downloads (phase 3)
Allowed (`dadd: True`): CC BY-SA / BY-NC-SA, household non-commercial use.
