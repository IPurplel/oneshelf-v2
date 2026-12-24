# Give My Regards to Black Jack (`blackjack`) — source ledger

Adapter: `backend/oneshelf/sources/blackjack.py`. Kind `manga`, capabilities `search, work, catalog, book_file`
(PDF), right to left in Japanese and English. Phase 2i (P2i-1). Read 2026-12-24 with curl from the cloud, User-Agent
`OneShelf/2 (self-hosted reader; https://github.com/IPurplel/oneshelf-v2)`.

> **Blocked until the PDF cap is raised.** Every volume PDF is 329-501 MB; `defaults.PDF_MAX_BYTES` is 300 MiB,
> so a volume answers `too_large`. See section 8.

## 1. Identity, hosts, content
- ブラックジャックによろしく / Give My Regards to Black Jack, Shuho Sato (佐藤秀峰), 13 volumes. Published for free
  reuse by the author's company, 有限会社佐藤漫画製作所 (Sato Manga Works), https://densho810.com.
- One host, `densho810.com`: the download page, the volume images and the zips. No CDN.
- **What belongs:** a manga (medical drama). Yes.
- **Content:** adult medical themes (terminal cancer, premature birth, psychiatric illness). `rating_scheme=
  "mangadex"`, every work `suggestive`, so a profile's content filter applies.
- "New Give My Regards to Black Jack" and other works are **not** covered and are not offered.

## 2. robots.txt
`https://densho810.com/robots.txt` answers **404** (`text/html`, the server's "Not Found" page), on the home server
and from the cloud (2026-12-24). No rules (RFC 9309): every path is allowed. No Crawl-delay.

| Path | Use |
|---|---|
| `/free/` | volume list (catalog) |
| `/free/img/img-free-0.png` | cover (volume 1's picture, 240x340, 161 KB) |
| `/free/dl/NNNbj.zip`, `/free/dl/enbjNNN.zip` | Japanese / English volume |

`/free/dl/cover.zip` (cover art of the printed books) is not used.

## 3. Licence, verbatim (from `/free/`, 2026-12-24)
How-to step on the same page: "公開後、1ヶ月以内に佐藤漫画製作所宛（info@densho810.com）にメールでご報告ください。"

```
利用規約
有限会社佐藤漫画製作所及び佐藤秀峰は、「ブラックジャックによろしく」作品の利用に関して、以下の通り規約を定めます。
【自由な利用】
本規約の条件に従う限り、「ブラックジャックによろしく」作品を商用・非商用の区別なく、事前の承諾を得ることなく無償で複製し公衆送信し、また、どのような翻案や二次利用（外国語版、パロディ、アニメ化、音声化、小説化、映画化、商品化など）を行うことも可能です。二次的著作物に関して原著作物の著作権を弊社は行使しません。また、著作者人格権（同一性保持権）を行使しません。
【制限】
1.書籍の版面の複製禁止
電書バトHP（https://densho810.com/）でダウンロード無償配布あるいは有償販売された「ブラックジャックによろしく」第1巻から第13巻までの弊社作成のデータについては、複製、再配布することができます。書籍の版面を自ら又は第三者が複製したものやデータ化したものについては、再配布を認めません。
2.「ブラックジャックによろしく」作品のみの利用
「新ブラックジャックによろしく」やその他の作品は、許諾の対象とはなりません。
3.タイトルと著作者名の表示
以下の事項の表示を作品毎に明示的に必ず行ってください。これらの内容の変更はできません。
日本語版
英語版（日本語以外での利用）の場合の表記
タイトル
ブラックジャックによろしく
タイトル
Give My Regards to Black Jack
著作者名
佐藤秀峰
著作者名
SHUHO SATO
4.AmazonKindleストアでの取扱いは、個別の許諾がない限り一切できないものとします。
5.「ブラックジャックによろしく」作品を電子書籍配信ストアにて配信する場合は、必ず１円以上の有償販売としてください。なお、その場合に生じた利益については、弊社及び佐藤秀峰に分配する必要はありません。
【免責】
1 利用者の利用行為については、弊社及び佐藤秀峰は一切その責任を負いません。
2.二次利用にあたってJASRAC等の第三者との間で権利処理が必要な場合は、二次利用者の費用及び責任においてこれを行うものとします。※一般社団法人日本音楽著作権協会（JASRAC）管理楽曲
・2巻／35頁、54頁、150頁、151頁、153頁／『ギター仁義』（作品コード024-0063-4）作詞／嵯峨哲平
・7巻／192頁／『明日があるさ』（作品コード000-0561-4）作詞／青島幸男・11巻／77頁／『ジョーンジェットの犬』（作品コード066-3777-9）作詞／浅井健一
【禁止事項】
1.違法なサイトや違法取引目的での利用は禁止します。
2.自己の思想信条や政治的主張のために利用することにより、弊社若しくは佐藤秀峰の主張であるとの誤認を生じさせるような利用は禁止します。
【事後報告】
作品の二次利用については、弊社宛に電子メール（info@densho810.com）にて、公開後１ヶ月以内にご報告してください。条件に従っている限り、事後報告によって利用を拒否することはありません。
制定日　2012年9月15日
改訂日　2013年9月15日
改訂日　2014年12月8日
改訂日　2017年3月21日
改定日　2017年8月31日
Terms of Use
Sato Manga Works Ltd. hereby dictates the following terms for the use of its work “Give My Regards to Black Jack”.
【Free Use】
As long as the conditions of these terms are met, you may reproduce and publicly transmit the work “Give My Regards to Black Jack” for commercial or non-commercial use; furthermore, all manner of adaptations and/or secondary use (including translations into other languages, parodies, animated adaptations, spoken-word editions, novelizations, film adaptations, merchandise, etc.) are also permitted. Sato Manga Works Ltd. will not exercise its original-author copyright with regard to derivative works.
【Limitations】
1.Prohibition Against Reproducing Printed-Book Graphics
You may reproduce and/or redistribute data for chapters 1 through 13 of “Give My Regards to Black Jack” as created by Sato Manga Works Ltd. and downloaded from densho810 HP (https://densho810.com/free/).
You are not permitted to redistribute graphics duplicated and/or digitized from the printed books.
2.Use of “Give My Regards to Black Jack” Only
This consent to free use does not extend to “The New Give My Regards to Black Jack” or to any other works.
3.Indicating Title and Author Name
You must explicitly indicate the following items on every product. These items may not be altered.
Japanese Version
English Version（For Non-Japanese Use）
Title
ブラックジャックによろしく
Title
Give My Regards to Black Jack
Author
佐藤秀峰
Author
SHUHO SATO
4.Any use on the Amazon Kindle store is strictly prohibited unless you have individual permission.
5.When delivering any “Give my Regards to Blackjack” works on an e-book distribution store, please be sure to charge a payment of 1 yen or more. In addition, it is unnecessary to distribute any profit that occurred in this case to our company or to Shuho Sato.
【Disclaimer】
１.Sato Manga Works Ltd. and Shuho Sato take no responsibility for the way or ways in which you use this work.
2.In the even that copyrights processing is required with a third party such as a music copyright management organization in the country to be disclosed for secondary use, we shall do this at the cost and responsibility of the secondary user.
＊Japan Society for Rights of Authors, Composers and Publishers (JASRAC) Management Organization
・Volume 2 / Pages 35, 54, 150, 153 / “Guitar Love and Justice” (Code 024-0063-4) Lyrics / Saga Teppei
・Volume 7/ Page 192 / “Tomorrow is Another Day” (Code 000-0561-4) Lyrics / Aoshima Yukio
・Volume 11 / Page 77 “Joan Jet’s dog” (Code 066-3777-9) Lyrics / Kenichi Asai
【Reporting】
1.Use for illegal sites or for illegal trading purposed is prohibited.
2.Any use for your own philosophy or political argument which  may misrepresent our company or Shuho Sato is prohibited.
【Report after the fact】
Report any secondary data use after the fact to Sato Manga Works Ltd. (info@densho810.com).
This post-fact reporting will not result in the denial of said use as long as the indicated conditions are met.
Effective 15 September 2012
Revision Date 15 September 2013
Revision Date 8 December 2014
Revision Date 21 March 2017
Revision Date 31 August 2017
```

How we comply:
- **Title and author** are the licensed strings, unaltered, per language: `SourceInfo.attribution`, work titles and
  creators ("ブラックジャックによろしく" / 佐藤秀峰; "Give My Regards to Black Jack" / "SHUHO SATO").
- Only volumes 1-13 as downloaded from densho810.com are read (limitation 1); nothing is scanned from print.
- Not sold, not on a store (limitations 4, 5): a household library.
- The site's general terms (on `/`, 利用規約 article 2(3)) forbid copying works posted on the site without
  permission: "ユーザーは、当サイト掲載の著作物を無断で複製や公衆送信をすることはできません。" The free-use terms above are
  that permission for this work; they cover the volume data. The cover picture on `/free/` is taken as part of the
  same offer (our reading, not stated).
- **Owner action (not done, nothing was sent):** the terms ask for a report by e-mail to info@densho810.com within
  one month after publishing secondary use (any format; frequent use may be batched monthly). Whether reading in a
  household library counts is the owner's call; if in doubt, send it within a month of first use.

## 4. Limits and headers
No published limit; no 429 seen. Our own choice (defaults block P2i-1): `site` 0.5 req/s burst 2 concurrency 2
(everything but `/free/dl/`), `files` 0.2 req/s burst 2 concurrency 2 (`/free/dl/`). Honest User-Agent only; no
Referer, Cookie or browser UA.

## 5. What was verified (2026-12-24)
- `/free/` links 13 Japanese and 13 English zips. The zips answer `Accept-Ranges: bytes`, `ETag`, `Last-Modified`
  (26 Mar 2025), so a paused download resumes.
- All 26 zip directories read with range requests: each holds one deflated `<name>.pdf` (`005bj.zip` also a
  `__MACOSX/._005bj.pdf`, never read). Zips 317-481 MB, PDFs 329-501 MB (`BLACKJACK_PDF_BYTES`).
- `enbj013.zip` downloaded whole (361 MB, 34 s from the cloud): linearised PDF, 199 pages of 1414x2000.
- **Page order, English:** the pages are not mirrored. Panels and balloons read right to left and the file runs
  front to back (cover first), so both editions are `rtl`. Checked on pages of volume 13 by eye; the Japanese file of
  the same volume was not rendered.

## 6. Fixtures (`backend/tests/fixtures/sources/blackjack/`), read 2026-12-24
- `free.html` — `/free/`, cut to the volume list with volumes 1, 2, 13 and the cover-art entry.
- Zips and PDFs in tests are made by the test itself.

## 7. Live bench numbers
Home server, not yet run.

## 8. Open items
- **PDF cap (lead / owner):** `PDF_MAX_BYTES` (300 MiB, also the worker's limit) must be at least 478 MiB.
- A first open downloads the whole volume (317-481 MB) before page 1, and the files disk needs zip plus PDF
  (about 1 GB) for a moment.

## 9. Downloads (phase 3)
Allowed (`SOURCE_DOWNLOADS_DEFAULT`: True): the terms allow copying. The saved file is the publisher's PDF.
