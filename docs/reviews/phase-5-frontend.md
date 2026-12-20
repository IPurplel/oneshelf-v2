# Phase-5 frontend review: OneShelf v2, branch `phase-5` @ c28bfc7 (P5-0…P5-11 merged)

Reviewer B covers the frontend, UX, design and API seam. Reviewer A covers the backend in
`docs/reviews/phase-5-backend.md`.

**Scope.** `git diff origin/main...phase-5 -- frontend`: 71 files, +6 835 / −29. Commit 773b467 (reviewer A's document)
came after c28bfc7 and changes no frontend file.

**Spec.** CLAUDE.md; docs/DESIGN.md, read in full (§2, §7 "Phase 5", §8, §10, §11, §13, §14); docs/plan/phase-5.md
(§0.1, §3, §4.6, P5-7…P5-12); docs/reviews/phase-2.md as the format.

**How the review was done.** No code was edited. I invoked `superpowers:requesting-code-review` and used it to
structure the review, but did the review myself rather than dispatching it. I read every changed frontend file.
Live run: a real backend with fake sources and a fresh data directory, serving the built SPA. I seeded data through
the API for an Arabic/light owner and an English/dark member, took screenshots with Playwright, looked at each one,
and ran axe on the live pages. The screenshots and their README are in `docs/design-review/phase-5/`. The owner PIN
was generated at runtime and never written down.

**References used.** These are verified by grep in `/home/user/refs`. Each is listed with what it supports.
- API-REL-001 (idempotency key from the client, replayed on retry): finding M2.
- UX-ERROR-002 (errors say what happened and what to do, where it happened): S8.
- UX-A11Y-006 (target size): S2.
- UX-FORM-013 (radio group for 2–6 options): S11.
- PERF-FRONTEND-013 (only the visible part is mounted): reader check.
- LIB-RESEARCH-016 (Hypothesis, text-quote re-anchoring): EPUB anchor check.
- DS-PATTERN-033 (toast queue only for non-critical messages): the toasts check.

## Verdict

**Two MUST-FIX before the phase-5 PR.**
1. The frontend suite is red: 30 tests fail in `WorkScreen.test.tsx`.
2. Bookmark and highlight creates mint a new op id for every request. The plan (§0.1) requires one op id per user
   action, reused on retry.

The rest is in good shape.
- Every phase-5 screen exists in both languages and renders cleanly.
- Lint (incl. `check-design`), typecheck and build are green, and axe is clean on every live screen in both languages.
- All 18 anti-slop rows pass. There are no gradients, blur, glows, emoji or uppercase labels, and no card grids with
  shadows. Lists are lists.
- Reader speed rule: bookmarks and highlights are fetched only after the first page is on screen. Tap zones,
  swipes and keys still follow the work's direction, and drawing mode only suspends them.
- Note conflicts are handled properly: both versions are offered, and the newer one is loaded into a copy field.
- Query keys and invalidation follow plan §4.6, with one omission (S5).

The SHOULD-FIX items are mostly small. Three are visible to the user:
- The tags and bookmarks share the word «العلامات» on the same panel (S1).
- English joins collection names with an Arabic comma (S3).
- The bookmark ribbon is not filled in the accent (S4).

Counts: **MUST-FIX 2 · SHOULD-FIX 16 · LATER 13 · lead decisions 3.**

## 1. Checks (run fresh on c28bfc7, from `frontend/`)

| Command | Result |
|---|---|
| `npm run lint` | Biome: "Checked 213 files in 233ms. No fixes applied." `check-design: ok`. Exit 0 |
| `npm run typecheck` | `tsc --noEmit`, exit 0 |
| `npm test` | **Test Files 1 failed, 52 passed (53). Tests 30 failed, 640 passed (670). Exit 1.** All 30 failures are in `src/features/work/WorkScreen.test.tsx`, each with `Error: Unmatched API request(s): GET /api/works/:id/tags, GET /api/tags, GET /api/collections?work_id=:id, GET /api/works/:id/note, GET /api/works/:id/annotations` from `assertNoUnmatchedRequests` (`src/test/mockApi.ts:24`) |
| `npm run build` | "✓ built in 576ms". The largest chunk is `index` at 442.21 kB (135.85 kB gzip); `ReaderRoute` is 52.12 kB (16.66 kB gzip), up from 42 kB in phase 2; `annotationsApi` 9.23 kB. Exit 0 |
| axe (live, 390 px, wcag2a/aa/21aa/22aa) | Clean on Collections, a collection, a smart shelf, the work page, the note, work annotations and history, in Arabic/light and English/dark |

- **Authorship.** All 35 commits in `origin/main..phase-5` are by `IPurplel`. None carries a `Co-Authored-By` or
  `Claude-Session` trailer.
- **Process findings, for the lead.** Neither is a code fix.
  - P5-9 changed `src/features/reader/PagesReader.tsx` (+93 lines: the ribbon, the sheet, region layers, `?at=`).
    Plan §3 gives P5-9 every reader file except this one, which looks like an oversight in the plan. The change
    belongs with P5-9's work. Ratify it in plan §3 rather than revert it.
  - None of P5-7…P5-11 attached the DESIGN §14 screenshots that the definition of done requires;
    `docs/design-review/phase-5/` did not exist before this review.

---

## 2. MUST-FIX (blocks the PR; each fix starts with a failing test)

### M1: `npm test` is red. The work page's organise slot makes five requests the WorkScreen suite does not mock
- **Files.**
  - `src/features/organise/WorkOrganiseSlot.tsx` makes five requests: E80 `?work_id=`, E88, E90, plus E85 and E87
    through `TagsEditor`.
  - `src/test/mockApi.ts` has no phase-5 ambient routes. The plan §3 gives these to P5-12.
  - `src/features/reader/readerFixtures.ts` has no `GET /api/units/:id/annotations` route.
- **Problem.**
  - All 30 tests of `WorkScreen.test.tsx` fail on the unmatched-request guard. None of them is about organise.
  - The reader fixtures likewise do not answer E89. Today only the phase-5 reader tests add that route themselves,
    so any later reader test that shows a first page hits the same guard.
  - Reported, not reproduced here: the "a long catalogue renders only a window of rows" test times out under load
    (1 305 ms in this run).
- **Fix.**
  - Add phase-5 ambient defaults to `mockApi.ts`, the way the existing ambient session/settings routes are done:
    empty collections, no tags, the empty note `{text:"", revision:0, updated_at:null}`, and empty annotations.
    Explicit routes in a test still win.
  - Add an empty E89 route to `readerFixtures.ts`.
  - For the timeout, use `superpowers:systematic-debugging` first: measure the test on its own and under
    `npm test`, then fix the cause. Do not raise the timeout first.
- **Failing test first.** The current 30 failures are the failing tests.

### M2: Bookmark and highlight creates get a new op id per request, so a retry can create a duplicate
- **File.** `src/features/annotations/annotationsApi.ts:55` and `:69`. `newOpId()` is called inside `mutationFn`.
- **Problem.**
  - Plan §0.1 and API-REL-001: "Clients generate op_ids … once per user action and reuse them on retry."
  - Collections, the add-to-collection sheet and smart shelves do this correctly: they keep the id in a ref until
    success.
  - Annotations mint a fresh id per call. Take a bookmark POST whose response is lost after the server committed.
    The cache is not updated, so the ribbon stays empty. The reader taps it again and gets a second bookmark at the
    same page. The same applies to "Highlight this page", drawn regions and EPUB highlights.
  - The test `bookmark toggles with one op id per action` only checks one request, so it cannot catch this.
- **Fix.**
  - Keep the pending op id per action key until success:
    - bookmarks: `unitId` + the locator;
    - region highlights: `unitId` + the anchor;
    - EPUB highlights: `unitId` + `start`/`end`/`exact`.
  - Pass the id into `mutationFn` and clear it in `onSuccess`.
- **Failing test first.** The first `POST /api/units/:id/bookmarks` answers with a network error. The second tap
  must send the same `op_id`, and so must a retried region highlight.

---

## 3. SHOULD-FIX (fix in this phase; each is cheap)

### S1: «العلامات» means "tags" and "bookmarks" on the same panel
- **Files.** `src/i18n/strings/organise.ts:80` (`'organise.tags.title': 'العلامات'`, also `.add`, `.remove`,
  `.none`, `.hint`, `.suggestions`) and `src/i18n/strings/annotations.ts:47`.
- **Problem.**
  - DESIGN §7 fixes «العلامات والتمييزات» for bookmarks and highlights.
  - P5-8 used «العلامات» for tags, while P5-10's smart-shelf editor says «الوسوم».
  - The work page shows a «العلامات» heading over tag chips, then a link «العلامات والتمييزات (3)» that opens
    bookmarks (`work-organise.ar-light-390.png`).
- **Fix.** Tags become «الوسوم» / «وسم» in `organise.ts`: «الوسوم», «أضف وسمًا», «إزالة الوسم {name}», «لا وسوم بعد.»,
  «وسومك الأخرى», and «حتى 20 وسمًا لكل عمل.».
- **Test.** A strings test that no `organise.tags.*` Arabic value contains «علام».

### S2: "Add to collection" is a 36 px button on phones
- **File.** `src/features/organise/WorkOrganiseSlot.tsx:44` (`size="sm"`).
- **Problem.** DESIGN §13: `sm` (36 px) is for desktop only. The phone touch target is 44 px (UX-A11Y-006).
- **Fix.** Use `md`, or `size` from a `lg:` breakpoint.

### S3: The English UI joins collection names with an Arabic comma
- **File.** `src/features/organise/WorkOrganiseSlot.tsx:41` (`join('، ')`).
- **Problem.**
  - "In: Summer reading، Re-read later" renders a reversed comma in English (`work-organise.en-dark-1440.png`).
  - It is also UI text hard-coded in a component.
- **Fix.** Use `new Intl.ListFormat(locale, { type: 'conjunction' })`, or `{ style: 'narrow', type: 'unit' }` for a
  plain comma list, with the i18n locale. Wrap each name in `<bdi>`.
- **Test.** In English, the line contains ", " and no «،».

### S4: The set bookmark ribbon is filled in the chrome text colour, not the chrome accent
- **File.** `src/features/annotations/ReaderButtons.tsx:23`.
- **Problem.**
  - `cx` concatenates classes without merging.
  - `ChromeIconButton`'s `text-reader-chrome-text` (ChromeControls `ICON_BUTTON`) and the added
    `text-reader-chrome-accent` both apply, and the stylesheet order makes the text colour win.
  - DESIGN §7: "filled in the chrome accent when set". See the zoomed `reader-pages-bookmark.ar-light-1440.png`: the
    ribbon is cream.
- **Fix.** Colour the icon itself (`[&_svg]:text-reader-chrome-accent [&_svg]:fill-current`), or give
  `ChromeIconButton` a `tone` prop.
- **Test.** The set toggle's svg has the accent class.

### S5: "Add to shelf" from a collection keeps offering "Add to shelf"
- **File.** `src/features/collections/CollectionScreen.tsx:103-115`.
- **Problem.**
  - `useShelfActions` invalidates `shelfAll` and `continue` only.
  - The collection detail (`on_shelf`) and smart shelves (`on_shelf` filter) stay stale until their staleTime runs
    out, so the member menu still says "Add to shelf".
- **Fix.** In the `onSuccess` here, also invalidate `keys.collections.all` and `keys.smartShelves.all`.
- **Test.** After the PUT, the detail is refetched and the menu no longer offers the action.

### S6: The smart-shelves section does not match the collection rows
- **Files.** `src/features/smart/SmartShelvesSection.tsx`, `src/features/collections/CollectionsScreen.tsx:45,143`.
- **Problem.**
  - DESIGN §7: "Smart shelves follow as their own section, same rows."
  - On desktop the collections list is capped at 880 px (`max-w-220`) but `<SmartShelvesSection />` sits outside
    that box. Its heading row and "New smart shelf" button span 1 200 px (`collections.en-dark-1440.png`).
  - The rows also differ: `min-h-14` with a caption count, against `min-h-16` with a small count.
- **Fix.**
  - Render the section inside the same 880 px column.
  - Use the collection row's sizes: `text-lead` name, `text-small` count, `min-h-16`.

### S7: The smart-shelf menu offers "Move earlier" on the first row and "Move later" on the last
- **File.** `src/features/smart/SmartShelvesSection.tsx:84-85`.
- **Problem.**
  - Both items are always present, and on the end rows `move` silently does nothing.
  - Collections hide them at the ends (`CollectionsScreen.tsx:71-82`).
  - Also, `order` uses `onSuccess` (`smart/hooks.ts:128`), so an `EDIT_CONFLICT` does not refetch. Collections use
    `onSettled`.
- **Fix.** Hide the items at the ends, and use `onSettled` for the order mutation.
- **Test.** The first row's menu has no "Move earlier".

### S8: History row actions and the pause switch fail silently
- **File.** `src/features/history/HistoryScreen.tsx:195,213-214` and the clear dialog (`:236-245`).
- **Problem.**
  - `removeEntry`, `removeWork` and `setEnabled` errors are never shown.
  - `clearAll` failing just stops the spinner in the dialog.
  - DESIGN §9 says every action has an error state; UX-ERROR-002 says say what happened, near where it happened.
- **Fix.** Show an `ErrorState` under the list and inside the dialog, and the switch's error on its row.
- **Test.** A 500 on `DELETE /api/history/:id` shows the error text.

### S9: "Remove all of this work" deletes every session of the work without asking
- **File.** `src/features/history/HistoryScreen.tsx:128,214`.
- **Problem.**
  - This is a bulk, irreversible delete one menu tap away.
  - "Clear history" asks first. This one should too, naming the work and saying what stays.
- **Fix.** Add a Dialog, «إزالة كل سجلات «{title}»؟ يبقى تقدّمك وكل ما عداه.», with a danger action.
- **Test.** Choosing the item opens the dialog; the DELETE is sent only after confirming.

### S10: History is a centred 720 px column, so the shelf-area tabs move sideways
- **File.** `src/features/history/HistoryScreen.tsx:169` (`mx-auto … max-w-180`).
- **Problem.**
  - Shelf, Collections and a smart shelf use a 1 200 px start-aligned container.
  - Switching to History moves the title and the Shelf · Collections · History tabs about 240 px towards the
    centre on desktop (`history.en-dark-1440.png` against `collections.en-dark-1440.png`).
- **Fix.** Use the same outer container as Collections (`max-w-300`), and cap the inner column at 720 px,
  start-aligned.

### S11: Correction sheet: the direction control wraps to three lines in the 360 px dialog
- **File.** `src/features/organise/CorrectionSheet.tsx:110`.
- **Problem.**
  - Four segments («اتجاه المصدر / من اليمين / من اليسار / عمودي»; "Source's / Right to left / Left to right /
    Vertical") do not fit 360 px. "Right to left" breaks onto three lines (`work-correction.en-dark-1440.png`).
  - UX-FORM-013 allows a radio group for 2–6 options, but the labels must fit.
- **Fix.** Lay the `Segmented` out as a 2 × 2 grid in this sheet (a `className` on the existing component), or use
  a vertical radio list. Do not add a new component.

### S12: Smart-shelf editor: the live count and Save are off screen while you change filters
- **File.** `src/features/smart/SmartShelfEditor.tsx`. The count is at the bottom of a sheet that holds three tag
  groups, four tri-state controls, a text field and the sort.
- **Problem.**
  - On a phone the count is two screens below the chips that change it (`smart-editor.ar-light-390.png` and
    `smart-editor-bottom.ar-light-390.png`).
  - The plan's "live preview count" is not visible live.
- **Fix.** Make the count and the Save/Cancel row a sticky footer inside the sheet (`sticky bottom-0 bg-surface`,
  with a top hairline).

### S13: Deleting a highlight or bookmark is one tap, with no confirmation or undo, and takes its note or label with it
- **File.** `src/features/annotations/AnnotationList.tsx:135,187`.
- **Fix.** Ask first when the row has a note or label (a Dialog: «احذف هذا التمييز وملاحظته؟»), or offer undo by
  re-creating it with the same anchor and note.
- **Test.** Deleting a highlight with a note asks first.

### S14: Building an EPUB anchor walks the whole chapter text on every `selectionchange`
- **File.** `src/features/reader/EpubReader.tsx:307,365` and `src/features/annotations/anchors.ts`
  (`anchorFromRange`, `offsetOf`).
- **Problem.**
  - Each selection event runs `bodyText()` twice and a `comparePoint` per text node.
  - On a long chapter that is O(text) for every event while a finger drags a selection on a phone. It also runs from
    the scroll handler.
- **Fix.** Keep only the rectangle maths in `checkSelection`. Build the anchor in `addHighlight` and in
  "Highlight with note", from the live selection (or a cloned range).
- **Test.** `anchorFromRange` is not called on `selectionchange`, only on Highlight.

### S15: On a smart shelf, no section tab is marked as current
- **File.** `src/features/organise/ShelfSectionNav.tsx:7`.
- **Problem.** `/shelf/smart/:id` belongs to Collections (DESIGN §7: smart shelves are a section of the
  Collections screen), but neither tab is active (`smart-shelf.*.png`).
- **Fix.** Mark Collections active for `/shelf/collections*` and `/shelf/smart*` (a custom `isActive` from
  `useLocation`).
- **Test.** Add to `ShelfSectionNav.test.tsx`.

### S16: Arabic copy: plural zero forms and inconsistent terms across packages
These are all for the owner to proofread (DESIGN §10).
- **Zero forms.** `Intl.PluralRules('ar')` returns `zero` for 0, and with no `.zero` key `tn` falls back to `other`.
  - An empty collection shows «0 عمل» (`collections.count`, `collections.detail.hidden`, `smart.row.count`,
    `smart.preview.count`).
  - History shows «0 يوم» / «0 فصل» (`history.days.zero`, `history.chapters.zero`).
  - Fix: add zero forms, for example «لا أعمال», «لا يطابق أي عمل», «لا أيام» and «لا فصول».
  - `collections.detail.hidden.other` reads «{n} أعمال مخفية». The `other` form (100, 101, …) needs the singular:
    «{n} عمل مخفي».
- **Terms.** The same thing has different names:
  - "Comic": «قصص مصورة» in `organise.correct.type.comic` against «كوميكس» in `smart.type.comic`.
  - "Other": «غير ذلك» against «أخرى».
  - "Move earlier/later": «انقل للأمام/للخلف» (collections) against «انقله للأعلى/للأسفل» (smart).
  - Pick one of each; I suggest «قصص مصوّرة», «غير ذلك» and «انقله للأعلى/للأسفل».
- **Tri-state.** «أي» alone (`smart.tri.any`) reads as a fragment. Use «لا يهم».

---

## 4. LATER (P5-12, a later phase, or a lead/owner decision)

1. **Smart-shelf counts are N+1.** `SmartShelvesSection` fetches E99 items for every shelf just to show a count:
   up to 50 evaluations of up to 500 works each time Collections opens. This needs a count in E97 (a contract
   change).
2. **No UI renames or deletes a tag.** E86 is unused. Tags only accumulate up to `TAGS_MAX`, and the editor lists
   every tag three times. This is a plan gap.
3. **The work page always fetches every tag (E85) and E90** on open, for suggestions and the count. Fetch E85 on
   focus of the tag field.
4. **The client mirrors server caps as literals:**
   - `CollectionForm.tsx` 60/500;
   - `AddToCollectionSheet` 60;
   - `TagsEditor` 40;
   - `CorrectionSheet` 300;
   - `NoteScreen` 20000;
   - `SmartShelfEditor` 60/100.

   `annotations/constants.ts` already mirrors the server caps in one named place. Gather the others there too.
5. **`newOpId` is defined four times** (collections, organise, smart, annotations). Move it to one helper.
6. **Shelf actions (E15–E17) do not invalidate `smartShelves.all`**, which the `on_shelf` / `favorite` / `state`
   filters depend on. These are phase-1 hooks.
7. **`WorkTile` draws the ribbon and the "⋯" button in the same top inline-end corner**, so they overlap
   (`collection.ar-light-390.png`). This is a phase-1 component, but phase 5 now puts it on two more screens.
8. **Static skeletons without `Pending`** in `HistoryScreen` (stats and list), `WorkAnnotationsScreen` and
   `CorrectionSheet` appear at once instead of after 400 ms (DESIGN §9).
9. **The organise line shows "Not in any collection." while loading or on error**
   (`WorkOrganiseSlot.tsx:40`). Show nothing until the data arrives, and an error line on failure.
10. **The add-to-collection chips show no pending state.** Until the refetch they keep their old `aria-pressed`, so a
    slow network gives no feedback. Make the change optimistic, or disable the chip while it is pending.
11. **The work annotations screen has no work title**, so you cannot tell whose bookmarks these are. "Open" on an EPUB
    highlight opens the section at 0 % rather than at the highlight (`AnnotationList.tsx:36`). Pass the highlight
    id through `?at=`.
12. **The note copy field is not covered by the leave guard** (`NoteScreen.tsx:46`). After "Load the newer note",
    leaving loses the person's own text, which is shown only in the copy field. Count `copy !== null` as dirty.
13. **`Chip` uses `text-body`.** DESIGN §3.2 lists chip labels under `--text-caption`, and the tag chips are visibly
    larger than the language chips on the same column. This is the lead's component (P5-0).

### Lead decisions (not packaged)
- **L1, phone layout of the work page.** The Organise section sits at the end of the inline-start column, which on
  a phone stacks above the description and the chapter list. Collections, tags, the tag field and the note push the
  table of contents down by about 500 px (`work-organise.ar-light-390.png`). Choose one:
  - move the slot after the chapter list below `lg`;
  - collapse it to one summary line on phones.
- **L2.** Ratify P5-9's `PagesReader.tsx` edit in plan §3.
- **L3.** Decide whether tag management (rename/delete, E86) belongs in phase 5. See LATER 2.

---

## 5. What was checked and is fine

- **Anti-slop and colour.**
  - No gradient, blur, glow, emoji, `uppercase` or tracking anywhere in the phase-5 files (`check-design` is green,
    and I confirmed it by eye on every screenshot).
  - `shadow-overlay` is used only on the selection bar, which floats.
  - The selected `Chip` is ink, never accent.
  - The work page's only accent stays the read button.
  - The note and correction sheets have exactly one primary action each.
- **Bidi.**
  - User names are in `<bdi>`, and descriptions and notes use `dir="auto"`.
  - `t()` isolates mixed-script values with FSI/PDI. «Fake Manga · أقل من دقيقة» and «حذف «{name}»؟» render
    correctly.
- **Numerals.**
  - History times and dates use `ar-u-nu-latn`, giving Western digits (`history.ar-light-390.png`: «الأحد، 20
    ديسمبر 2026», «1:36 ص»).
  - Counts go through `formatNumber`.
  - The tag field accepts Arabic-Indic digits (`normalizeDigits`).
- **Logical CSS.** Only `RegionLayer` uses physical insets, through an inline `style`, and the code comment explains
  why. Page images are never mirrored (S-12), so the regions must stay physical. That is correct.
- **Query keys and invalidation.** Every mutation matches plan §4.6, except S5:
  - collections;
  - items, with `smartShelves`;
  - work tags, with `tags.all` and `smartShelves`;
  - note, with `setQueryData` and `smartShelves`;
  - annotations: unit, work and `smartShelves`;
  - history: `history.all`;
  - correction: all eight keys;
  - smart shelves.
- **Op ids** are correct for collections (a ref per mounted form; `Sheet` mounts its children only while open),
  for create-and-add (an id kept per name until success) and for smart shelves. Annotations are not (M2).
- **Conflict UI.**
  - Note `EDIT_CONFLICT` refetches and offers "Load the newer note" or "Keep mine". The draft goes to a copy field,
    and the unsaved-changes guard works for the draft (`useBlocker` + `beforeunload`).
  - Reorder `EDIT_CONFLICT` refetches for collections. It does not yet for smart shelves (S7).
- **Reader hot path.**
  - `useUnitAnnotations(unitId, firstShown)` stays idle until the first page or chapter is shown. A test proves it
    (`does not fetch annotations before the first page is shown`).
  - Long-strip windowing is unchanged (PERF-FRONTEND-013).
  - The overlays render inside `PageImage` only once the image exists.
  - Drawing mode only suppresses page turns and is offered only with `(pointer: fine)`. Escape leaves it.
  - Tap-zone tests exist for RTL and LTR works.
  - `?at=` is validated (`parseAt` rejects junk and out-of-range values) and wins over the saved position without
    writing progress.
- **EPUB anchors** follow the TextPosition + TextQuote design (LIB-RESEARCH-016):
  - the reader's own copy buttons are excluded;
  - re-anchoring by quote picks the best-matching context;
  - ties or no match are listed as "could not place", never drawn on the wrong text;
  - live, a highlight seeded with wrong offsets was re-anchored onto the right words (`reader-epub-highlight.*`).
- **Accessibility.**
  - axe is clean live and in each package's suite.
  - Menus can be operated by keyboard.
  - Chips are buttons with `aria-pressed`, or carry a labelled remove button.
  - `Field` has a visible label, `aria-describedby` and an error with an icon.
  - Dialogs are native `<dialog>`.
  - Reader actions are announced in a separate polite live region.
- **History.**
  - The stats are text only: no charts, rings or gauges.
  - `tz` comes from `Intl.DateTimeFormat().resolvedOptions().timeZone`.
  - Days are grouped by local day.
  - The clear dialog says what is kept.
- **Collections.**
  - The screen is a list with 40 px covers.
  - The hidden count is one muted line and never names the hidden works.
  - Delete asks first and says the works stay.

## 6. Design review (DESIGN §14) on the screenshots in `docs/design-review/phase-5/`

| Row | Answer |
|---|---|
| S-1 gradients | pass |
| S-2 glass/blur | pass (the selection bar is solid chrome at 94 %) |
| S-3 emoji | pass (only the profile avatars) |
| S-4 card grids/shadows | pass (lists are lists; covers are flat; shadow only on overlays) |
| S-5 placeholder content | pass (the fixture titles come from the fake source) |
| S-6 decorative icons | pass (icons name actions: plus, pencil, highlighter, ribbon) |
| S-7 centred marketing layout | pass, but see S10 (History is centred while its sibling tabs are not) |
| S-8 filler copy | pass |
| S-9 hero/carousel | pass |
| S-10 pills/glows | pass (6 px radius, 2 px focus ring) |
| S-11 Arabic second-class | pass; copy issues in S1 and S16 |
| S-12 mirrored media | pass (region outlines are physical on purpose; covers and pages are not mirrored) |
| S-13 spinners/skeletons | pass, minor: LATER 8 |
| S-14 colour-only state | pass for the rows (the "could not place" line has an icon and text); the ribbon is fill plus a label, though S4 |
| S-15 placeholder as label | pass (every `Field` has a visible label) |
| S-16 two families / one accent | pass (notes and quotes in the reading face, UI in Plex) |
| S-17 stock imagery | pass |
| S-18 toasts for errors | pass (toasts only confirm; errors are inline) |

§14 checklist:
- Typography: pass.
- Colour: S4.
- Layout on both widths: S6, S10, S11, S12 and L1.
- Motion: no new motion.
- Copy: S1, S3 and S16; no string is missing in either language (types enforce it).
- Accessibility: pass. Keyboard was spot-checked through the suites' `userEvent` flows; no manual screen-reader pass
  was done in this review.

## 7. Declined to judge
- The visual design of `WorkTile`, `unitLabel`'s «الفصل 1 · Chapter 1» ordering, and the reader chrome title. These
  are phase 1/2 code and were not changed here; WorkTile's overlap is noted as LATER 7.
- Backend behaviour behind the endpoints (history snapshot, overlay, smart evaluation). That is reviewer A's.
- The real-phone reading comfort of the highlight colours. The token contrast is tested by `tokens.test.ts`; on-device
  checking belongs to the owner and P5-12.

---

## Fix round plan

Four packages with disjoint file sets. Every item starts with its failing test (`superpowers:test-driven-development`).
The PR shows `npm run lint && npm run typecheck && npm test && npm run build` green
(`superpowers:verification-before-completion`) and updated screenshots in `docs/design-review/phase-5/` for the
screens it touched.

### F5F-1: test harness and the work-page organise panel (M1, S1, S2, S3; LATER 3, 9, 10 if cheap)
- **Files:**
  - `src/test/mockApi.ts`
  - `src/features/reader/readerFixtures.ts`
  - `src/features/work/WorkScreen.test.tsx` (only if the long-catalogue timeout needs a test-side fix after debugging)
  - `src/features/organise/WorkOrganiseSlot.tsx`
  - `src/features/organise/WorkOrganiseSlot.test.tsx`
  - `src/features/organise/AddToCollectionSheet.tsx`
  - `src/features/organise/TagsEditor.tsx`
  - `src/i18n/strings/organise.ts`
- **Items:**
  1. Phase-5 ambient defaults in `mockApi.ts`; an E89 route in `readerFixtures.ts`. The 30 tests go green.
  2. Debug and fix the long-catalogue timeout.
  3. Tags become «الوسوم» (S1).
  4. `Intl.ListFormat` with each name in `<bdi>` (S3).
  5. The button at `md` on phones (S2).
  6. Optional, if cheap: E85 fetched on focus; no "none" line while loading; chip pending state.
  7. While in `organise.ts`, align the S16 terms: «قصص مصوّرة» and «غير ذلك» stay.

### F5F-2: reader annotations (M2, S4, S13, S14; LATER 11)
- **Files:**
  - `src/features/annotations/annotationsApi.ts`
  - `src/features/annotations/ReaderButtons.tsx`
  - `src/features/annotations/AnnotationList.tsx`
  - `src/features/annotations/WorkAnnotationsScreen.tsx`
  - `src/features/annotations/WorkAnnotationsScreen.test.tsx`
  - `src/features/annotations/anchors.ts`
  - `src/features/annotations/anchors.test.ts`
  - `src/features/reader/EpubReader.tsx`
  - `src/features/reader/PagesReader.tsx`
  - `src/features/reader/ReaderAnnotations.test.tsx`
  - `src/features/reader/EpubAnnotations.test.tsx`
  - `src/i18n/strings/annotations.ts`
- **Items:**
  1. An op id per action, reused on retry, for bookmarks, region highlights and EPUB highlights (M2).
  2. The ribbon in the chrome accent (S4).
  3. Confirm before deleting a row with a note or label (S13).
  4. Build the anchor only on Highlight, not on every `selectionchange` (S14).
  5. LATER 11 if cheap: the work title on the work annotations screen, and Open going to the highlight.

### F5F-3: collections, smart shelves and the section nav (S5, S6, S7, S12, S15, the S16 strings in these areas)
- **Files:**
  - `src/features/collections/CollectionScreen.tsx`
  - `src/features/collections/CollectionScreen.test.tsx`
  - `src/features/collections/CollectionsScreen.tsx`
  - `src/features/collections/CollectionsScreen.test.tsx`
  - `src/features/smart/SmartShelvesSection.tsx`
  - `src/features/smart/SmartShelvesSection.test.tsx`
  - `src/features/smart/SmartShelfEditor.tsx`
  - `src/features/smart/hooks.ts`
  - `src/features/organise/ShelfSectionNav.tsx`
  - `src/features/organise/ShelfSectionNav.test.tsx`
  - `src/i18n/strings/collections.ts`
  - `src/i18n/strings/smart.ts`
- **Items:**
  1. Add-to-shelf invalidates collections and smart shelves (S5).
  2. The smart section in the 880 px column with the collection row's sizes (S6).
  3. No move items at the ends, and order `onSettled` (S7).
  4. A sticky count and actions footer in the editor (S12).
  5. Collections tab active on `/shelf/smart/*` (S15).
  6. Arabic zero forms, `other` singular, «كوميكس» → «قصص مصوّرة», «أخرى» → «غير ذلك», move-term alignment,
     «أي» → «لا يهم» (S16).

`ShelfSectionNav.tsx` is a P5-0 file; the lead hands it to this package for the fix.

### F5F-4: history, the correction sheet, the note (S8, S9, S10, S11, S16 history strings; LATER 8, 12)
- **Files:**
  - `src/features/history/HistoryScreen.tsx`
  - `src/features/history/HistoryScreen.test.tsx`
  - `src/features/history/hooks.ts`
  - `src/i18n/strings/history.ts`
  - `src/features/organise/CorrectionSheet.tsx`
  - `src/features/organise/NoteScreen.tsx`
  - `src/features/organise/NoteScreen.test.tsx`
- **Items:**
  1. Errors shown for entry/work removal, pause and clear (S8).
  2. Confirm "Remove all of this work" (S9).
  3. The shelf-area container with a 720 px start-aligned column (S10).
  4. A 2 × 2 direction control in the correction sheet (S11).
  5. History zero forms (S16).
  6. The copy field counted as dirty (LATER 12).
  7. `Pending` around the skeletons (LATER 8).
- **Strings.** The new confirm/error strings go in `history.ts`. `CorrectionSheet` and `NoteScreen` need no new
  strings.

None of these touches a contract file (`types.ts`, `keys.ts`, `tokens.css`, `check-design.mjs`), and no file is in
two packages.
