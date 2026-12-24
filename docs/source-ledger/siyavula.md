# Siyavula ledger

## 1. Identity and hosts
- Source id `siyavula`. Homepage <https://www.siyavula.com/read>. Operator: Siyavula Education (Pty) Ltd, South Africa.
- One host, `www.siyavula.com`: the book list and covers (class `site`), the PDFs under `/downloads/` (class `files`).
- What belongs: school textbooks and teacher's guides for mathematics, mathematical literacy, natural, physical
  and life sciences, grades 4-12, English and Afrikaans. Nothing religious. Information Technology and Computer
  Applications Technology are closed copyright and are never listed.

## 2. robots.txt per path
- Fetched 2026-12-24, HTTP 200, `text/plain`, our token matched `*`. No `Crawl-delay`. Stored copy:
  `backend/tests/fixtures/sources/siyavula/robots.txt`. Verbatim:

```
User-agent: *
Disallow: /@@change-password
Disallow: /@@emas.search
Disallow: /@@go_to_web_site
Disallow: /@@individual-products-and-pricing
Disallow: /@@order
Disallow: /@@personal-information
Disallow: /@@practice
Disallow: /@@register
Disallow: /@@school-products-and-pricing
Disallow: /@@textbook-catalogue
Disallow: /_/footer
Disallow: /_/header
Disallow: /403
Disallow: /404
Disallow: /access-code
Disallow: /account
Disallow: /activity
Disallow: /adjustments
Disallow: /admin
Disallow: /ai
Disallow: /api
Disallow: /apply-for-riseup
Disallow: /assessment
Disallow: /assessments
Disallow: /authentication-check
Disallow: /batches
Disallow: /check-browser
Disallow: /cherry-picked-assessment
Disallow: /classes
Disallow: /complete
Disallow: /confirm-access-code
Disallow: /confirm-voucher-access-code
Disallow: /dashboard
Disallow: /data-sandbox
Disallow: /disconnect
Disallow: /emails
Disallow: /exam-prep/dashboard
Disallow: /get-more-access
Disallow: /isolated_activity
Disallow: /issue
Disallow: /leaderboard
Disallow: /learners/home
Disallow: /learners/self-evaluation
Disallow: /live-tutor
Disallow: /logged_out
Disallow: /login-failed
Disallow: /login_form
Disallow: /login/azuread-oauth2
Disallow: /login/clever
Disallow: /login/curro
Disallow: /login/facebook
Disallow: /login/google-oauth2
Disallow: /login/snapplify
Disallow: /maths/@@register
Disallow: /maths/online-practice-information
Disallow: /maths/schoolorders
Disallow: /message
Disallow: /messages
Disallow: /my-assessment
Disallow: /my-assessments
Disallow: /my-certificate
Disallow: /my-certificates
Disallow: /my-report
Disallow: /my-reports
Disallow: /order
Disallow: /orders
Disallow: /order-payment-notification
Disallow: /order-payment-return
Disallow: /order-status
Disallow: /parent/home
Disallow: /parent/learner
Disallow: /practice
Disallow: /project
Disallow: /projects
Disallow: /question-list
Disallow: /reb
Disallow: /redeem-access-code
Disallow: /registration
Disallow: /reports
Disallow: /restart-activity
Disallow: /riseup-access-enabled
Disallow: /riseup-access-ineligible
Disallow: /riseup-school-search
Disallow: /sandbox
Disallow: /school
Disallow: /schools
Disallow: /science/@@register
Disallow: /science/online-practice-information
Disallow: /science/schoolorders
Disallow: /select-language
Disallow: /select-region
Disallow: /selfassessment
Disallow: /set-preferences
Disallow: /sign-out
Disallow: /sign-up/account-setup
Disallow: /sign-up/rise-up
Disallow: /sign-up/user-details
Disallow: /signed-out
Disallow: /siyavula-api-demo
Disallow: /static/themes/emas/docs
Disallow: /static/themes/mobile/docs
Disallow: /subscription
Disallow: /tasks
Disallow: /teacher/admin
Disallow: /teacher/assessment
Disallow: /teacher/dashboard
Disallow: /teacher/home
Disallow: /teacher/get-verified
Disallow: /teacher/practice
Disallow: /teacher/self-evaluation
Disallow: /teacher/verification
Disallow: /test
Disallow: /update-language
Disallow: /user
Disallow: /welcome-back
Sitemap: https://www.siyavula.com/sitemap.xml
```

| Path we request | Verdict | Capability |
|---|---|---|
| `/read` | allowed | search, work, catalog |
| `/static/common/files/books/*.jpg` | allowed | covers |
| `/downloads/books/{maths,maths-lit,science,life-science}/*.pdf` | allowed | book_file |

The online reading pages (`/read/za/...`) are not requested.

## Licence and terms
Read 2026-12-24. `/read`, verbatim:

> Better than just free, these books are also openly-licensed (except Information Technology and Computer
> Applications Technology)! Refer to the different open licences for each download and the explanations of the
> licences at the bottom of the page.
>
> CC-BY-ND (branded versions) You are allowed and encouraged to freely copy these versions. You can photocopy,
> print and distribute them as often as you like. You can download them onto your mobile phone, iPad, PC or flash
> drive. You can burn them to CD, email them around or upload them to your website. The only restriction is that you
> cannot adapt or change these versions of the textbooks, their content or covers in any way as they contain the
> relevant Siyavula brands, the sponsorship logos and are endorsed by the Department of Basic Education. For more
> information, visit Creative Commons Attribution-NoDerivs 3.0 Unported.
>
> CC-BY (unbranded versions) These unbranded versions of the same content are available for you to share, adapt,
> transform, modify or build upon in any way, with the only requirement being to give appropriate credit to
> Siyavula. For more information, visit Creative Commons Attribution 3.0 Unported.
>
> Information Technology and Computer Applications Technology: These books have been provided by MTN and are under
> a closed copyright license.

Terms and conditions (`/info/terms-and-conditions`), "Copyright and Related Rights", verbatim:

> Unless indicated otherwise the copyright of all material on the Website is All Rights Reserved. You may not copy it
> without permission. [...] Only material that is clearly marked with a Creative Commons license can be re-used
> without permission. The Creative Commons license refers only to copyright for clearly marked material and does not
> grant any rights over trademarks, brands, Uniform Resource Locators, patents, designs or other Intellectual Property
> in or related to the Creative Commons licensed material.

The terms say nothing about automated access. Consequences: only links that `/read` labels `CC-BY` or `CC-BY-ND`
are listed; every listed PDF is the branded CC BY-ND one, offered and saved byte for byte (the reader renders its
pages, it changes nothing); the description shows the licence and the credit. The Grade 10 mathematics PDF's own
copyright page names CC BY-ND **4.0** where the site names 3.0, so the app says "CC BY-ND" without a version.

## 3. Limits and budgets
- No published limit. Responses carry `x-ratelimit-limit` (about 9 000 to 18 000, window not stated).
- `site`: 0.5 requests/s, burst 4, one at a time. `files`: 0.5 requests/s, burst 2, one at a time.

## 4. Required headers
- None. The honest User-Agent; `Accept: text/html` for the list. No cookie (so the site's region choice is never set).

## 5. Capabilities verified
- search, work, catalog: `/read` opened 2026-12-24 (248 192 bytes), fixture `read.html`.
- book_file: `Gr10_Mathematics_Learner_Eng_v11.pdf` downloaded (7 089 873 bytes, 535 pages, opens in pypdfium2);
  HEAD on three more (9.6 to 32.8 MB), `accept-ranges: bytes`.
- covers: `maths-10.jpg` (66 650 bytes, 559x800).
- The EPUB editions are not used. The adapter itself has not been run against the live site.

## 6. Fixture provenance
- `read.html`: from `https://www.siyavula.com/read`, 2026-12-24, trimmed to four of the book blocks (the site's own
  page markup; the books it links are CC BY-ND / CC BY; the fourth is a closed one, kept to test that it is left out).
- `robots.txt`: verbatim, same date.
- `tiny.pdf`: the synthetic file also used for OpenStax.

## 7. Live bench numbers
- None yet (home server).

## 8. Open items
- `/read` says "We think you are located in South Africa" and offers other curricula. The build machine got the
  South African list; whether a home server elsewhere gets the same page without a cookie is not verified. If it
  does not, search fails with `parse_error` or lists what that page labels as open.
- The list is read by the page's markup (`li.sv-book`); a redesign gives `parse_error`.

## 9. Downloads (phase 3)
- Allowed (on by default): CC BY-ND permits copying; the file is kept unaltered.
