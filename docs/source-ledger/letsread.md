# Let's Read ledger

Built (P2f-4, 2026-12-23). Every host was read with `curl` and the User-Agent
`OneShelf/2 (self-hosted reader; https://github.com/IPurplel/oneshelf-v2)` (the owner allowed
`www.letsreadasia.org` on 2026-12-23). An earlier attempt the same day stopped at a gate because the host could
not be reached; that is superseded.

## 1. Identity and hosts
- Source id `letsread`, homepage `https://www.letsreadasia.org/`. Operator: The Asia Foundation.
- `www.letsreadasia.org` (class `api`): the public JSON API the site's own pages call.
- `storage.googleapis.com` (class `files`): covers and EPUB files, only under `/lets-read-asia/` and
  `/lets-read-dev.appspot.com/`.
- Never contacted: the bare `letsreadasia.org` (the site's script names it as the API host, but per the round-5
  research its robots.txt redirects to `www`, which the robots gate treats as disallow-all; the same paths
  answer on `www`), `lh3.googleusercontent.com` and `letsread-images.hamropatro.com` (image resizers named in
  the JSON), `analytics.letsreadasia.org`.

## 2. robots.txt per path
| host | answer (2026-12-23) | verdict |
|---|---|---|
| `www.letsreadasia.org` | HTTP 200 `text/html`: the site's own app page, no robots file, not a challenge | no rules (the robots gate allows) |
| `storage.googleapis.com` | HTTP 404 `NoSuchBucket` | no rules |

| path | used for |
|---|---|
| `/api/book/elastic/search/?searchText=&lId=&limit=20&cursor=` | search |
| `/api/v5/book/preview/language/{lid}/book/{masterBookId}?signLanguage=false` | work, catalog, book_file |
| `storage.googleapis.com/lets-read-asia/...` | covers, EPUB |

## 3. Terms (`/termsandcondition`, text taken from the page's script, read 2026-12-23)
- 1: "Access to the storybooks on the Platform is free and does not require registration or login."
- 4.1: "By using the Platform you agree to abide by all copyright notices, trademark rules, and any other
  restrictions set forth."
- Uploads: "a Creative Commons Attribution 4.0 license ... unless a different license is stated for the work".
- No clause on automated access, scraping or bulk use found. No published rate limit.

Licence is per book (`license`, for example `CC-BY-NC-4.0`). It is shown with the authors, illustrators,
publisher and editors in the work description, and the EPUB carries its own attribution page.

## 4. Limits
None published. Ours: `api` 1 request/s, burst 3, 1 connection; `files` 2/s, burst 8, 2 connections.

## 5. Capabilities and behaviour
- `search`: the site's catalogue search, one request per profile language the source has (3 at most). 20 per
  page (`limit=3` answered HTTP 500). `cursor` is the number of pages already read; it is null on the last
  page. An empty query is not sent. English alone had 1317 books.
- No `latest`: books carry `createdDate`, but the search lists them in another order and ignores
  `sort=createdDate&sortBy=createdDate&order=desc` (one request, 2026-12-23: same 20 books in the same order,
  not sorted by date). Newest-first would need a walk of the whole catalogue (1,317 English books, 20 a page).
- `work`, `catalog`: the book preview; a book in one language is one work with one unit. A book without an
  EPUB is shown as external. An unknown book answers 404.
- `book_file`: the EPUB named by the preview (English sample 18 MB, Urdu 12 MB, with embedded fonts that the
  reader drops). Both real files were parsed by `reader/epub.py` (Urdu comes out right-to-left).
- `resolve_url`: `/book/<uuid>?bookLang=<id>`. Links with a title slug are not resolved.
- Languages: 57 codes with their Let's Read ids are a table in `sources/letsread.py`, from
  `/api/language/by_type`. Left out: sign languages, languages with no books, entries without a usable ISO
  code, and the smaller of two ids for one code (S'gaw Karen scripts, Binol-anon, one Tok Pisin). Dari is
  filed under `fa`. **No Arabic.** A new language needs a new table row.

## 6. Fixture provenance (`backend/tests/fixtures/sources/letsread/`, recorded 2026-12-23)
Recorded responses, trimmed: `tags` emptied, `availableLanguages` and `nonMasterMetaDatas` cut to 2, `pages`
cut to 2, book lists cut to 1 or 2 entries, the cursor set to match.
- `search-en-p1.json`, `search-en-last.json` (`cursor=65`), `search-en-grumpy.json`, `search-ur.json`,
  `search-empty.json`, `preview-en.json`.
- `book.epub`: made from the real EPUB of "The Grumpy Tree" (CC BY-NC 4.0, illustrator Clarence Dass): its
  package, table of contents, cover, one story page and attribution page; fonts and other pages dropped and the
  two pictures replaced by a 1x1 JPEG (`cover.jpg` is the same pixel).

## 7. Live bench numbers
Not measured: `tests/live/test_live_letsread.py` runs on the home server (the build session has no direct DNS).

## 8. Open items
- Run the live test on the home server.
- The API is undocumented and may change.

## 9. Downloads
Allowed (`defaults` download policy): each book is under a Creative Commons licence.
