# Getty Publications ledger (not added)

**Verdict: not added (2026-12-24).** Every book file seen is on `media.getty.edu`, which the build environment does
not allow. No adapter, settings or UI lines were written.

## 1. Identity and hosts
- Proposed source id `getty`. Publisher: Getty Publications (J. Paul Getty Trust).
- `https://www.getty.edu/publications/virtuallibrary/` (the Virtual Library) now redirects to
  `https://www.getty.edu/publications-reports/`, a JavaScript app. The app reads public JSON on the same host:
  `/publications-reports/api/search?from=&size=&can_download=true` and `/publications-reports/api/get?id=work/<id>`
  (no key, no cookie, not a documented API).
- Book files: `https://media.getty.edu/Text/<uuid>.pdf` (some also `.epub`). Covers: `media.getty.edu/iiif/image/`.
  `media.getty.edu` was never requested, so its robots.txt is not read.

## 2. robots.txt per path
`https://www.getty.edu/robots.txt`, fetched 2026-12-24, HTTP 200, `text/plain`, verbatim:

```
# /robots.txt

User-agent: SortSite
Allow: /

User-agent: *
Disallow: /cgi-bin

User-agent: AhrefsBot
Disallow: /

User-agent: *
Disallow: /slampoets

User-agent: *
Disallow: /research/collections/mirador/

User-agent: Yeti
Disallow: /art/collection/
```

`/publications-reports/` is not disallowed for `*` or for us; no Crawl-delay.

## 3. Terms (https://www.getty.edu/legal/terms-of-use/, fetched 2026-12-24, verbatim excerpts)

Site content:

> Other than the open content images identified on the website for unrestricted downloading and the portions of the website expressly made available under a Creative Commons license (both described below), all of the text, images, marks, logomarks, and other content of the Getty websites ("Site Content") are proprietary to Getty or used consistent with the owner's permission or applicable law or regulation. Getty authorizes you to view, download, and print the Site Content subject to the following conditions:
> (1) You must adhere to any and all additional terms or restrictions provided within individual sections of the websites relating to particular Site Content;
> (2) Unless otherwise restricted, you may only do so for your own personal and noncommercial use, or for fair use as defined in the United States copyright laws;
> (3) Using Site Content for commercial purposes is prohibited;
> (4) Using Site Content for personal websites is subject to review and approval by Getty provided your site takes no advertising and has no commercial sponsors, does not charge a fee for services, and does not offer any product or service for sale including your own works. Requests for personal website should be sent via email;
> (5) You may not remove any copyright, trademark, or other proprietary notices, including, without limitation, attribution information, credits, and copyright notices that have been placed in or near the Site Content by Getty;
> (6) You may not modify the Site Content; and
> (7) Any displays or printouts of the Site Content must be marked “© [insert year of display or printout] J. Paul Getty Trust. All rights reserved.”
> All parties downloading, printing, or using the Site Content in any manner represent and warrant that their use will be consistent with this license and that they will not infringe or violate the rights of any other party or breach any contract with or legal duty to any other parties.

Publications and Reports:

> Getty offers digital access to a variety of publications and reports for research, education, and personal use. To ensure responsible use, the following terms apply to all users. Please read them before accessing or sharing content.
> Getty makes no warranties or indemnification relating to your use of these digital publications. All parties downloading, printing, or using the content represent and warrant that their use will be consistent with applicable laws including, without limitation, copyright, privacy, and publicity laws, and that they will not infringe or violate the rights of any other party. All rights not granted by Getty are specifically reserved.
> 1. Publications published with Creative Commons licenses
> Certain publications are licensed under Creative Commons licenses. You are free to make use of such publications under the terms of the applicable license.  In many cases, the Creative Commons license covers the text of these publications but may exclude images or other content. Review the specific license within each book carefully. You are fully responsible for your own lawful use of these materials.
> 2. Publications provided for personal use
> Other publications are available to individuals for private study, scholarship, and research purposes only; reproduction and distribution, even for non-commercial use, is prohibited. Downloading material for any commercial use is prohibited. Getty owns the copyright for the publications but individual images and texts contained within may be separately protected by the copyright of their respective creators or other third parties and may require further permissions for use outside the scope of the publications in which they are contained. All publications appear as they were originally published, with no changes made to the content or design, except for the possible redaction of select images.
> For permission to use publications in ways not covered above, please submit your request to pubsrights@getty.edu.

For the owner to weigh if the host is opened: books not under Creative Commons are for private study only, with no
reproduction or distribution; site-content rule (4) asks for review before content is used on a personal website,
and rule (6) forbids modification (our reader renders PDF pages to JPEG).

## 5. Capabilities verified
- Search: 733 works with `can_download=true` (of 1625 records).
- Sample of 120 of them (offsets 0, 300, 600, 40 each) through `api/get`: 118 have a file, all on
  `media.getty.edu` (PDF; 17 also EPUB), 2 have none. None is on `www.getty.edu`.
- Rights statements in that sample: InC 73, InC-EDU 11, InC-NC 11, not stated 25.
- "What belongs": art, art history, conservation and museum books and reports; passes.

## 6. Fixture provenance
None.

## 8. Open items
- Owner/lead: allow `media.getty.edu`, then read its robots.txt and build (local index from `api/search`, file
  links from `api/get`, PDF). Until then the source stays out.
