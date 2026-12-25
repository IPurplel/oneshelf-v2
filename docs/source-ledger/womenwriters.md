# A Celebration of Women Writers ledger

Status: **removed (2026-12-24)**. From the home server, `digital.library.upenn.edu` answers the app's httpx client
with a WAF block page ("Web Page Blocked!", HTTP 500 on robots.txt) while curl gets 200. A block page is a refusal,
and we do not change our client to look like another one. The sections below are what was true when it was built
(cloud, curl). What people saved from it stays (see `docs/source-ledger.md`, "What belongs"); do not add it back.

## 1. Identity and hosts
- Source id `womenwriters`, https://digital.library.upenn.edu/women/, edited by Mary Mark Ockerbloom: the
  project's own online editions of books by and about women.
- One host: `digital.library.upenn.edu` (host class `site`). Links out of the site (HathiTrust, Gutenberg,
  archive.org, onlinebooks.library.upenn.edu) are never requested.
- What belongs: a general library of literature, travel, memoir and history. Religious and children's books are
  not listed (section 5).

## 2. robots.txt
- https://digital.library.upenn.edu/robots.txt, 2026-12-24, HTTP 200 `text/plain`, verbatim:

```
User-agent: *
Crawl-delay: 5
```

- Nothing is disallowed. Paths requested: `/women/wr-copy.html`, `/women/wr-type.html`,
  `/women/wr-LCSUB.html` (index), `/women/{folder}/{page}.html` (a book). Crawl-delay 5 is honoured: 0.2
  request per second, burst 1, one at a time.

## 3. Licence and terms (read 2026-12-24)
- There is no terms-of-use page. `wr-copy.html`, verbatim:

> The following editions of on-line books have been created by A Celebration of Women Writers. For each book,
> the copyright status in the United States of America has been determined based on its publication history.
> Each book fits one of the following categories: Copyright expired (works published before 1927), Copyright
> not renewed (works published after 1926 but not renewed), or Reproduced with permission (works published
> after 1926 and still under copyright). All books on the Celebration website are either in the public domain
> due to expiration or non-renewal of their original copyrights, or they are under copyright and have been
> reproduced with permission of their authors.

- `wr-mine.html`: "The following digital editions have been created by the Celebration of Women Writers
  project. You are welcome to link the them."
- `credits.html`: "The Celebration of Women Writers listing is subject to copyright by Mary Mark, 1994-2026."
  This is about the directory of writers, which the app does not copy; it keeps a private title and author index
  of the books it can open, on the household's own server.
- Only the "Copyright expired" group is used, and of it only lines whose earliest year is 1926 or before (the
  group holds a few later ones). "Copyright not renewed" and "with permission" are never taken.

## 4. Required headers and limits
- None asked. Our honest User-Agent only. No published limit beyond Crawl-delay 5.

## 5. What is listed (2026-12-24: 254 of 401 books in the group)
- Left out: the categories Children's poetry, Counting-out rhymes, Fables, Fairy tales, Juvenile fiction,
  literature and poetry, Nursery rhymes and Spiritual life; subject headings and titles that say children's or
  religious (`WOMENWRITERS_SKIP_SUBJECTS`, `_TITLES`); a list of children's books the site files elsewhere
  (`WOMENWRITERS_SKIP_BOOKS`); books with no category; and the Congress of Women (hundreds of pages).
- If `wr-type.html` no longer names "Juvenile fiction", or the subject list is empty, the index is not built.

## 6. Capabilities
- search, work, catalog, book_file (EPUB). Not offered: latest, covers, pages.
- A book is its page plus the `.html` pages of the same folder it links to (chapters, further volumes), at most
  80 pages and 8 MB of HTML; a dead link or a page of pictures among them is skipped. A long multi-page book
  takes minutes to open the first time (5 s a page; the longest, "Canadian Poets", about five minutes).
- Pages named by their page number (`29.html`, `261.html`) are put in that order, whatever links to them first.
- All 254 books were built and validated on 2026-12-24. Ten of them have more than one page.
- The EPUB keeps the text and plain markup. Scripts, forms, attributes, links and pictures are left out
  (pictures would each cost a request); footnote links become plain text.

## 7. Fixtures (`backend/tests/fixtures/sources/womenwriters/`, fetched 2026-12-24)
- `wr-copy.html`, `wr-type.html`, `wr-LCSUB.html`: the real lists cut down to 12 books.
- `france.html`, `howe-I.html`: two real book pages with the text cut short.
- `howe-II.html`: written by hand (a second volume page).

## 9. Downloads (phase 3)
- Allowed by default: public domain in the United States.
