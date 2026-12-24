# Motion Mountain — not added

- Checked 2026-12-24 (cloud, curl, User-Agent `OneShelf/2 (...)`). Host `www.motionmountain.net`. Source id that was
  reserved: `motionmountain`.
- robots.txt (HTTP 200, `text/plain`), verbatim:

  ```
  User-agent: *
  Disallow:
  Sitemap: https://www.motionmountain.net/sitemap.xml
  ```

  Everything is allowed and there is no Crawl-delay. The verdict below comes from the licence, not from robots.
- Licence, from the copyright page of `motionmountain-volume4.pdf` (page 4, thirty-first edition), verbatim:

  > This pdf file is licensed under the Creative Commons Attribution-Noncommercial-No Derivative Works 3.0 Germany
  > Licence, whose full text can be found on the website creativecommons.org/licenses/by-nc-nd/3.0/de, with the
  > additional restriction that reproduction, distribution and use, in whole or in part, in any product or service,
  > be it commercial or not, is not allowed without the written consent of the copyright owner. The pdf file was and
  > remains free for everybody to read, store and print for personal use, and to distribute electronically, but only
  > in unmodified form and only at no charge.

- The same restriction on `/privacy.html` ("What you can do with the files – and what not"), verbatim:

  > ... licensed under a Creative Commons Attribution-Noncommercial-No Derivative Works 3.0 Germany License, with the
  > additional restriction that reproduction, distribution or use, in whole or in part, in any product or any service,
  > be it commercial or not, is not allowed without the written consent of the copyright owner. Various figures
  > included in the book have stricter copyright terms than the text as a whole.

  The German terms on that page say the same (`in jeglichem Produkt oder jeglicher Dienstleistung, kommerziell oder
  nicht`) and cover the translations.
- Verdict: a built-in source that lists these books and serves their pages inside OneShelf is use in a product, and
  no written consent exists. Terms forbid it → source absent; no adapter, stub or defaults block. A person may still
  download the PDFs from the site for personal use.
- What would change it: written consent from the copyright owner, Christoph Schiller (contact on the site's
  Impressum/Kontakt page). The owner of this project decides whether to ask.

## Notes for a later build (only with consent)

Sizes are `Content-Length` from HEAD requests on 2026-12-24.

- English volumes 1-6 (`/motionmountain-volume<N>.pdf`), bytes: 246924002, 53106999, 80166277, 28285393, 96949048,
  34806786. Volume 6 is the author's research model (strands), which the site calls a bonus volume, not established
  physics.
- Arabic volumes 1-5 (`/motionmountain-Arabic-volume<N>.pdf`, translator Ahmed Bassel Radwan), bytes: 53217034,
  23575241, 54974913, 7894037, 20982535.
- Other translations on the site: Vietnamese (1-5), Serbian (1-6), Italian (1-5), Spanish, French, Chinese,
  Japanese, Persian (partial).
- Largest file seen: 246924002 bytes (English volume 1).
