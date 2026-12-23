# Arabic Collections Online (ACO) ledger

Status: **implemented (P2b-3, 2026-12-20); fixtures recorded 2026-12-20 with the Firecrawl scrape tool** (the
cloud sandbox cannot reach `*.dlib.nyu.edu` with curl). Live verification on the home server pending
(`tests/live/test_live_aco.py`).

## 1. Identity and hosts
- Source id `aco`, module `backend/oneshelf/sources/aco.py`, homepage `https://aco.dlib.nyu.edu/`. Operator: NYU
  Libraries / NYU Abu Dhabi with partner libraries (Princeton, Columbia, AUB, NYU, ...). Public-domain Arabic
  books. Unrated; content type `book`; language `ar`; reading direction `rtl`.
- Hosts (`defaults.ACO_HOSTS`): `aco.dlib.nyu.edu`, `mc.dlib.nyu.edu`.

| class | matches | budget |
|---|---|---|
| `site` | `aco.dlib.nyu.edu` | 0.5 req/s, burst 2, concurrency 2 |
| `files` | `mc.dlib.nyu.edu` | 0.2 req/s, burst 1, concurrency 1 |

No published rate limit was found; the budgets are conservative defaults.

## 2. robots.txt (read 2026-12-20 with Firecrawl, live fetch `maxAge 0`)
- `https://aco.dlib.nyu.edu/robots.txt`: `User-agent: *` / `Disallow:` (empty: everything allowed).
- `https://mc.dlib.nyu.edu/robots.txt` (answered over **https**, HTTP 200): `User-agent: *` /
  `Disallow: /files/nyupress/pdfs/*.pdf`. Our path `/files/books/{id}/{id}_lo.pdf` is not matched. No Crawl-delay.
  Fixtures `robots-aco.txt` / `robots-mc.txt` are these two files.

| path we request | capability | verdict |
|---|---|---|
| `aco.dlib.nyu.edu/search?q={q}[&page={p}]` | search, work, catalogue | allowed |
| `mc.dlib.nyu.edu/files/books/{id}/{id}_lo.pdf` | book_file | allowed (only `/files/nyupress/pdfs/*.pdf` is disallowed) |

## 3. https for the file host (step 0)
The site's links are `http://mc.dlib.nyu.edu/files/books/...`. The egress policy allows https only, so the
adapter rewrites them to `https://` after checking host and path. `https://mc.dlib.nyu.edu/robots.txt` answered
200 on 2026-12-20, so the host serves https. The PDF itself over https is verified by the live test on the home
server (not fetched from the cloud: 12 MB+ files). If the live test shows https PDF refused, stop and report;
the policy is not loosened.

## 4. Capabilities verified (against the fixtures)
- `search(q, page)`: `GET /search?q={q}` (page 1) or `&page={p}` (10 items per page). Cards are
  `.item-list > .item`: English column `.flexcol[dir=ltr]` (`.md_title a` -> `/book/{id}/1`, `.md_author`,
  `a.md_publisher`, `.md_pubdate`, `.md_provider`), a thumbnail column with `a.pdf-button` (`_lo.pdf`, `_hi.pdf`),
  Arabic column `.flexcol[dir=rtl]` (`.md_title a`, `.md_author`). Listing title = Arabic title, English title
  as the alternative title, Arabic author preferred; trailing ISBD punctuation (` :`, `/`, `.`) stripped; text
  normalised to NFC (the site serves decomposed transliteration). Total in `.resultsnum .numfound`; `next_page`
  only from `a[rel=next]` whose `page` is p+1. Key regex `^[a-z]+_aco\d{6}$` (ids seen: `princeton_aco000379`,
  `nyu_aco000602`, `aub_aco001061`, `columbia_aco001719`).
- `get_work` / `list_units`: the book page `/book/{id}/1` is a JavaScript viewer shell (title tag with the
  transliterated title only, no author, no PDF link), so metadata comes from `GET /search?q={id}`, which returned
  exactly the one item (`numfound` 1) for `princeton_aco000379`. Results are cached 10 min so work + units +
  book_file cost one request. An id the search does not return -> `not_found`.
- One unit (`one_shot`): `available` when the card has the `_lo.pdf` link, else `external` to the book page.
- `book_file` -> `https://mc.dlib.nyu.edu/files/books/{id}/{id}_lo.pdf`; `fetch_book` accepts only that exact
  https URL (no port, query, other path, hi-res or `/files/nyupress/`) and requires the `%PDF-` magic.
- The high-resolution PDF (`_hi.pdf`, 79 MB in the sample) is never used. No cover images (the listing has none).
- No `latest` list (checked 2026-12-23). The search page has a sort menu (`select#sort-select-el`) with a
  "Recently added / وضِعت مؤخراً" option (`value="ds_created"`, `data-sort-dir="desc"`), but a script turns the choice
  into the request, and the scripts were removed from the fixtures, so the query parameters it sends are not
  recorded. robots.txt would allow `/search` with any query; what is missing is a recorded request and answer. To
  add `latest`: capture one sorted search on the home server (URL and HTML) as a fixture, then reuse
  `_parse_items`.

## 5. Fixtures (`backend/tests/fixtures/sources/aco/`)
| file | URL | captured | notes |
|---|---|---|---|
| `search_lisan.html` | `https://aco.dlib.nyu.edu/search?q=لسان` | 2026-12-20 | trimmed to 3 of 10 cards, scripts/styles removed; numfound 93, `rel=next` -> page=2 |
| `search_by_id.html` | `https://aco.dlib.nyu.edu/search?q=princeton_aco000379` | 2026-12-20 | 1 card, scripts/styles removed |
| `robots-aco.txt`, `robots-mc.txt` | the two robots.txt URLs | 2026-12-20 | verbatim |
The book page `https://aco.dlib.nyu.edu/book/princeton_aco000379/1` was captured but not kept (viewer shell).
