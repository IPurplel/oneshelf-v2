# Mimi & Eunice (`mimieunice`) — source ledger

Adapter: `backend/oneshelf/sources/mimieunice.py`. Kind `comic`, capabilities `search, work, catalog, pages, latest`,
English, LTR. P2i-8. Read 2026-12-24 with curl from the cloud, User-Agent
`OneShelf/2 (self-hosted reader; https://github.com/IPurplel/oneshelf-v2)`.

## 1. Identity, licence, content
https://mimiandeunice.com/, comic strips by Nina Paley. `/about/`, verbatim:

> ♡ Copying is an act of love. Please copy & share.
>
> For lack of a better option, all Mimi & Eunice cartoons are released under Creative Commons Attribution-Share
> Alike, also known as copyleft.
>
> You are free to copy, share, sell, remix, modify, fold, bend, staple, and mutilate Mimi & Eunice but you may not
> prohibit others from doing the same with any resulting copies or “derivative works“.

The licence link is https://creativecommons.org/licenses/by-sa/3.0/. No terms about automated access were found on
the pages read. `SourceInfo.attribution`: "Mimi & Eunice by Nina Paley — CC BY-SA 3.0".

**What belongs:** a comic. Religion and spirituality are among its many topics; it is not a religious collection.
**Content warning:** adult topics (arguments, sex, violence are among the site's categories), and the 23 strips of
November 2018 ("Jenndra Identitty") are polemical cartoons against transgender activism that the author herself
says will be very offensive to some people. The source is unrated (`rating_scheme=None`); the owner can hide it
per profile. The site's newest post is from 2019-09-02.

## 2. robots.txt
`https://mimiandeunice.com/robots.txt`, 200, `text/plain`, stored as the fixture. The whole file:

```
User-agent: *
Disallow: /wp-admin/
Allow: /wp-admin/admin-ajax.php

Sitemap: https://mimiandeunice.com/wp-sitemap.xml
```

| Path | Verdict | Use |
|---|---|---|
| `/wp-sitemap-posts-post-1.xml` | allowed | months (catalog) |
| `/wp-json/wp/v2/posts` | allowed | the images of a month's posts (pages) |
| `/wp-content/uploads/...` | allowed | strips and cover |

No Crawl-delay. `/wp-admin/` is never requested.

## 3. Limits and budgets
No published limit found; no 429 seen. One class `site` (1 req/s, burst 4, concurrency 2), our own choice.

## 4. Headers
Honest User-Agent, `Accept`, and `Referer` (the site) on page images. No Cookie or browser UA.

## 5. Capabilities
- Search: the one work, by the words of its name and its author. No request.
- Units: one per month with posts (28 months, 563 posts on 2026-12-24), from the post sitemap, one request. The
  sitemap holds up to 2,000 posts.
- Pages: the month's posts from the WordPress REST API (`_fields=content`, 100 per request; July 2010 has 115, the
  only month over 100). Each image is the file its link points to (2400 or 1800 px wide PNG; one checked was
  193 KB), else the `<img>` itself. Images on other hosts are left out, each file appears once (one November 2018
  post repeats that month's strips), and the first post's navigation help picture is skipped
  (`MIMIEUNICE_SKIP_IMAGES`). The first post's two character GIFs stay. Some posts have no image (announcements).
- Alt texts and the text under strips are not kept (`PageDescriptor` has no field for them).
- Latest: the one work on page 1, no request. The site has an RSS feed (`/feed/`), but with one work it would not
  change the answer.
- Downloads: allowed (CC BY-SA 3.0).

## 6. Fixtures (`backend/tests/fixtures/sources/mimieunice/`), read 2026-12-24, CC BY-SA 3.0 (Nina Paley)
- `robots.txt` — /robots.txt, verbatim
- `wp-sitemap-posts-post-1.xml` — the post sitemap cut to 8 entries
- `posts-2010-07.json`, `posts-2018-11.json` — the REST answers cut to 3 posts, each body cut to its links and images

## 7. Live bench numbers
Home server, not yet run.

## 8. Open items
Run `ONESHELF_LIVE=1 pytest -m live tests/live/test_live_mimieunice.py` on the home server.
