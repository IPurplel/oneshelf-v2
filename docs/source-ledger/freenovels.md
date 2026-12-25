# Free Novels ledger

## 1. Identity and hosts
- Source id `freenovels`: novels their authors released under Creative Commons, each from the author's own site.
  A fixed list (`defaults.FREENOVELS_BOOKS`, 8 books); search and the work screen make no request.
- `craphound.com` (Cory Doctorow), class `doctorow`; `www.rudyrucker.com` (Rudy Rucker), class `rucker`.

## 2. robots.txt per path (read 2026-12-24, HTTP 200, stored under the fixtures)
`https://craphound.com/robots.txt`:

```
# robots.txt file for http://www.craphound.com
# comments to doctorow@craphound.com

USER-AGENT: *
ALLOW: /resources.html
ALLOW: /
ALLOW: /apt/
ALLOW: /bomblamp/
ALLOW: /boxingday99/
ALLOW: /crap/
ALLOW: /disneyland/
ALLOW: /fic/listing.html
ALLOW: /gerry/
ALLOW: /gipsicon/
ALLOW: /halloween99/
ALLOW: /hse/
ALLOW: /names/
ALLOW: /nonfic/listing.html
ALLOW: /names/
ALLOW: /nycdec99/
ALLOW: /origami/
ALLOW: /philcon/
ALLOW: /philcon99/
ALLOW: /sanfrandisney/
ALLOW: /thanksgiving/
ALLOW: /wdw99/
ALLOW: /xmastree99/
ALLOW: /eyemodule.html
```

`https://www.rudyrucker.com/robots.txt`:

```
#Hide the folder wwww.rudyrucker.com/kickers
#You can hide more folders with more Disallow lines
#Hide the "page" archives of my blog
User-agent: *
Disallow: /kickers
Disallow: /blog/page
```

| Path requested | Verdict |
|---|---|
| `craphound.com/<book>/<name>.epub` | allowed |
| `www.rudyrucker.com/postsingular/cc_downloads/<name>.epub` | allowed (only `/kickers` and `/blog/page` disallowed) |

No Crawl-delay on either host.

## 3. Limits and budgets
No published limit found. Our own choice per host: 0.2 requests/s, burst 2, one at a time.

## 4. Required headers
None. Our honest User-Agent only.

## 5. Capabilities verified
`search`, `work`, `catalog` (the fixed list), `book_file` (EPUB). No covers: the licences cover the text, and
Doctorow's download pages say the cover art is not freely copyable. No `latest`.
On 2026-12-24 all 8 EPUBs were downloaded (153 KB to 1 MB), none has `encryption.xml`, and all 8 parsed and
sanitized with the app's EPUB reader (43,771 to 178,514 words each).

Licence per book, as stated on the download page or inside the EPUB:

| Book | Licence | Where it is stated |
|---|---|---|
| Little Brother | CC BY-NC-SA 3.0 | page and EPUB |
| Down and Out in the Magic Kingdom | CC BY-ND-NC 1.0 | EPUB (`creativecommons.org/licenses/by-nd-nc/1.0`) |
| Eastern Standard Tribe | CC BY-ND-NC 1.0 | EPUB (same address) |
| Someone Comes to Town, Someone Leaves Town | CC BY-NC-ND 2.0 | EPUB |
| Makers | CC BY-NC-SA 3.0 | EPUB |
| The Great Big Beautiful Tomorrow | CC BY-NC-SA 3.0 | page and EPUB |
| The Rapture of the Nerds | CC BY-NC-ND 3.0 | page and EPUB |
| Postsingular | CC BY-NC-ND (no version given) | page and EPUB |

Verbatim:
- craphound.com/littlebrother/download/: "These downloads are licensed under a Creative Commons
  Attribution-Noncommercial-ShareAlike license, which lets you share it, remix it, and share your remixes, provided
  that you do so on a noncommercial basis."
- craphound.com/rotn/download/: "These downloads are licensed under a Creative Commons
  Attribution-Noncommercial-NoDerivs license, which lets you share it, provided that you do so on a noncommercial
  basis."
- Someone Comes to Town EPUB: "Released under the Creative Commons Attribution-NonCommercial-NoDerivs 2.0 License."
- www.rudyrucker.com/postsingular/cc_downloads/: "The electronic version of the text is distributed under the terms
  of a Creative Commons Attribution-NonCommercial-NoDerivatives License." (The attribution example lower on that
  page names another book, The Big Aha; the EPUB's own licence block names Postsingular.)

The EPUB is saved exactly as the author publishes it (the ND books); the reader only applies its usual sanitizing
when showing a chapter. All licences are non-commercial: household use.

## What belongs
Novels and one novella; nothing religious. No children's books. Little Brother is a young-adult novel; the lead
asked for it by name. Doctorow's other young-adult novels (Homeland, Pirate Cinema, For the Win) are left out.

## Not included (2026-12-24)
- Peter Watts, `rifters.com`: every address tried, robots.txt included, answers HTTP 200 with a "Technical
  Difficulties / I'm not dead yet" page. No rules or licence could be read, so nothing is listed.
- Karl Schroeder, Ventus (`www.karl-schroeder.com`, read 2026-12-24, round p2k): robots.txt (HTTP 200) allows the
  book page, `/the-rewilding/ventus` (`User-agent: *` disallows `/config`, `/search`, `/account`, `/api/`,
  `/static/` and some query strings). The page offers no file to download, only "Buy on Amazon", states no Creative
  Commons licence, and its footer reads "Copyright 2026. All rights reserved." Neither the site map nor
  `/publications` shows a free edition. Not listed.
- Ben Crowell, `lightandmatter.com` (read 2026-12-24, round p2k): robots.txt (HTTP 200) allows `/fiction/`
  (`User-agent: *` disallows `/cgi-bin/`, `/users/`, `/temp/`, `/w/`, two wiki special pages). The licence is real:
  `personal/fiction_licensing.html` says "All the fiction listed here is available under the following licensing
  scheme" and "The Creative Commons BY-NC-SA license applies, once the exclusivity period is over" (version 3.0).
  But `/fiction/` holds only ten short stories as `.html` pages: no EPUB or PDF. Not listed, since this source
  saves the author's own EPUB. Listing them would mean building an EPUB from the HTML, and they are short stories,
  not novels (see "What belongs").
- Doctorow's short-story collections and essay books: the source is for novels.

## 6. Fixture provenance
- `robots-craphound.txt`, `robots-rudyrucker.txt`: the files above, unchanged, 2026-12-24.
- `tiny.epub`: synthetic.

## 7. Live bench numbers
Pending (home server).

## 8. Open items
- rifters.com, as above. Crowell's stories, if the owner wants short stories built into EPUB from HTML.

## 9. Downloads
Allowed: an unaltered personal copy under a non-commercial Creative Commons licence.
