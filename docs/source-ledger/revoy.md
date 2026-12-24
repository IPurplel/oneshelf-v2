# David Revoy's comics (`revoy`) — source ledger

Adapter: `backend/oneshelf/sources/revoy.py`. Kind `comic`, capability `pages`, LTR, English. Round p2j (P2j-13).
Researched 2026-12-24 (cloud, curl, honest User-Agent).

## Licence and attribution
Each post carries its own licence line; only CC BY and CC BY-SA posts are used. The footer of a post reads, e.g.
(MiniFantasyTheater, article1192):

> License: "Profit Strategy" by David Revoy − CC-BY-SA 4.0, AI derivation prohibited.

(other comics: `CC-BY 4.0`; "L'héritage en couleur" also says CC BY 3.0 in its body). Licence FAQ
(`/static8/license-faq`): "If the license is not mentioned consider it simply copyrighted and do not reuse on the
short term."

"AI derivation prohibited" (article1178, 2026-10-08) is the author's added moral-right statement:

> I explicitly here prohibit AI generated derivations based on my art: stories, lore, fan-fiction, script, AI
> generated image, renderings, and comics.

It concerns derivatives made with AI; the reader shows the images and makes no derivative (covers are only framed or cut to their top
to shelf shape). The statement is kept in the source's attribution line.

SourceInfo.attribution: "Comics by David Revoy — CC BY 4.0 / CC BY-SA 4.0 (AI derivation prohibited)".
Downloads default on.

## Hosts and robots
Single host `www.davidrevoy.com`. robots.txt (fetched 2026-12-24; an AI-crawler list follows, fully commented
out):

```
User-agent: *
Disallow: /tmp/
Disallow: /tmp/cache/
Disallow: /downloader.php
Disallow: /themes/peppercarrot-theme_v2/cat-avatar-generator.php
Disallow: /plugins/vignette/plxthumbnailer.php
Disallow: */show$
```

| Path | Verdict | Use |
|---|---|---|
| `/tag/webcomic`, `/tag/webcomic/page{n}` | allowed | the post index |
| `/article{id}/{slug}` | allowed | licence line and page images |
| `/data/images/…` | allowed | page images and covers |
| `/plugins/vignette/plxthumbnailer.php` | **disallowed** | listing thumbnails: never fetched; only its `src=` value is read |
| `*/show$` | **disallowed** | comment pages: never fetched |

Terms page (`/static6/terms-of-services-and-privacy`) is a privacy notice (comments, cookies); it sets no rule on
automated reading. No Crawl-delay, no published rate limit. Own budget: 1 req/s, burst 3, concurrency 2.

## What is indexed
The listing shows each post's tags. Kept: posts tagged `cc-by` or `cc-by-sa`. Left out: `peppercarrot` and
`sketch` tags, and any post whose listing image is a Pepper&Carrot file (the episodes and mini comics belong to the
`peppercarrot` source or to Pepper&Carrot). The licence line is checked again on the post page; anything other
than BY / BY-SA (NC, ND, none) is refused as `unavailable`.

On 2026-12-24 (11 listing pages, 130 posts): `mini-fantasy-theater` 84 strips (CC BY-SA 4.0), `short-comics` 4
posts ("Trophy hunting", "L'héritage en couleur", "How my Firefox became a LibreWolf", "Change Ahead!"). No
children's content. The index is one walk of the listing, kept in memory for 6 h.

Language: the posts on this host are English or wordless. French versions of MiniFantasyTheater are linked on
`www.peppercarrot.com`, which this source does not use.

## Keys
Work `source_key` = `mini-fantasy-theater` / `short-comics`. Unit `source_key` = `article{id}/{slug}`.
`resolve_url` accepts `/tag/minifantasytheater` and `/categorie2/webcomics`.

## Fixtures (`backend/tests/fixtures/sources/revoy/`), captured 2026-12-24 via curl, trimmed
- `robots.txt` — /robots.txt (commented list omitted)
- `tag-webcomic-1.html`, `tag-webcomic-2.html` — figures from /tag/webcomic (11 of 130), re-paged as 2 pages
- `article-1192.html`, `article-117.html`, `article-1106.html` — content images and licence footer only
Images in tests are made in the test.

## Open (home server)
Typical first-page time with `scripts/bench_open.py`.
