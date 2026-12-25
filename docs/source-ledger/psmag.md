# PS, The Preventive Maintenance Monthly (psmag) ledger

**Not built.** The collection page and item pages answer normally, but the PDF download answers a Cloudflare
challenge. CLAUDE.md "Sources and network": no challenge is solved or worked around.

## 1. Identity and hosts
- Intended source id `psmag`: the US Army's comics-style maintenance magazine (Will Eisner era), in VCU Scholars
  Compass (bepress Digital Commons), <https://scholarscompass.vcu.edu/psm/>.
- Host: `scholarscompass.vcu.edu`. No host class declared (no adapter).

## 2. robots.txt per path
Fetched 2026-12-24, HTTP 200, `text/plain`. Our token matches `*`. No Crawl-delay.

| Path | robots | Answer received |
|---|---|---|
| `/psm/` | allowed | 200 |
| `/psm/1/` (item page) | allowed | 200 |
| `/cgi/viewcontent.cgi?article=1000&context=psm` (PDF) | allowed | **403, `cf-mitigated: challenge`, "Just a moment..."** |

The exact file:

```

User-agent: PopeTech-CrawlBot
Disallow:
User-agent: PopeTech-ScanBot
Disallow:

User-agent: ^Byte
Disallow: /

User-agent: *
Disallow: /cgi/areyousure.cgi
Disallow: /cgi/author_dashboard.cgi
Disallow: /cgi/author_downloads.cgi
Disallow: /cgi/cgs_survey.cgi
Disallow: /cgi/confirm.cgi
Disallow: /cgi/disciplines.cgi
Disallow: /cgi/editor.cgi
Disallow: /cgi/errordoc.cgi
Disallow: /cgi/help.cgi
Disallow: /cgi/institutions.cgi
Disallow: /cgi/ir_submit.cgi
Disallow: /cgi/login.cgi
Disallow: /cgi/mail_assets.cgi
Disallow: /cgi/maileditor.cgi
Disallow: /cgi/mysubscriptions.cgi
Disallow: /cgi/nellco_setup.cgi
Disallow: /cgi/notification.cgi
Disallow: /cgi/openurl_forwarder.cgi
Disallow: /cgi/proquest_setup.cgi
Disallow: /cgi/query.cgi
Disallow: /cgi/review_history.cgi
Disallow: /cgi/site_setup.cgi
Disallow: /cgi/submit.cgi
Disallow: /cgi/submit_lawreview.cgi
Disallow: /cgi/subscription_orders.cgi
Disallow: /cgi/subscription_request.cgi
Disallow: /cgi/unsubscribe.cgi
Disallow: /cgi/upload_additional.cgi
Disallow: /cgi/user_subscribe.cgi
Disallow: /cgi/useradd.cgi
Disallow: /areyousure.cgi
Disallow: /author_dashboard.cgi
Disallow: /author_downloads.cgi
Disallow: /cgs_survey.cgi
Disallow: /confirm.cgi
Disallow: /disciplines.cgi
Disallow: /editor.cgi
Disallow: /errordoc.cgi
Disallow: /help.cgi
Disallow: /institutions.cgi
Disallow: /ir_submit.cgi
Disallow: /login.cgi
Disallow: /mail_assets.cgi
Disallow: /maileditor.cgi
Disallow: /mysubscriptions.cgi
Disallow: /nellco_setup.cgi
Disallow: /notification.cgi
Disallow: /openurl_forwarder.cgi
Disallow: /proquest_setup.cgi
Disallow: /query.cgi
Disallow: /review_history.cgi
Disallow: /site_setup.cgi
Disallow: /submit.cgi
Disallow: /submit_lawreview.cgi
Disallow: /subscription_orders.cgi
Disallow: /subscription_request.cgi
Disallow: /unsubscribe.cgi
Disallow: /upload_additional.cgi
Disallow: /user_subscribe.cgi
Disallow: /useradd.cgi
Disallow: /do/email_editor
Disallow: /do/
Disallow: /fe-journals/

sitemap: https://scholarscompass.vcu.edu/siteindex.xml
sitemap: https://scholarscompass.vcu.edu/exhibit/sitemap.xml
```

## 3. Limits and budgets
None declared: no adapter.

## 4. Required headers
The requests sent only `User-Agent: OneShelf/2 (self-hosted reading library)` (the PDF request also
`Range: bytes=0-2047`). No browser headers, cookies or client hints (P-10).

## 5. Capabilities verified
- catalog: the collection page lists the issues (cover `preview.jpg` links, titles). The page says "a complete run of
  all Eisner issues, issues 1-229, as well as three special issues and 22 index issues".
- work: the page of issue 1 gives title, authors, "Language eng", 44 p., file `psm_1951_001.pdf` (84.0 MB).
- pages / book_file: **absent**. One request on 2026-12-24 for the PDF of issue 1 was answered with the challenge.
  Only cover previews were seen besides the PDF, so there is nothing to read without it.

Rights statement, verbatim (collection page, "Copyright", and the item page, "Rights"):

> This material is in the public domain in the United States and thus is free of any copyright restriction.
> Acknowledgment of Virginia Commonwealth University Libraries as a source is requested.

The item page also links <https://rightsstatements.org/vocab/NoC-US/1.0/>. The site's terms of use were not read.

## 6. Fixture provenance
No fixtures.

## 7. Live bench numbers
None.

## 8. Open items
- If VCU serves the PDFs without a challenge (or offers a documented bulk route), the source can be looked at again.
- Before that, the owner would have to judge it against "What belongs": each issue is a few pages of comics inside a
  technical maintenance manual, close to the excluded reference and educational material.
