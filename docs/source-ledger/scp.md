# SCP Foundation ledger

## 1. Identity and hosts
- Source id `scp`, https://scp-wiki.wikidot.com (mirror name scpwiki.com), the collaborative fiction wiki of the
  SCP Foundation: SCP articles and tales. English. Horror and science fiction.
- One host: `scp-wiki.wikidot.com` (class `site`). `scpwiki.com` addresses are recognised when pasted but never
  requested. No pictures, theme files or frames are fetched.

## 2. robots.txt (2026-12-24, HTTP 200, text/plain; matched group `*`)
```
User-agent: *
Disallow: /*/p/*/p/
Disallow: /*/p/*_p/
Disallow: /*_p/*/p/
Disallow: /*_p/*_p/

Sitemap: https://scpwiki.com/sitemap.xml
User-agent: voltron
Disallow: /
```

| Path | Verdict | Used for |
|---|---|---|
| `/scp-series`, `/scp-series-2` … `-10`, `/scp-ex`, `/joke-scps` | allowed | the SCP articles of the index |
| `/system:page-tags/tag/tale`, `…/p/<n>` (one `/p/` only) | allowed | the tales of the index |
| `/system:page-tags/tag/_adult`, `…/p/<n>` | allowed | which works get the stricter rating |
| `/<page name>` | allowed | the text of one work |

No Crawl-delay.

## 3. Licence (https://scp-wiki.wikidot.com/licensing-guide, read 2026-12-24)
> In order for your derivative work to be kosher, you need to do two things:
> 1. Attribute the works that you're using to the wiki and to the specific author, if possible. […]
> 2. Add the Creative Commons Attribution-ShareAlike 3.0 license (or CC-BY-SA for short) to the derived work.

> Share: You can share or repost anything from this site. You can copy-paste entire stories and articles in their
> entirety and repost them to your website. You can include them in any sort of compilations of creepypastas or
> stories.

> […] according to CC any attribution you provide must include: 1. The name of the work referenced. 2. The author's
> name, or whatever they wish to be known as. […] 3. A link back to the source material

> Do not sell anything related to SCP-173's former image, Izumi Kato's Untitled 2004. The image is not released
> under Creative Commons.

How it is met: each book ends with "Licence and credits": title, author (from the page's citation box; "its authors
(see the page history)" when the page has none), the page address, the CC BY-SA 3.0 link, what was changed, and the
page's own citation box. Pictures have their own licences (wiki Image Use Policy), so none is fetched or kept, and
there are no covers. Downloads are allowed (BY-SA).

## 4. Limits and headers
No published limit. The wiki is on shared hosting (Wikidot): one request per 2 s, one at a time. Honest
User-Agent only.

## 5. Capabilities
- search, work, catalog, book_file (EPUB). Not offered: latest, covers, pages.
- Index: 12 list pages, SCP-001's page (its 63 versions, which no list names), the tale tag (70 pages of 100 on 2026-12-24) and the `_adult` tag (3 pages): about 85
  requests, about 3 minutes, again after 30 days. Seen live on 2026-12-24: 998 entries on `scp-series`, 425 on
  `joke-scps`, 69 on `scp-ex`, about 6,900 tales. Series 2 to 9 were not opened (same layout expected; a list with
  no article refuses the build). A build that fails starts over.
- One work is one wiki page, one request. Linked sub-pages (logs, further parts, "offset" variants) are not
  followed. Interactive frames, sound, video and pictures are left out; folded blocks and tabs are written out.
  A page that is only pictures or frames cannot be opened. What the page itself keeps hidden for good (a theme's
  CSS listing, unused template parts, adult warnings the page does not set) is left out.
- Creator is not shown in search (the lists name none); the book credits the author.

## 6. Content rating (the content filter)
The whole source is horror fiction. The content filter knows one scheme, `mangadex`, so (as Black Jack does) every
work carries it: `suggestive` (hidden from a profile limited to "safe"), and `erotica` (hidden by default) for the
pages the wiki itself tags `_adult`. Open item for the lead below.

## 7. Fixtures (`backend/tests/fixtures/sources/scp/`, from pages fetched 2026-12-24, CC BY-SA 3.0)
- `scp-series.html`, `scp-series-10.html`, `scp-ex.html`, `joke-scps.html`: a few real list items each (the hub line
  in `scp-series.html` is shortened by hand).
- `tag-tale-1.html`, `tag-tale-2.html`, `tag-adult-1.html`: a few real list items; the second tale page and the
  pager numbers are made up (two items of page 1 stand in).
- `scp-001.html`: made by hand in the page's layout, two versions.
- `scp-173.html` (by Moto42): the article block as served, with its citation box.
- `intrinsic-motivation.html` (a tale): the article block with most paragraphs cut. Scripts and iframes of the
  served block are kept, to show they are dropped.

## 8. Open items
- Lead/owner: the filter's labels say "MangaDex ratings", but they now also govern `scp` (and `blackjack`). A
  source-neutral label, or a horror setting of its own, needs a contract change.
- A live build and a live book have not been run through the app itself (parsers were run on the downloaded pages).

## 9. Downloads (phase 3)
- Allowed by default: CC BY-SA 3.0, with the credits inside the book.
