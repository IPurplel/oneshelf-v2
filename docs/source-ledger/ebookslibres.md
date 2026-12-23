# Ebooks libres et gratuits ledger

Status: **implemented (P2f-6, 2026-12-23), never run against the site.** The build machine could not reach
`www.ebooksgratuits.com` (every TLS handshake was reset, five tries over several minutes; the proxy reported
`ws_closed_mid_exchange`). No request reached the site, so robots.txt was **not read by us**, every fixture is
synthetic, and no real feed or EPUB has been parsed. Run `tests/live/test_live_ebookslibres.py` on the home server
before relying on it.

## 1. Identity and hosts
- Source id `ebookslibres`, package `backend/oneshelf/sources/ebookslibres/`, homepage
  `https://www.ebooksgratuits.com/`. French. Content type `book`, format EPUB. Unrated.
- Host (`defaults.EBOOKSLIBRES_HOSTS`): `www.ebooksgratuits.com` only.

## 2. robots.txt
Not read by us. Research round 4 (`books-other.md` section 3, 2026-12) reported: `User-agent: *` disallows
`/admin/`, `/includes/`, `/newsendbook.php/`; `Crawl-delay: 10`. The robots gate reads the live file at run time
and enforces whatever it says.

| path we request | capability | verdict against the reported lines |
|---|---|---|
| `/opds/index.php`, `/opds/feed.php[?...]` | search, work, catalog (local index) | allowed |
| `/newsendbook.php?id=<n>&format=epub` | book_file | allowed by prefix matching; see below |

**For the owner:** the download script is `/newsendbook.php?...`; the reported rule is `/newsendbook.php/` (with a
slash), which does not match it. One third-party audit read the rule as keeping crawlers away from the download
handler. We never crawl it: it is requested only when a household member opens or downloads that book. If the live
file turns out to disallow it, the gate refuses the download and this source can only search.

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
downloaded.

## 4. Limits
`site`: 0.1 req/s (Crawl-delay 10), burst 1, one at a time. `download` (`/newsendbook.php`): also 4 a minute.
50 different books in any 24 hours for the whole server (`EBOOKSLIBRES_DOWNLOADS_PER_DAY`).
Only a successful download counts. The count is kept in memory and saved to `ebookslibres_downloads.json` beside
the index, in the background and on close; a book open writes nothing to the database.

The catalogue walk starts at `/opds/index.php`, follows navigation entries and `rel="next"` inside `/opds/*.php`
at BACKGROUND priority (never `mode=search`, never a book's "same author" link), commits page by page, resumes
after a failure or restart, and runs again at most weekly. Search answers from what has been read so far. How many
pages a walk takes is not known.

## 5. Headers
The honest OneShelf User-Agent and `Accept`. No cookie, token or referer.

## 6. Fixture provenance (`backend/tests/fixtures/sources/ebookslibres/`)
All **synthetic**, written 2026-12-23. Feed shape modelled on fragments of
`https://www.ebooksgratuits.com/opds/index.php` and `/opds/feed.php` quoted in third-party public repositories, as
returned by GitHub code search (entry ids `details.php?book=N`, `newsendbook.php?id=N&format=epub` acquisition
links, `dcterms:language`, `category`, CDATA `content`, `rel="next"`, `rel="related"` author links). No file was
copied. `book.epub` is a minimal ZIP.

## 7. Open items
- Home server: run the live test; record the robots.txt, the walk's page count, duration and book count (3288 on
  the home page), and that the EPUB answers `PK`.
- Check that the walk reaches the whole catalogue and where "auteur contemporain" is written.
- The catalogue has no cover images that we know of; books show the placeholder.

## 8. Downloads (phase 3)
Allowed (`SOURCE_DOWNLOADS_ALLOWED`): free for non-commercial use; the limits of section 4 apply.
