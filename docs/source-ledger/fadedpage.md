# Faded Page ledger

Status: **implemented (P2d-4, 2026-12-22).** Page fixtures are trimmed real captures; the EPUB fixture is synthetic
and **no real EPUB download has been verified** (section 5). Live check: `tests/live/test_live_fadedpage.py`.

## 1. Identity and hosts
- Source id `fadedpage`, package `backend/oneshelf/sources/fadedpage/`, homepage `https://www.fadedpage.com/`.
  Operated with Distributed Proofreaders Canada. Content type `book`, format EPUB; mostly English, some French and
  other languages. Unrated.
- Host (`defaults.FADEDPAGE_HOSTS`): `www.fadedpage.com` only. Class `site`: 0.5 req/s, burst 2, concurrency 1.

## 2. robots.txt and terms
`https://www.fadedpage.com/robots.txt`, HTTP 200, `text/plain`, read 2026-12-22 (Firecrawl, basic proxy), whole file
(copy: `tests/fixtures/sources/fadedpage/robots.txt`):

```
User-agent: *
Disallow: /admin
Disallow: /phpmyadminsecure
Disallow: /phpBB3
Disallow: /uploads
Disallow: /csearc2.php
```

| path we request | capability | verdict |
|---|---|---|
| `/allbooks.php[?range=N&n=TOTAL]` | search (local index) | allowed |
| `/showbook.php?pid=` | work, catalog, book_file | allowed |
| `/link.php?file=<pid>.epub` | book_file | allowed |
| `/books/<pid>/cover.jpg`, `cover-small.jpg` | cover | allowed |
| `/recentbooks.php` | latest | allowed |
| `/csearc2.php` | (site search) | **disallowed: never requested** |

No Crawl-delay. `csearch.php` links on the pages are read as text only and never requested.

Terms: no separate terms page was found (research round 4, 2026-12-22). Each book page says: "This book is in the
public domain in Canada, and is made available to you DRM-free.  You may do whatever you like with this book, but
mostly we hope you will read it."

**Legal note for the owner:** public domain in Canada is not public domain everywhere; some authors are still
protected elsewhere (for example in the US or EU). The attribution shown in the app keeps "public domain in Canada".

## 3. Limits
No published rate limit. Budget 0.5 req/s (`FADEDPAGE_CLASSES`). One index build = one request per 250 books
(9,237 books on 2026-12-22 = 37 requests), at BACKGROUND priority, at most weekly
(`FADEDPAGE_CATALOG_MAX_AGE_S`), and no sooner than 300 s after a failed one.

## 4. Headers
The honest OneShelf User-Agent and `Accept`. No cookie, token or referer. The site's pages load reCAPTCHA for their
suggestion and error forms; the adapter submits no form and runs no script.

## 5. Capabilities
- search: local SQLite index of the list (title, author, year not kept); every word must occur in title or author,
  title matches first, 20 per page. The list has no language column, so search results carry no language.
- work: title, author, description, language (the page names it only when not English), cover.
- latest: `/recentbooks.php`, the fragment the home page's jQuery loads into `div.result-container` as "Latest
  Additions" (the raw home page has no book table; about thirty books, newest posted first, with
  `cover-small.jpg`); one request per results page, cached by the service. `allbooks.php` is ordered by author, so
  the index cannot answer this.
- search result covers: `/books/<pid>/cover.jpg` is filled in without a request (seen on every book page and latest
  entry looked at; not guaranteed for every book, a missing one shows the placeholder).
  A book without that file costs one request; the "not found" is then remembered for
  `FADEDPAGE_COVER_MISSING_TTL_S` (a day, in memory).
- catalog: one `one_shot` unit; `external` when the page has no EPUB link.
- book_file: the page's `link.php?file=<pid>.epub` link. **Not verified:** the link was seen on two real pages but
  the file itself was never fetched (the build sandbox cannot reach the host). Whether it answers directly or
  redirects, and that the body starts `PK`, is checked by the live test on the home server. A redirect off
  `www.fadedpage.com` would be refused by the egress policy.

## 6. Fixture provenance (`backend/tests/fixtures/sources/fadedpage/`)
All captured 2026-12-22 with Firecrawl (rendered HTML, except `recentbooks.html`).
- `allbooks_1.html`, `allbooks_2.html`: eight real rows of `allbooks.php` split into two pages; the total (8), the
  page size (4) and the range links are rewritten.
- `showbook_20140519.html`, `showbook_20220141.html`: `showbook.php?pid=`; kept from the title to the licence
  lines; scripts, injected reCAPTCHA markup, the author biography, the Kindle form and one long tooltip removed.
- `robots.txt`: as above (read again 2026-12-22 before adding latest: unchanged).
- `recentbooks.html`: the raw response of `recentbooks.php` (Firecrawl `rawHtml`, basic proxy, HTTP 200,
  `text/html; charset=UTF-8`; `robots.txt` read just before, unchanged), cut to the first five books and one with a
  pseudonym; markup of each kept as received.
- `book.epub`: synthetic minimal EPUB written for the tests; not from the site.

## 7. Live bench numbers
Pending (home server).

## 8. Open items
- Owner: accept the "public domain in Canada" note (section 2) for the household's country.
- Home server: run the live test and record the index build time, book count and EPUB answer here.

## 9. Downloads (phase 3)
Allowed (`SOURCE_DOWNLOADS_ALLOWED`): DRM-free files the site offers for download, with the licence line above.
