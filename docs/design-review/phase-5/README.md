# Phase 5 design-review screenshots (reviewer B, frontend review)

Taken for `docs/reviews/phase-5-frontend.md` on branch `phase-5` @ c28bfc7, before the fix round. None of P5-7…P5-11
attached DESIGN §14 screenshots, so this folder was empty before this review. P5-12 replaces these with post-fix
captures.

Setup: a real backend with `ONESHELF_FAKE_SOURCES=1`, a fresh data directory, serving the built SPA from the same
origin (port 8471). Chromium via Playwright at device scale 1. The data was seeded through the public API only:
collections, tags, a note, bookmarks, a page-region highlight, an EPUB text highlight, two smart shelves, a title
correction, and progress writes that the history recorder turned into sessions. The owner PIN was generated at
runtime and not written down.

Name: `<screen>.<language>-<theme>-<width>.png`. Widths are 390 (844 high; long pages are captured full height) and
1440 (900 high). Arabic/light is the owner profile (سارة). English/dark is a member profile (Sam).

| Screen | File stem | What it shows |
|---|---|---|
| Collections | `collections` | The collections list, with the smart-shelves section under it |
| A collection | `collection` | The member grid, with the description line |
| Smart shelf | `smart-shelf` | The items grid and the Edit button |
| Smart-shelf editor | `smart-editor`, `smart-editor-bottom` (390 only) | The editor sheet; the bottom capture shows the live count and the actions |
| Work page, Organise section | `work-organise` | Collections line, tags, note preview, bookmarks link, Correct details |
| Add to collection | `work-add-to-collection` | The sheet of toggle chips and the create field |
| Correction | `work-correction` | The correction sheet on a corrected work (title, type, direction) |
| Note | `note` | The note screen |
| Work annotations | `work-annotations` | All bookmarks and highlights of a work, grouped by chapter |
| History | `history` | Stats as text, the range control, the pause switch, and sessions by day |
| Reader, pages | `reader-pages-bookmark`, `reader-pages-annotations` | An RTL manga page with its region outline, the ribbon toggled on, and the chapter's annotations sheet |
| Reader, EPUB | `reader-epub-highlight`, `reader-epub-annotations`, `reader-epub-selection` | An Arabic (RTL) book with a re-anchored highlight, its sheet, and the selection action bar |
| Reader, EPUB LTR sepia | `reader-epub-ltr-sepia-selection` (English/dark UI only) | An LTR book in the sepia reading theme with the selection bar |

The pass/fail answers for each anti-slop row (S-1…S-18) and the §14 checklist are in
`docs/reviews/phase-5-frontend.md` §6. Things visible here that the review flags:
- The English organise line joins names with the Arabic comma (`work-organise.en-dark-1440`).
- The bookmark ribbon is filled in the chrome text colour, not the chrome accent (`reader-*-bookmark`).
- On desktop the smart-shelves section runs wider than the 880 px collections list (`collections.*-1440`).
- On desktop, History is a centred 720 px column, so the section tabs move sideways when you switch from Collections (`history.*-1440`).
- On a smart shelf, no section tab is marked as current (`smart-shelf.*`).
- In the correction dialog at 360 px, the direction labels wrap onto three lines (`work-correction.en-dark-1440`).
- In Arabic, "العلامات" heads the tags and also starts the "العلامات والتمييزات" (bookmarks) link right below it (`work-organise.ar-light-390`).
