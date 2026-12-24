# 365tomorrows ledger

## 1. Identity and hosts
- Source id `tomorrows`; https://365tomorrows.com/ ; a daily flash science-fiction story since August 2005, run by
  the 365tomorrows team (staff writers and reader submissions).
- One host, `365tomorrows.com` (host class `site`). `www.` is not requested. Pictures (served from a CDN) are
  never requested.
- "What belongs": fiction, so yes. Not a religious source.

## 2. robots.txt and licence

`https://365tomorrows.com/robots.txt`, fetched 2026-12-24, HTTP 200, `text/plain; charset=utf-8`, verbatim:

```
Crawl-delay: 10
# START YOAST BLOCK
# ---------------------------
User-agent: *
Disallow:

Sitemap: https://365tomorrows.com/sitemap_index.xml
# ---------------------------
# END YOAST BLOCK
```

We match `*`. Nothing is disallowed. `Crawl-delay: 10` stands above the group line, where a parser may ignore it,
so the host class itself declares one request per 10 s.

| Path | Verdict | Needed for |
|---|---|---|
| `/sitemap_index.xml`, `/post-sitemap*.xml` | allowed | search index |
| `/feed/` | allowed | latest |
| `/{yyyy}/{mm}/`, `/{yyyy}/{mm}/page/{n}/` | allowed | catalogue (stories of a month) |
| `/{yyyy}/{mm}/{dd}/{slug}/` | allowed | book_file |

**Not used, although robots allows them:** the site answers every address with a query string with a `301` to
the same address over plain `http` without the query. Seen 2026-12-24 for `/wp-json/wp/v2/posts?per_page=3`,
`/?s=seagulls&feed=rss2` and `/2020/03/feed/?paged=4`; `/search/seagulls/feed/rss2/` also answers `301`. So the
WordPress REST API, the site's own search and feed paging are not available, and we do not look for another way in.

Licence, from the footer of the home page (fetched 2026-12-24):

> This work is licensed under a Creative Commons Attribution-NonCommercial-NoDerivs 3.0 License

(linking to `http://creativecommons.org/licenses/by-nc-nd/3.0/`). The submission page (`/submission/`) says
authors keep ownership of their stories and give the site the right to publish them "provided that authorial
credit is given in every instance of reproduction". The pages read show no terms page and no term against
automated reading.

How we meet the licence: non-commercial household use; the story's words and markup are kept as written (only
scripts, forms, embeds, pictures and attributes are left out, and a link keeps its text); the author's own
"Author: ..." line stays; a second page of each EPUB gives title, author, source address and licence.

## 3. Limits and budgets
- Published: `Crawl-delay: 10`. No other rate limit found.
- `TOMORROWS_CLASSES`: rate 0.1/s, burst 1, concurrency 1.
- Cost: the title index is 1 + one request per post sitemap (about 9, roughly 90 s, BACKGROUND, rebuilt after
  7 days); a month's story list is about 7 requests (about 1 minute, shown page by page); opening a story is 1.

## 4. Required headers
- Only our honest User-Agent and `Accept`.

## 5. Capabilities verified (live, curl, 2026-12-24)
- latest: `/feed/` has 10 items with title, link and an excerpt (no full text).
- catalogue: `/2026/11/` has 5 stories with title, author line and full text, and an "Older Entries" link to
  `/2026/11/page/2/`; `/2026/11/page/6/` has 5 and no older link.
- book_file: `/2026/12/23/emissary/` has `h1.entry-title` and `div.entry-content`.
- search: `post-sitemap8.xml` has 769 `<url>` entries with the date and slug of each story. The sitemaps carry
  no titles or authors: **search matches the words of a story's address and month names; authors cannot be
  searched.** Titles in search results are made from the slug; the story list and the book show the real ones.
- Not verified live: `post-sitemap.xml` to `post-sitemap7.xml` were not opened; the adapter itself has not run
  against the site.

## 6. Fixture provenance
All under `backend/tests/fixtures/sources/tomorrows/`, fetched 2026-12-24, trimmed; story text CC BY-NC-ND 3.0,
short excerpts for parser tests.

| File | From | Trimmed to |
|---|---|---|
| `sitemap_index.xml` | `/sitemap_index.xml` | 4 of 12 entries |
| `post-sitemap8.xml` | `/post-sitemap8.xml` | first 2 and last 8 entries |
| `feed.xml` | `/feed/` | first 4 items, excerpts shortened |
| `month_2026_11_p1.html` | `/2026/11/` | first 3 stories, 2 paragraphs each, the pager |
| `month_2026_11_p6.html` | `/2026/11/page/6/` (served in tests as page 2) | first 2 stories, 2 paragraphs each, the pager |
| `story_emissary.html` | `/2026/12/23/emissary/` | the article, first 3 and last paragraph |

## 7. Live bench numbers
- Not run (home server).

## 8. Open items
- Author search would need every month's pages (about 1,800 requests, five hours at the crawl delay); not built.

## 9. Downloads (phase 3)
- Allowed: CC BY-NC-ND 3.0 permits verbatim non-commercial copies with credit.
