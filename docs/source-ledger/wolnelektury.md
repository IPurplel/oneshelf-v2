# Wolne Lektury ledger

## 1. Identity and hosts
- Source id `wolnelektury`, https://wolnelektury.pl/, a free online library of Polish literature and school reading.
- One host: `wolnelektury.pl` (host class `site`): API under `/api/`, EPUB files and covers under `/media/`.
  Records also list audiobooks on `wolnelektury.s3.waw.io.cloud.ovh.net`; OneShelf never requests that host.

## 2. robots.txt per path
- `https://wolnelektury.pl/robots.txt`, read 2026-12-23 through WebFetch (stored copy of 2026-12-22 22:30 UTC). The tool
  returned a summary, not the verbatim file: one group for all agents, disallowing `/czekaj/`,
  `/lesmianator/lektura/`, `/lesmianator/polka/`, `/lesmianator/wiersz/` (that exact path), `/szukaj/`,
  `/uzytkownik/`, `/zegar/`, `/katalog/custompdf/`, `/przypisy/`. No Crawl-delay reported. HTTP status and content
  type not seen. The app's robots gate reads the real file before the first request.

| Path we request | Verdict | Capability |
|---|---|---|
| `/api/books/?format=json` | allowed | search |
| `/api/books/<slug>/?format=json` | allowed | work, catalog, book_file |
| `/media/book/epub/<slug>.epub` | allowed | book_file |
| `/media/…` (cover images) | allowed | covers |

`/szukaj/` and `/katalog/` are never requested. `/katalog/lektura/<slug>/` appears only as the link to the book's
page on the source and as a pasted URL the adapter reads locally.

## 3. Limits, licence and terms
- No published rate limit found. Budgets (our own): `api` (everything but `/media/`) 1 req/s, burst 3,
  concurrency 2; `media` (covers, EPUBs) 1 req/s, burst 4, concurrency 2. The book list is saved to
  `<data>/sources/wolnelektury_books.json` and downloaded again only when older than 7 days
  (`WOLNELEKTURY_LIST_MAX_AGE_S`), in the background; after a failed read the saved list is kept and the next
  try waits 10 minutes (`WOLNELEKTURY_LIST_RETRY_S`). A book's record
  is kept 10 minutes (`WOLNELEKTURY_DETAIL_TTL_S`, at most 128) and serves the work, its unit and its file link.
- Terms, https://wolnelektury.pl/info/zasady-wykorzystania/ (WebFetch, 2026-12-23): "Na Wolnych Lekturach
  udostępnione są utwory znajdujące się w domenie publicznej lub na wolnej licencji"; adaptations "musisz zachować
  warunki wolnej licencji"; for hosting files elsewhere "wykorzystaj nasze API"; credit "autora i tytuł oryginału"
  and "Książka pochodzi z serwisu Wolne Lektury"; books may not be offered "na platformach ograniczających prawo do
  kopiowania lub pobierania treści czytelnikom". The WebFetch answer reported nothing on automated access.
- The EPUB is stored and served unaltered; the source is credited in the app's attribution line.
- Records with `preview: true` (early access for supporters) are shown as external and never fetched.

## 4. Required headers
- Honest OneShelf User-Agent and `Accept` only. No Referer, Cookie, `Sec-*` or client hints. No key or login.

## 5. Capabilities verified
- search: the list, 2026-12-23 through Firecrawl (basic proxy): 7693 records, about 5.1 MB of JSON (under the
  10 MiB response cap). Fields used: `slug`, `title`, `author`, `simple_thumb`. The list names no language, so
  results are labelled `pl`; the work record gives the real `language`.
- work / catalog: records `pan-tadeusz`, `antygona`, `fraszki-ksiegi-pierwsze` (a collection: 101 `children`, its
  own `epub`), 2026-12-23. Fields used: `title`, `language`, `authors`, `translators`, `kinds`, `genres`, `epochs`,
  `preview`, `epub`, `simple_thumb`, `cover`.
- book_file download and cover download: not verified (the build proxy refuses the host). Run
  `tests/live/test_live_wolnelektury.py` on the home server.

## 6. Fixture provenance (`backend/tests/fixtures/sources/wolnelektury/`, all read 2026-12-23)
- `books.json`: 9 records copied from `/api/books/?format=json`, otherwise unchanged.
- `book-antygona.json`: `/api/books/antygona/?format=json`, hand-trimmed (audio, other formats, ISBNs and taxonomy
  links removed).
- `book-fraszki-ksiegi-pierwsze.json`: `/api/books/fraszki-ksiegi-pierwsze/?format=json`, `children` cut to 2.

## 7. Live bench numbers
- Not measured.

## 8. Open items
- Run the live test on the home server (robots gate, EPUB and cover download).
- Audiobooks are not offered (the app has no audio).

## 9. Downloads (phase 3)
- Allowed: public domain or CC BY-SA 4.0, and the terms describe reuse of the files through the API.

## Home-server finding (2026-12-23)
The list's `simple_thumb` links (`/media/book/cover_api_thumb/…`) answer 404 on the site. List covers now use the
list's relative `cover` (`/media/book/cover/<slug>.jpg`), the same file the detail API names, which works.

## Home-server finding: slow book details and first search (2026-12-23)
Reasoned from the code (the host is not reachable from the build machine); not yet re-measured.
- One class at 0.5 req/s with one slot carried the API, the covers and the EPUBs. A results page queues up to 12
  covers (the first 6 at the same priority as a details read), so the record waited about 2 s behind each one.
  Covers and files now have their own class.
- Work, unit list and file link each read the record again. One read now serves all three.
- The work page preferred `simple_thumb` over `cover`, so opening a book fetched a second picture before the
  details were saved. It now uses `cover`, the one the list shows.
- The first search after a start still waits for the ~5 MB list (the list is memory only).
- No `latest` list: the book list carries no date and no documented order. `full_sort_key` ends in `$<number>`,
  which looks like a record id, but that is a guess and is not used.

## Home-server finding: first search after a restart took 37.4 s (2026-12-24; 13 s the day before)
- Cause: the list was kept in memory only, so every start downloaded ~5 MB before the first search answered.
- Now: the list is saved (atomic file) and a cold search answers from it with no request. With no saved list yet
  (first run) the search answers `catalog_building` and the download runs in a background thread.
- Request count, from the code: one `GET /api/books/` plus, on the host's first contact, `robots.txt`; both in
  `api` (1 req/s, burst 3), so our governor adds no delay unless other API reads have just used the burst. The time
  is therefore most likely the site's own answer and transfer; a request that times out (30 s without data) is
  retried, up to 3 attempts, which could also explain 37 s. Neither was verified (the host is not reachable from
  the build machine). The server log now records "N books read in T s".
