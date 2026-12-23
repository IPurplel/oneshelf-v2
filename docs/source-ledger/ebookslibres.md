# Ebooks libres et gratuits ledger

Status: **implemented (P2f-6), run on the home server and fixed (P2g, 2026-12-23).** `www.ebooksgratuits.com` often
resets the TLS handshake. From the build machine most tries fail; on 2026-12-23 robots.txt, the OPDS root and the
first releases feed page were read with curl (honest User-Agent, one at a time, more than 10 s apart). Home server:
the walk read 356 of 760 pages in one hour (so a full walk is a little over two hours), stopped once with
"transport failure: tls", and opening a book took 18.7 s.

## 1. Identity and hosts
- Source id `ebookslibres`, package `backend/oneshelf/sources/ebookslibres/`, homepage
  `https://www.ebooksgratuits.com/`. French. Content type `book`, format EPUB. Unrated.
- Host (`defaults.EBOOKSLIBRES_HOSTS`): `www.ebooksgratuits.com` only.

## 2. robots.txt
Read live 2026-12-23, the whole file:

    User-agent: *
    Disallow: /admin/
    Disallow: /includes/
    Disallow: /newsendbook.php/
    Crawl-delay: 10

| path we request | capability | verdict |
|---|---|---|
| `/opds/index.php`, `/opds/feed.php[?...]`, `/opds/authors.php`, `/opds/categories.php` | search, work, catalog, latest | allowed |
| `/newsendbook.php?id=<n>&format=epub` | book_file | allowed: the rule ends in a slash and does not match; see below |

**Download link (decision of the lead on the owner's side, 2026-12-23).** The only EPUB link the real feed gives is
`<link type="application/epub+zip" href="https://www.ebooksgratuits.com/newsendbook.php?id=3543&format=epub"
rel="http://opds-spec.org/acquisition"/>` (the other formats are `mp`, `pdf`, `so` on the same script); there is no
direct EPUB URL. The quoted rule `Disallow: /newsendbook.php/` does not cover it, and the site publishes OPDS for
reading apps, so we use the feed's own acquisition link **only when a person opens or downloads that book**, never
for prefetch or bulk fetching. A source book is a single unit, so the reader has no next unit to prefetch; the walk
never requests it. If the live file changes to cover it, the robots gate refuses the download.

## 3. Terms
Home page, as read by research (quoted again by a search-index copy of `index.php`): "Vous pouvez utiliser nos
ebooks de manière totalement libre, à partir du moment où il s'agit d'une utilisation non commerciale (lorsqu'il y
a la mention « auteur contemporain », le texte n'est pas libre de droit et son utilisation, autre que privée, est
soumise à une demande d'autorisation auprès de l'auteur ou l'éditeur)." The page publishes the OPDS catalogue for
reading software. PD status follows Canadian law (`/droitaut.php`).

Usage notice (`/notice_util.php`), **as reported by a third party, not read by us**: at most 50 books per person
per day, one after another; more than five a minute can get the IP address banned.

Books marked "auteur contemporain" are never indexed as visible: the mark is looked for in the whole entry
(title, author, category, description), and every book listed under a catalogue section whose name says so is
hidden. Where the mark really appears in the feeds is **not verified**. A book that is not in the index is never
downloaded, and the latest list shows only books of the index (a new release appears after the next walk).
A contemporary authors' catalogue page that fails is asked again until it answers, never skipped for an HTTP error.

## 4. Limits
`site`: 0.1 req/s (Crawl-delay 10), burst 1, one at a time. `download` (`/newsendbook.php`): also 4 a minute.
50 different books in any 24 hours for the whole server (`EBOOKSLIBRES_DOWNLOADS_PER_DAY`).
Only a successful download counts. The count is kept in memory and saved to `ebookslibres_downloads.json` beside
the index, in the background and on close; a book open writes nothing to the database.

The catalogue walk starts at `/opds/index.php`, follows navigation entries and `rel="next"` inside `/opds/*.php`
at BACKGROUND priority (never `mode=search`, never a book's "same author" link), commits page by page and runs
again at most weekly. A transport error or 429/503 does not end it: the same page is asked again after
`EBOOKSLIBRES_WALK_BACKOFF_S` (30 s up to 30 min, the last value repeating). A page that still answers an HTTP error
after all of them is skipped (never the root or a contemporary authors' page). A walk a restart cut off resumes at
startup; a never-used source makes no request at boot. A server stop ends the walk without a warning or retry; the
page being read stays pending. Search answers from what has been read so far; until a walk
has completed, a search with no match answers `catalog_building`.

Latest list: one request, `/opds/feed.php` ("Dernières parutions", 100 entries, about 250 KB), cached by the app.

Opening a book: the EPUB request shares the `site` bucket with the walk and with robots.txt, so it can wait up to
one Crawl-delay (10 s) before it is sent; that wait is required. The extra wait that was avoidable is robots.txt on
a cold start (one request, then 10 s): it is now read in the background when a person looks at a book. The 18.7 s
measured on the home server is consistent with these waits plus the transfer; it was not broken down there.

## 5. Headers
The honest OneShelf User-Agent and `Accept`. No cookie, token or referer.

## 6. Fixture provenance (`backend/tests/fixtures/sources/ebookslibres/`)
- `root-real.xml`: real `/opds/index.php`, read 2026-12-23, thumbnail images cut.
- `feed-real.xml`: real `/opds/feed.php`, read 2026-12-23, first 2 of 100 entries, descriptions cut.
- `root.xml`, `recent.xml`, `recent-2.xml`, `genre-contemporain.xml`: **synthetic**, for behaviour no real response
  we read contains (contemporary authors, PDF-only, a small closed catalogue). `book.epub` is a minimal ZIP.

## 7. Open items
- Home server: record a complete walk's duration and book count (the feed says 3288), and that the EPUB answers `PK`.
- Where "auteur contemporain" is written is **not verified**: the releases feed page read contains no such mark,
  and the category and author pages were not read.

## 8. Downloads (phase 3)
Allowed (`SOURCE_DOWNLOADS_ALLOWED`): free for non-commercial use; the limits of section 4 apply.
