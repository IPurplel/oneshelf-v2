# Internet Archive ledger

Status: **implemented (P2b-1, 2026-12-20).** API shapes and robots verified from the cloud sandbox with curl
(archive.org is reachable; `*.us.archive.org` data nodes are not, robots of a node read through Firecrawl).
Live test `tests/live/test_live_archive.py` (home server) still to run.

## 1. Identity and hosts
- Source id `archive`, module `backend/oneshelf/sources/archive.py`, homepage `https://archive.org/`. Operator:
  Internet Archive. Unrated. Content type `book`, languages `ar`, `en`, format PDF (rendered server-side).
- Hosts (`defaults.ARCHIVE_HOSTS`): `archive.org`, `*.us.archive.org` (download redirect target, e.g.
  `ia800407.us.archive.org`).

| class | matches | budget |
|---|---|---|
| `api` | `archive.org` except `/download/`, `/services/img/` | 1 req/s, burst 2, concurrency 2 |
| `covers` | `archive.org/services/img/` | 2 req/s, burst 4, concurrency 2 |
| `download` | `archive.org/download/` | 0.5 req/s, burst 1, concurrency 1 |
| `files` | `*.us.archive.org` (after the redirect) | 0.5 req/s, burst 1, concurrency 1 |

## 2. robots.txt per path
- `https://archive.org/robots.txt` (curl, 2026-12-20): `User-agent: *` / `Disallow: /control/` /
  `Disallow: /report/`; Sitemap line only. No Crawl-delay. OneShelf matches `*`.
- `https://ia800407.us.archive.org/robots.txt` (Firecrawl scrape, 2026-12-20): HTTP 404 = no restrictions. The
  adapter's robots gate re-reads it per data node at runtime; a node that disallows makes the book unreadable
  (tested).

| path we request | capability | verdict |
|---|---|---|
| `/advancedsearch.php?...` | search, latest | allowed |
| `/metadata/{id}` | work, catalogue | allowed |
| `/services/img/{id}` | covers | allowed |
| `/download/{id}/{file}` (302 to a data node) | book_file | allowed; node robots 404 |

## 3. Limits and budgets
No published numeric limit. Budgets above are conservative. One search = one request; one book = one metadata
request (cached 300 s in the adapter, shared by work, catalogue and file) + one download.

## 4. Search query (verified with curl, 2026-12-20)
```
GET https://archive.org/advancedsearch.php?q={q}&fl[]=identifier&fl[]=title&fl[]=creator&fl[]=language
    &fl[]=licenseurl&fl[]=description&rows=24&page={p}&output=json
q = ("w1" AND "w2") AND mediatype:texts
    AND (licenseurl:*creativecommons.org* OR licenseurl:*publicdomain*)
    AND NOT collection:(inlibrary OR printdisabled OR lendinglibrary OR internetarchivebooks)
    [AND language:(ara OR eng)]
```
- Wildcard `licenseurl:*creativecommons.org*` works (`mediatype:texts` + licence: 5,450,508 hits; with
  `language:ara`: 36,476). The query with a user term, licence, exclusions and language returned 9 sensible hits.
- User words are each wrapped in double quotes (`"` and `\` removed, max 20 words of 100 chars), joined by
  `AND`: inside quotes `title:x`, `*`, `OR`, `)` have no meaning. The licence, `mediatype` and exclusion clauses
  are always present; the language clause comes from the profile's languages via `ARCHIVE_LANGUAGES`, unknown
  ones ignored, none left = no clause.
- Answer `{"responseHeader":..,"response":{"numFound":N,"start":0,"docs":[..]}}`; `creator` is a string or
  missing, `language` string or list. `next_page` = page+1 while `page*24 < numFound` and page < 40.
  The server rewrites a bare term into `text:` / `text__reviews:` searches (full text, so hits can be loose).

### Latest (2026-12-23, offline only)
```
GET https://archive.org/advancedsearch.php?q={q}&fl[]=identifier&...&fl[]=description
    &sort[]=publicdate%20desc&rows=20&page={p}&output=json
q = mediatype:texts AND (licenseurl:*creativecommons.org* OR licenseurl:*publicdomain*)
    AND NOT collection:(inlibrary OR printdisabled OR lendinglibrary OR internetarchivebooks)
    AND language:(ara OR eng)
```
The search's filters with no query text; the language clause is always both of `ARCHIVE_LANGUAGES` (the source's
languages), sort `defaults.ARCHIVE_LATEST_SORT`, `LATEST_ROW_LIMIT` rows, pages 1..`LATEST_MAX_PAGE`, `api` class,
INTERACTIVE unless a ticket is given. `publicdate desc` is a standard advancedsearch sort field but this exact
request has **not been run live** (the fixture is synthetic); check it on the home server.

## 5. Work, licence re-check, file choice
- `GET /metadata/{id}`: an unknown id answers `{}` (not_found). `metadata.title/creator/description/language/
  licenseurl/collection/date`; `creator`, `collection`, `language` may be string or list; `description` may be HTML
  (converted to text, 2000 chars max).
- **Licence re-checked on every metadata read** (pasted links go through the same path): not found unless
  `licenseurl` contains a pattern of `ARCHIVE_LICENSE_PATTERNS`, `collection` has none of
  `ARCHIVE_EXCLUDED_COLLECTIONS`, and `access-restricted-item` is not `"true"`.
- Reading direction `rtl` when the language is `ara`/`ar`/`Arabic`; `ltr` for other known languages; else `auto`.
- Unit: one `one_shot`; `available` when `files` has a PDF (`format` "Text PDF" or "Image Container PDF", or name
  ending `.pdf`), original before derivative, "Text PDF" before "Image Container PDF"; else `external`
  (link to `/details/{id}`).
- `book_file` = `https://archive.org/download/{id}/{percent-quoted name}` (Arabic and spaces quoted); `fetch_book`
  accepts only that shape (https, host `archive.org`, no port/query, no `..`, ends `.pdf`), follows the
  redirect to the data node through the stack (every hop policy- and robots-checked), requires `%PDF-` magic.
- Cover `https://archive.org/services/img/{id}` (`covers` class).

## 6. Fixtures (`tests/fixtures/sources/archive/`)
- `search.json`: advancedsearch answer for the Arabic query above, curl 2026-12-20, trimmed to 3 docs
  (description of one cut), `numFound` edited to 61 so paging can be tested.
- `metadata.json`: `https://archive.org/metadata/taalam-altadawul-hisham-ramadan`, curl 2026-12-20, trimmed:
  files cut to cover/PDF/text, one synthetic "Image Container PDF" derivative added; `uploader`, `curation`,
  `alternate_locations`, `workable_servers`, `d1`, `d2` removed.
- `latest.json`: **SYNTHETIC** (hand-written to the answer shape of `search.json`, 2026-12-23): two valid docs
  (one Arabic with HTML description, one English with a list language) and one with a bad identifier.
- Refused-item variants (no licence, excluded collection, restricted) are built from this file inside the tests.
- PDF bodies are tiny synthetic `%PDF-` byte strings built in the tests.

## 7. Not verified from the cloud
Real download through the `files` class and its timing (data nodes are blocked here): run the live test.

## Live check 2026-12-22
Downloads redirect to `*.ca.archive.org` data nodes as well as `*.us.archive.org` (dn711305, dn721604, dn790006);
both are allowlisted in the `files` class, and so are `*.eu.archive.org` nodes (dn760105).
