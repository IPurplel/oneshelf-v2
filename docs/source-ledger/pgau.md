# Project Gutenberg Australia ledger

## 1. Identity and hosts
- Source id `pgau`, https://gutenberg.net.au/, run by volunteers (Colin Choat). No new books since 2024-12-31; the
  site says it stays online. A separate collection from the `gutenberg` source (gutenberg.org).
- One host, `gutenberg.net.au`, host class `site`. Links the lists hold to other sites (freeread, Internet Archive)
  are never followed.
- What belongs: a general library (fiction, poetry, biography, history, travel); some children's and religious books
  among them. English.

## 2. robots.txt per path (fetched 2026-12-24, 200 text/plain, cloud, curl)

```
User-agent: *
Disallow: /uploads/
Disallow: /temp/
Disallow: /stjohns/people/
Disallow: /stats/
Disallow: /mail/
Disallow: /mailadmin/
Disallow: /aspnet_client/
Sitemap: http://gutenberg.net.au/sitemap.txt
```

| Path | Verdict | Capability |
|---|---|---|
| `/plusfifty-a-m.html`, `/plusfifty-n-z.html` | allowed | search, work, catalog |
| `/ebooks*/<number>.html` | allowed | book_file |
| `/epub-ebooks/<name>.epub` | allowed | book_file |

No Crawl-delay.

## Licence (https://gutenberg.net.au/licence.html, fetched 2026-12-24, verbatim, "Updated 10 May 2021")

> Most Project Gutenberg Australia eBooks are confirmed through our copyright research as being in the public domain
> in the Australia. For the rest, Project Gutenberg Australia has received permission to redistribute the eBooks
> freely, though some non-free uses might have restrictions. If an ebook is not in the public domain in Australia,
> details will clearly appear in the header at the beginning of the ebook.
>
> Project Gutenberg Australia eBooks are created from printed editions which are in the public domain in Australia,
> unless a copyright notice is included. We do NOT keep any eBooks in compliance with a particular paper edition.
>
> Copyright laws are changing all over the world. Be sure to check the copyright laws for your country before
> downloading or redistributing this file.
>
> This eBook is made available at no cost and with almost no limitations whatsoever. You may copy it, give it away or
> re-use it under the terms of this Project Gutenberg Australia Licence.
>
> The limitations (see below) are for people who choose to modify the eBooks, and for any commercial use of the Project
> Gutenberg trademark (which is registered in the US and internationally).
>
> It is permissable and encouraged for all Project Gutenberg Australia eBooks to be freely redistributed as-is, on an
> unlimited basis, by any person and for any purpose, subject to the limitations below. The only restriction is
> national copyright law. Because Project Gutenberg Australia can only perform copyright research using Australian
> laws, it is possible that some eBooks which are public domain in Australia are still under copyright protection in
> other countries. Persons outside of Australia should check their laws before redistributing Project Gutenberg
> Australia eBooks.
>
> LIMITATIONS
> 1. Modification: Only unmodified copies of these eBooks may be redistributed, on a non-commercial basis, without
> limitation. If you exploit these e-books commercially or make changes to them (other than alteration for different
> display devices), you are prohibited from including the header, the cover page and other proprietary content or
> otherwise associating your derivative work with Project Gutenberg Australia. [...]
> 2. Copyrighted eBooks: When Project Gutenberg Australia is given permission to redistribute copyrighted materials,
> the copyright holder may stipulate, at the start of the ebook, additional licenses or restrictions. These terms must
> be honored.

The site's news page adds that Australian copyright ended 50 years after the author's death for authors who died before
1955, and lasts 70 years for later ones.

What this means here:
- The household is in Saudi Arabia (life of the author + 50 years). An author heading with a death year after 1975
  (`PGAU_LAST_DEATH_YEAR`) is not listed; on 2026-12-24 the lists had none (latest: 1964).
- The site's EPUB is served as downloaded. Where there is none, the book's HTML page is re-laid as EPUB for the reader
  (alteration for display): the title block and licence header stay, the site's navigation banner, scripts, links and
  pictures go, and an opening note quotes the licence address. Nothing is redistributed outside the household.
- A book given by permission carries its own terms at its start, which the reader shows unchanged.

## 3. Limits and budgets
No published rate limit. `PGAU_CLASSES`: 1 request per 2 s, one at a time.

## 4. Required headers
None asked. Our honest User-Agent; no cookies, no browser headers.

## 5. Capabilities verified (2026-12-24, curl)
- search / work / catalog: the two author lists (710 KB, 410 KB) parse to 4299 books, 762 of them with the site's
  EPUB, 32 with several volumes (one unit each). Items with no link ("still copyright in Australia"), text-only and
  PDF-only items are not listed. The year in a title is the list's.
- book_file: `ebooks01/0100011h.html`, `ebooks05/0500531h.html`, `ebooks24/2400261h.html`, `ebooks/n00016.html` and
  the Animal Farm EPUB (109 KB, 200) were opened; the four pages converted to EPUBs the reader parses.
- No covers, no latest list. MOBI, text and PDF files are not used.

## 6. Fixture provenance (`backend/tests/fixtures/sources/pgau/`, fetched 2026-12-24, re-saved as cp1252)
- `plusfifty-a-m.html`, `plusfifty-n-z.html`: the header banner and a few authors' rows cut from the lists.
- `animal-farm.html`: `/ebooks01/0100011h.html` with most of the story removed (public domain in Australia and Saudi
  Arabia; Orwell died 1950).
- The EPUB in the tests is a stub made by the test.

## 7. Live bench numbers
Not measured (home server).

## 8. Open items
None.

## 9. Downloads (phase 3)
Allowed (`SOURCE_DOWNLOADS_DEFAULT`): the licence permits copying the books unaltered.
