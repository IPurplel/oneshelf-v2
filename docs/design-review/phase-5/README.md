# Phase 5 design-review screenshots

**Re-taken by P5-12 on 2026-12-20** after the fix round (F5F-1…F5F-4) and the merge of phase 3, for every screen the
fixes changed. The first set was taken by reviewer B for `docs/reviews/phase-5-frontend.md` on `phase-5` @ c28bfc7;
screens the fixes did not touch keep those captures (listed at the end).

Setup: a real backend with `ONESHELF_FAKE_SOURCES=1`, a fresh data directory under `/tmp`, serving the built SPA from
the same origin (port 8421). Chromium via Playwright at device scale 1. The data was seeded through the public API
only: three collections, tags, a note, two bookmarks, a page-region highlight, two smart shelves, a title and type
correction ("Fake Long Series" → «سلسلة طويلة» / "The Long One", manhwa), and progress writes and "mark read" that the
history recorder turned into sessions. The owner PIN was generated at random at setup and not written down.

Name: `<screen>.<language>-<theme>-<width>.png`. Widths are 390 (844 high; long pages full height) and 1440 (900
high). Arabic/light is the owner profile (سارة); English/dark is a member profile (Sam).

## Re-taken after the fix round

| Screen | File stem | What it shows | Fix checked |
|---|---|---|---|
| Work page, Organise, phone | `work-organise-collapsed` (390 only) | The section as one summary row («مجموعتان · 3 وسوم · ملاحظة») above the description and chapters | lead decision L1 |
| Work page, Organise | `work-organise` | Expanded on phones, always open on desktop: «ضمن: …» list in the locale's list format with each name in `<bdi>`, 44 px "Add to collection", «الوسوم» | S1, S2, S3 |
| Correction | `work-correction` | The sheet on a corrected work; direction as a 2 × 2 control | S11 |
| Collections | `collections` | The list and the smart-shelves section in the same 880 px column with the same row sizes | S6 |
| Smart shelf | `smart-shelf` | Items grid; "Collections" is the current section tab | S15 |
| Smart-shelf editor | `smart-editor` | The live count and Save/Cancel in a sticky footer, visible at 390 without scrolling | S12, S16 strings |
| History | `history` | Re-taken 2026-12-23 at scale 2 after the redesign: time read as the one figure, one row per work per day (seeded sessions, no cover files) | owner request |
| Reader, pages | `reader-pages-bookmark`, `reader-pages-annotations` | The ribbon filled in the chrome accent; the chapter's annotations sheet | S4, S13 (delete asks when a note or label goes with it) |
| Work annotations | `work-annotations` | All bookmarks and highlights of the work, grouped by chapter | M2 (no visual change) |

`smart-editor-bottom` was removed: the sticky footer makes it redundant.

## Anti-slop answers (DESIGN §2, S-1…S-18) on the re-taken set

| Row | Answer |
|---|---|
| S-1 gradients · S-2 glass/blur · S-9 hero/carousel · S-17 stock imagery | pass (none) |
| S-3 emoji · S-6 decorative icons | pass (icons name actions; only profile avatars are letters) |
| S-4 card grids/shadows | pass (collections and smart shelves are hairline lists; shadow only on sheets and dialogs) |
| S-5 placeholder content · S-8 filler copy | pass (fixture titles come from the fake source; no marketing copy) |
| S-7 centred marketing layout | pass (History now start-aligned like its sibling tabs) |
| S-10 pills/glows | pass |
| S-11 Arabic second-class | pass («الوسوم» no longer collides with «العلامات والتمييزات»; Arabic plural forms) |
| S-12 mirrored media | pass (page images and region outlines are not mirrored) |
| S-13 spinners/skeletons | pass (History and the correction sheet now wait 400 ms behind `Pending`) |
| S-14 colour-only state | pass (ribbon is accent fill plus its label; selected chips are ink fill plus `aria-pressed`) |
| S-15 placeholder as label | pass |
| S-16 two families / one accent | pass (the accent is the primary action and the ribbon/region outline only) |
| S-18 toasts for errors | pass (history errors are inline) |

## Small things seen, not changed here

- Smart-editor source chips: a source whose display name mixes scripts and parentheses, «صفحات · Safahat (هنداوي)»,
  reorders its parenthesis in the English UI. The name comes from phase 2's `sourceDisplayName`; recorded for that
  owner, not a phase-5 change.
- On phones the smart shelf's "Edit" button wraps under a long title, so it sits between the title and the section
  tabs. Acceptable (the tabs stay directly above the content); revisit with the shelf-area header if it grows.
- The work annotations screen still has no work title (frontend review LATER 11).
- Full-height phone captures show the fixed bottom navigation over the middle of the page; that is the capture, not
  the layout.

## Kept from the first review (screens the fixes did not change)

`collection`, `note`, `work-add-to-collection`, `reader-epub-highlight`, `reader-epub-annotations`,
`reader-epub-selection`, `reader-epub-ltr-sepia-selection` (English/dark only). Their review answers are in
`docs/reviews/phase-5-frontend.md` §6.
