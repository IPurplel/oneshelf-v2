# Design and frontend review: ui-refresh (Settings hub, §6.1 motion, §7.1 phones and tablets)

Branch `claude/project-thread-2xu9yt` against `ae88ed4` (main). Reviewer: Opus design/frontend reviewer, 2026-12-20.
Read: CLAUDE.md, DESIGN.md (whole, including §6.1, §7 Settings, §7 Home ui-refresh, §7.1), `docs/plan/ui-refresh.md`,
`git diff ae88ed4 -- frontend docs`, and all 48 screenshots in `docs/design-review/ui-refresh/`.
Gate on the branch head (run by the reviewer): `npm run lint` ok (Biome + check-design), `npm run typecheck` ok,
`npm test` **1024 passed**, `npm run build` ok.

The fixes below are grouped by **owner/file set** so they can go to parallel fixers. Each item gives file:line, what
is wrong, and the fix.

---

## MUST (blocks merge)

### Group A: Shell (U-8/M-2, `app/Shell.tsx`)

- **A1. Two elements named `os-nav` on desktop, so every route transition fails at ≥ 1024 px.** `Shell.tsx:64` puts
  `style={NAV_STYLE}` on the `<aside>` and `:68` puts it again on the `<nav>` inside it. Both render at `lg`. A
  duplicate `view-transition-name` makes `startViewTransition` skip the transition (InvalidStateError), so desktop
  gets none of §6.1's route motion. (The rail and the bottom bar are `display:none` at the other widths, so they are
  fine.) **Fix:** remove `style={NAV_STYLE}` from the inner `<nav>` at :68. Add a test that no element inside the
  aside carries `os-nav`.
- **A2. `pageKey` keeps the section segment.** `Shell.tsx:34-36`: `'/settings/profile'.split('/').slice(0, 3)` is
  `['', 'settings', 'profile']`, so the key changes on every Settings section switch. The whole Settings tree (the
  index column too) remounts and replays `.os-enter`. That contradicts the comment above it and §6.1 ("nothing
  replays on re-render"). **Fix:** `slice(0, 2)`. Add a test: navigating `/settings/profile` → `/settings/reading`
  keeps the same wrapper node.

### Group B: Home (U-9, `features/home/*`)

- **B1. One tap can name `os-cover` on two or three tiles at once.** `HomeScreen.tsx:89, :108, :161` arm with
  `opening === item.work.id`. A work that is both in *Continue* and *Recently on your shelf* (the fixture has *A Fake
  Book* and *Fake Long Series* in both) gets two `os-cover` names, and the shared-cover transition is skipped.
  **Fix:** arm a key that is unique per row, e.g. `setOpening(\`recent:${id}\`)`, `'lead:'`, `'cont:'`, and compare
  with the same prefix.
- **B2. The desktop lead item reads as the S-9 "featured slab", and the hierarchy is inverted** (owner-visible; the
  lead flagged it too). At 1440 (`home.ar-light-1440`) the band is about 1150 × 280 px. The «تابع» button sits about
  900 px from the text with an empty middle (`LeadItem.tsx:59-111`: `Link` is `w-full flex-1`; the Button is outside
  it at the far end). The second *Continue* item then starts a new row alone at 178 px wide
  (`ROW`, `HomeScreen.tsx:22-23`: 6 columns of `minmax(152px,1fr)` in 1152 px). That is wider than the lead's own
  160 px cover. **Fix (all in `LeadItem.tsx` + `HomeScreen.tsx`):**
  1. Make *Continue* one grid. The `<ul>` for `items.slice(1)` becomes siblings of the lead inside a
     `sm:grid sm:grid-cols-[repeat(auto-fill,minmax(132px,1fr))] lg:grid-cols-[repeat(auto-fill,minmax(152px,1fr))]`
     container. The lead gets `sm:col-span-full lg:col-span-4`, and the other tiles fill the 2 columns beside it at
     1440 instead of starting a lonely row. The phone keeps the horizontal snap row under the lead.
  2. Inside the lead, put the Button in the text column, directly under the progress line (`self-start mt-2`). Cap
     the text column at `max-w-[36ch]` and vertically centre the row (`md:items-center`). No `flex-1` gap pushes the
     button to the far edge.
  3. Phone: drop `max-md:mx-auto` (a centred cover beside start-aligned text; S-7). Use a row with the cover at
     `w-24` at inline-start beside the title block, and a full-width button below. The card's height then falls
     from about 450 px to about 220 px, so the second item shows above the fold.
  4. `LeadItem.tsx:47-49`: when there is no chapter number, the line falls back to `unit.title`. For a book that is
     the work title again («A Fake Book / A Fake Book»). Hide it when it equals `work.title`, and use
     `home.continue.resume` («الفصل 12 · ص 40») when a page is known, as §7 Home specifies.

### Group C: Reader touch (M-1, `features/reader/PagedView.tsx`)

- **C1. Regression: on touch you can no longer swipe past the end card to the next chapter.** `PagedView.tsx:101`
  `canTurnTo('next')` returns `!atEnd`. On the end card the follow-the-finger drag therefore rubber-bands and springs
  back (`:186-191`). The old release swipe called `onAction('next')`, which `PagesReader.step` turns into
  `openUnit(next_unit_id)` when `i >= count`. That broke DESIGN §11, "Moving past it opens the next chapter in place".
  Mouse still works; touch, the main input (§7.1), does not. **Fix:** at the end card let `next` through
  (`turn === 'next' ? true : …`), or pass a `canAdvance` prop from `PagesReader` (`ctx.next_unit_id != null`). Add
  a PagedView test: drag next on the end card calls `onAction('next')`.

### Group H: Lead (docs / repo hygiene)

- **H1. The screenshots fail S-5 as review evidence, and they cannot show the main new feature.** Every cover is a
  flat green `fake-book.png` placeholder, with "Fake Author" and "A Fake Book". S-5 forbids placeholder content "in
  … screenshots". All tints come out the same grey-green, so `.os-tint` (the visible heart of "less silent") cannot
  be judged. **Fix:** retake with realistic fixtures: real public-domain titles and covers (Gutenberg), at least one
  Arabic title and one RTL manga. Add the missing shots:
  - the lead item in en-dark (Sam has no *Continue*);
  - a `Sheet` with its grab handle;
  - the reader tap-zone hint at 390 and 820;
  - Appearance, Security and Import;
  - a member on `/settings`.

  The 390 full-page shots paint the fixed bottom bar mid-page (a capture artifact that hides content). Capture with
  the bar hidden, or viewport-only plus a scrolled shot.
- **H2. Build cache committed.** `frontend/tsconfig.tsbuildinfo` was added in `97564c3`, against CLAUDE.md ("never
  commit … caches"). **Fix:** `git rm --cached frontend/tsconfig.tsbuildinfo` and add `*.tsbuildinfo` to
  `.gitignore`.

---

## SHOULD (fix in this round; none is a blocker on its own)

### Group A: Shell, toast, motion contract (lead `styles/life.css`; U-8/M-2 `app/Shell.tsx`; U-7 `app/toast.tsx`)

- **A3. `.os-press` silently removes the colour transitions.** `life.css` is unlayered and Tailwind utilities are in
  `@layer utilities`, so `.os-press { transition: transform … }` (life.css:52) beats `transition-colors
  duration-(--dur-fast)` on Button, IconButton, Chip and Switch. Hover/press colours now jump. **Fix (lead):**
  `.os-press { transition-property: transform, color, background-color, border-color, opacity;
  transition-duration: var(--dur-fast); transition-timing-function: var(--ease-standard); }`.
- **A4. Double entrance on every navigation where View Transitions exist.** `::view-transition-new(root)` rises
  8 px (life.css:111) while the live page inside it also runs `.os-enter` (Shell.tsx:138). The result is a 16 px,
  double-fade entrance. **Fix:** make the root new image a plain fade (`os-fade-in`, `--dur-route`) and keep the
  rise in `.os-enter`. Alternatively, skip `.os-enter` in Shell when `'startViewTransition' in document`.
- **A5. `.os-tint` falls back to black.** `--cover-tint` defaults to `0 0 0` (life.css:97), so while the cover loads,
  or when it has no image or the canvas is tainted, the band is page colour plus 16 % black (muddy grey).
  **Fix (U-9, `LeadItem.tsx:61-62`):** add `os-tint` only when `tint !== null`; otherwise use `bg-surface-sunk`.
- **A6. The toast still clears a bottom bar at tablet widths.** `toast.tsx:62` uses `bottom-[calc(4rem+…)]` up to
  `lg`, but 640–1023 now has the rail and no bar. **Fix:** `sm:bottom-6 sm:inset-x-auto sm:start-24`
  (`lg:start-6` stays).

### Group D: Shared components (U-7/M-3: `DialogShell.tsx`, `ProgressLine.tsx`, `Switch.tsx`)

- **D1. Sheet drag-to-close jumps.** `DialogShell.tsx:93-94` resets `transform` to `''` and then calls `onClose`.
  The sheet snaps back up for a frame before the dialog closes. **Fix:** on close, leave
  `translateY(${dy}px)` (or 100 %) and clear the inline style when `open` turns true again.
- **D2. Stale flick velocity.** `velocity` (`:78`) is the last move's speed and never decays. Drag 20 px, hold
  still, lift, and the sheet still closes as a "flick". **Fix:** use 0 when `performance.now() - d.lastT > 100` at
  pointerup, as PagedView already does.
- **D3. The header drag is live at ≥ 1024 px** (an iPad in landscape) while the grab handle is `lg:hidden`
  (`:154`, `:161-162`). **Fix:** gate both on the same condition (`(pointer: coarse)`), not one on width and one on
  nothing.
- **D4. `ProgressLine` always plays `.os-fill`** (`ProgressLine.tsx:27`), so the fill replays whenever a row mounts:
  virtualised chapter-list rows on scroll, the shelf grid on tab switch, Downloads. That breaks §6.1 "nothing
  replays on … re-render". **Fix:** add an opt-in `fillOnce` prop and use it only on Home. Also remove the
  second `os-fill` that `LeadItem.tsx:93` puts on the track itself (the whole track grows too).
- **D5. Switch is 48 × 28 px, under the 44 px coarse-pointer rule** (§7.1) (`Switch.tsx:34`). Storage and Backup
  hand-roll two more copies (`StorageSection.tsx` pause switch, `BackupSection.tsx` backup switch) with different
  knob timing and no `os-press`. **Fix:** give Switch a 44 px hit area under `pointer-coarse`
  (`relative before:absolute before:-inset-2`) and a label-less mode (`aria-labelledby`). Then U-6 replaces both
  copies with it.

### Group E: Settings hub (U-1: `SettingsLayout.tsx`; lead: `SettingRow.tsx`)

- **E1. `SettingRow` stacks every control on phones and uses viewport breakpoints inside a pane.**
  `SettingRow.tsx:480` is `flex-col sm:flex-row`, so below 640 px every switch drops under its label (see
  `settings-storage.ar-light-390`). DESIGN §7 says to stack "for wide controls" only. On desktop the pane is
  448–640 px wide, yet `sm:` reads the viewport. **Fix (lead):**
  - default to `flex-row items-center justify-between`, and stack only with `stack`;
  - put `@container` on `SettingGroup` and use `@md:` for the row switch.

  Owners then add `stack` to the wide controls (ProfileForm language Segmented, Appearance Segmented, the
  avatar/colour rows on phones).
- **E2. The desktop two-pane block is centred.** `SettingsLayout.tsx:114` `mx-auto` leaves about 124 px of dead
  space next to the sidebar at 1440. Home and Shelf start at the gutter (S-7: start-aligned). **Fix:** drop
  `mx-auto` and keep `px-5 lg:px-6`.
- **E3. Phone section pages have no `h1`.** `SettingsLayout.tsx:105` always renders `h2`, and the `h1` exists only
  on the index. **Fix:** render the section title as `h1` when `!desktop`.

### Group F: Settings sections (U-2…U-6, the files named below plus their `strings/settings*.ts`)

- **F1. Saves confirm three different ways.** DESIGN §7 Settings: "A save shows the inline success state, not a
  toast."
  - `StorageSection.tsx:177` and `BackupSection.tsx:83` still use `toast.confirm(t('storage.saved'))`.
  - `ProfileSection.tsx:52-65` uses a muted check for 1.5 s.
  - `ChangePinSection.tsx:312-319` uses a green check for 5 s.
  - The `Button` `success`/`successLabel` API U-7 shipped (`Button.tsx:17-19`) is used nowhere.

  **Fix:** all four use `<Button success={saved} successLabel={t('settings.saved')}>` for 1.5 s, the same look
  everywhere. The PIN row can keep its "PIN changed" line, but in the same muted style.
- **F2. Storage usage bars are accent** (`StorageSection.tsx`, the `os-fill` bar in the roots list). With four
  roots, Storage shows four accent bars plus the nav and index accents. §4 reserves accent for the primary action,
  reading progress, the ribbon and the active nav. **Fix:** use `bg-text-muted` for disk usage.
- **F3. Duplicate or sentence labels.**
  - `BackupSection`'s "Save" row is labelled «حفظ» beside a «حفظ» button. The «نسخ احتياطي الآن» row repeats its
    button the same way. Drop those row labels and show the buttons as a group footer, or label them «الإعدادات
    أعلاه» / «آخر نسخة: …».
  - `ReadingSettings.tsx`: the Segmented's visible label repeats the row label. Hide it with
    `[&>span:first-child]:sr-only`, as Appearance already does.
  - The two filter rows set whole sentences in bold as labels (`settings.filter.self`, `settings.filter.allowed`).
    Use the label «تصنيفات MangaDex المعروضة» / "MangaDex ratings shown" with the ratings as the muted description,
    and make the self/readonly sentence the group description.
- **F4. Copy (Arabic first; English matched).**
  - `settingsProfile.switch.label` «قائمة الملفات» / "Profile picker" names a screen, not a setting. Use label
    «تبديل الملف» / "Switch profile", hint «يقرأ شخص آخر؟ ارجع إلى «مين يقرأ؟»» / "Someone else reading? Go back
    to "Who's reading?"", and button «تبديل» / "Switch".
  - `settingsServer.group.safety` «الحماية» / "Safety" (pause + minimum free space) → «حدود التنزيل» /
    "Download limits".
  - `settingsServer.import.files` «الملفات المراد إضافتها» is stiff → «أضف ملفات» / "Add files".
  - `settingsSources.summary.many` «11 من 11 مصدرًا تعمل» → «تعمل 11 مصدرًا من 11» (verb first reads naturally;
    same pattern for `few`/`other`).
- **F5. The Sources disclosure is far from its row.** `SourcesSection.tsx` (row header) uses a 44 px chevron at the
  far inline-end, about 600 px from the source name on desktop. **Fix:** make the header (name + status +
  attribution) the `aria-expanded` button, with the chevron as its indicator.
- **F6. Profiles rows lack the planned summary line** (plan U-4: "owner/filter summary"). `ProfilesSection.tsx:46-48`
  gives only the owner a second line. **Fix:** give members one muted line, e.g. the allowed ratings, or «مصدران
  مخفيّان».
- **F7. The last language chip ignores the tap silently.** `ReadingSettings.tsx:37-40` returns without feedback
  (the old checkbox was `disabled`). **Fix:** set `aria-disabled` on the only selected chip and add the muted line
  «لغة واحدة على الأقل».

### Group C / G: Reader and shelf

- **C2. A flick backwards still turns the page.** `direction.ts:66-69`: `fast` ignores the sign of the velocity.
  Drag 30 px forward, flick back, and the page still turns. **Fix:**
  `fast = … && Math.sign(velocity) === Math.sign(dx)`. Add a test.
- **G1. WorkTile's `os-cover` name is never cleared.** `WorkTile.tsx:46-48` sets `viewTransitionName`
  imperatively on click. A ctrl/cmd-click (new tab, no navigation) leaves the name in place, and the next tap gives
  two `os-cover` (transition skipped). The helper `coverTransitionStyle` in `lib/viewTransition.ts` is unused.
  **Fix:** use state as in Home (B1), or clear the name in a `setTimeout(…, 0)` after `navigate`. Then either use
  the helper or delete it.

---

## LATER (note, do not block)

- `Shell.tsx:229-237`: the compact (rail) profile menu is 192 px wide inside the 80 px rail, with no z-index.
  Positioned content can paint over it.
- `useScrollDirection`: a back navigation that restores a deep scroll position keeps the bar hidden until the user
  scrolls up. Reset on `pathname` change.
- `UpdatesScreen`: `--i` is the index within the fetched page, not within the day group, so a later day's first row
  can enter last.
- `Menu.tsx` uses `.os-enter` (8 px, 200 ms) where §6 asks for a 4 px, `--dur-moderate` menu entrance.
- `Badge` does not pop on 0 → 1, the first new chapter.
- `i18n/format.ts` (pre-existing): Arabic `formatBytes` gives «58.8 غ.ب», an unfamiliar CLDR abbreviation. Consider
  «GB» in `<bdi>`, which is what §7 Settings shows.
- «لك» (the §7 group heading) reads like a "For you" feed label. Ask the owner when he proofreads; «أنت» is plainer.
- The index current row is accent text plus the rule; §7 asks only for the rule and `aria-current`.
- `TapZoneHint` covers the first page at 94 % (§11 says "the first page is never hidden"). Show it after the first
  page settles, as outlined zones over a visible page.
- The lead item has two tab stops to the same target (Link + Button). Give the button
  `aria-describedby` = the title.
- Filter and hidden-source editors moved from Dialog to Sheet, which is 360 px wide on desktop. Check that they are
  not cramped.
- Search row → work page has no shared cover (plan U-10 listed it).
- Use one route `settings/:section?` instead of two route entries with the same lazy module.

---

## §14 checklist

| Row | Verdict | Evidence |
|---|---|---|
| S-1 gradients | pass | `.os-tint` is a flat `color-mix`; check-design ok |
| S-2 blur | pass | TapZoneHint is solid chrome at 94 %, no `backdrop-filter` |
| S-3 emoji | pass | only user avatars |
| S-4 card grids/shadows | pass (watch) | lead band has no shadow; with B2 it stays a resume row, not a card |
| S-5 placeholder content | **fail (evidence)** | screenshots: `fake-book.png`, "Fake Author" (H1) |
| S-6 decorative icons | pass | index icons name sections (§7 asks for them); source status icons name state |
| S-7 centring | fail (minor) | phone lead cover `mx-auto` (B2.3); desktop Settings block centred (E2) |
| S-8 greetings | pass | Home title is the profile name |
| S-9 hero/featured slab | **fail at 1440/820** | lead band (B2) |
| S-10 pills/3D/glow | pass | 6 px controls; Switch track `rounded-round` is pre-existing |
| S-11 Arabic second-class | pass | no tracking/uppercase (lint); Arabic sizes from tokens. Bottom bar and rail labels are 13 px caption (pre-existing, under the §3.2 14 px phone floor; LATER) |
| S-12 mirroring | pass | chevrons mirror; Segmented thumb physical; swipe/zones follow the work (TapZoneHint maps physical thirds) |
| S-13 spinners/skeletons | pass | `.os-breathe` static blocks, off under reduced motion |
| S-14 colour-only | pass | source status icon + words; index row rule + `aria-current` + fill |
| S-15 placeholder as label | pass | every field has a visible label (Segmented labels sr-only only where the row label is visible) |
| S-16 families/third accent | pass | two families; tint is from covers, not a colour token |
| S-17 imagery | pass | none |
| S-18 toasts | pass for S-18 itself | but §7 inline-save rule broken by Storage/Backup (F1) |

- **Typography:** pass. Lead title is `--text-title-3` in the reading face; group headings are title-3 muted; index
  rows body 500; `<bdi>` on summaries and titles.
- **Colour, one accent per view:**
  - Home: pass. Accent fill only on the lead button, plus the allowed nav, progress and ribbon uses.
  - Settings: pass with LATER (index text).
  - Storage: fail (F2).
- **Layout §7 at 390/820/1440, RTL and LTR:**
  - The Settings hub matches §7: grouped index, 56 px rows, summaries, chevrons, phone page with back link,
    desktop two-pane with `aria-current`, `/settings` opening «ملفي».
  - The tablet rail matches §7.1.
  - At 820 Settings is correctly the phone layout under the rail.
  - Home fails at 820 and 1440 (B2).
  - Settings at 1024–1279 squeezes the pane to about 448 px (E1 container query).
- **Motion:**
  - Only transform and opacity move: pass. The `.os-tint` background transition is a colour state change.
  - Reduced motion: pass via tokens and life.css.
  - Replays: fail at A2 and D4.
  - Unique names: fail at A1, B1 and G1.
- **Copy:** both languages present (typed). Awkward strings: F3 and F4.
- **Accessibility:**
  - Good: disclosures carry `aria-expanded`/`aria-controls`; swatches are a radiogroup with RTL-aware arrows; the
    hidden bottom bar comes back on focus; the sheet keeps its buttons as alternatives to the drag.
  - Gaps: E3 (no `h1` on phone section pages) and D5 (44 px targets).
- **Member access:**
  - Owner-only sections are hidden.
  - A member on `/settings/storage` is sent to `/settings`.
  - `#hash` redirects work for every old anchor (`device` → `appearance`).
  - Summaries never call owner-only APIs (`/api/storage` is `enabled: isOwner`; `/api/profiles` is public).
- **Lost behaviour versus `ae88ed4`:** nothing a user could do is gone, except C1 (touch swipe past the end card)
  and the disabled last-language state (F7).

## Verdict

The Settings redesign is what the owner asked for. It is a calm, well-grouped hub with live summaries, correct
owner/member gating and redirects, and every old capability still reachable. The tablet rail, the coarse-pointer
sizing and the follow-the-finger reader are solid pieces of work. It should not merge yet, though:

- Two naming bugs silently disable the new motion: the duplicate `os-nav` on desktop and the duplicate `os-cover`
  on Home.
- A Shell key bug remounts Settings on every section switch.
- Touch readers lost swipe-to-next-chapter.
- The desktop Home lead item still reads as a banner slab with a misplaced button and a lonely second item, which
  is the first thing the owner will see.
- The screenshots use placeholder covers that make the cover tint impossible to judge.

The MUST list is small and touches separate files (Shell, Home, PagedView, the lead's docs), so it can be fixed in
parallel in one round. The SHOULD items, chiefly the consistent inline save state and the `SettingRow` phone
layout, belong in the same round.
