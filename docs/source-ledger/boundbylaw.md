# Duke CSPD comics ledger ("Bound by Law?", "Theft! A History of Music")

**Not built (2026-12-24).** The pages are on `cspd.law.duke.edu`, but every comic file and every online-reader
page they link is on `law.duke.edu`, which the network settings of this round do not allow. It was not contacted.

## 1. Identity and hosts
- Proposed id `boundbylaw`: comics by James Boyle, Jennifer Jenkins and Keith Aoki, published by the Duke Center
  for the Study of the Public Domain. https://cspd.law.duke.edu/comics/digital/ and
  https://cspd.law.duke.edu/musiccomic/
- `cspd.law.duke.edu`: the description pages (read).
- `law.duke.edu`: the PDFs, page-image zips and online reader (**not allowed here, not read**, robots.txt included).

## 2. robots.txt
https://cspd.law.duke.edu/robots.txt, 2026-12-24, HTTP 200 `text/plain; charset=utf-8`, verbatim:

```
User-agent: *
Disallow: /wp-admin/

# START YOAST BLOCK
# ---------------------------
User-agent: *
Disallow:

Sitemap: https://cspd.law.duke.edu/sitemap_index.xml
# ---------------------------
# END YOAST BLOCK
```

The pages read are allowed. No Crawl-delay. `law.duke.edu/robots.txt`: not read.

## 3. Licence, verbatim (read 2026-12-24)
- Bound by Law, `/comics/digital/`: "This book is available under a Creative Commons Attribution-NonCommercial-ShareAlike
  license." (link: http://creativecommons.org/licenses/by-nc-sa/2.5/)
- Theft, `/musiccomic/`: "We want this book to be widely available, whether or not you have the money to buy it. This
  book is made available under a BY:NC:SA Creative Commons license. You are free to download it, share it, and print
  it so long as you do so non-commercially and provide attribution." (link:
  https://creativecommons.org/licenses/by-nc-sa/3.0/us/)

Both licences allow a household to read and keep the books, with attribution, not commercially.

## 4. Files the pages link (none fetched)
English:
- https://law.duke.edu/centers/cspd/comics/pdf/cspdcomicscreen.pdf (Bound by Law, "8mb")
- https://law.duke.edu/centers/cspd/comics/pdf/cspdcomichigh.pdf (the same, "16mb")
- http://law.duke.edu/sites/default/files/centers/cspd/musiccomic/Theft.pdf
- http://law.duke.edu/sites/default/files/centers/cspd/musiccomic/Theft_large.pdf

Translations of Bound by Law (pages `/comics/{portuguese,french,italian,pt-br,polish,german}`). **No Arabic
translation is listed.**
- https://law.duke.edu/centers/cspd/comics/pdf/Prisioneira_da_lei.pdf
- https://law.duke.edu/centers/cspd/pdf/Prisonniere_de_la_loi.pdf
- https://law.duke.edu/centers/cspd/comics/pdf/Prigioniera_della_Legge.pdf
- https://law.duke.edu/centers/cspd/comics/pdf/Amarrada_pela_lei.pdf
- https://law.duke.edu/centers/cspd/comics/pdf/Zwiazana_prawem.pdf
- https://law.duke.edu/centers/cspd/comics/2018/Von_Gesetzes_Wegen.pdf

## 8. Open items
- Owner or lead: allow `law.duke.edu`, then read its robots.txt and any terms before building.
- Owner or lead: check "What belongs" first. Both books are comics that explain law and music history; the authors
  call Theft "part comic book, part academic monograph", and the site files its comics beside its textbooks.
  Comics are wanted, educational sources are not.
