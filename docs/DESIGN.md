# OneShelf v2 — Design direction

Status: accepted for phase 1 · Owner decision 2026-12-19: "UI/UX may be completely redesigned; it must not look
like generic AI output" · Applies to every frontend package (P0-FE, P4, P5) and every later screen.

This is the visual and interaction contract for the SPA. `docs/ARCHITECTURE.md` §9 says *what* the frontend
does; this file says *how it looks, reads and moves*. Where this file and a package description disagree,
stop and ask the lead. Reference IDs in brackets point into the owner's reference library (`/home/user/refs`,
routed via `REFERENCE_INDEX.md` → UI, DS, UX, MOT, LIB, BRAND §8, GD-ARABIC; excerpts only). A reference is a
principle borrowed, never a look copied [GD AP-05, BRAND §12 #1].

---

## 1. Character

**In three words:** هادئ · ورقي · دقيق — *calm, papery, exact.*

OneShelf is a household reading room: a shelf of manga and books in Arabic first, English second, opened on
a phone in bed or on a PC at a desk. The interface is the wooden shelf and the reading lamp, not the books:
it stays quiet so covers, titles and pages carry the colour and the voice.

- **Arabic-first.** Every screen is designed in RTL Arabic first; the English LTR screen is a deliberate
  second version of the same design, not a mirror of an English original [BRAND §8.3 item 4; GD P-30;
  BRAND-ARABIC-012]. Arabic copy is written first, in clear modern Arabic, and English is written to match,
  not translated word for word [BRAND §8.6].
- **Print, not glass.** Paper-and-ink colours, hairline rules, real typographic hierarchy, flat surfaces.
  Depth appears only where something truly floats above the page (a dialog, a sheet, a menu).
- **The content's voice vs. the app's voice.** Work titles and book text are set in the *reading* faces
  (Naskh / Literata). Everything the app itself says is set in the *interface* face (IBM Plex). That one rule
  gives the product its editorial look without decoration.
- **Fast feels calm.** Nothing animates for show; a page appears the moment it exists
  [MOT §13 #1, #20; UX-FB-003].

**It must never feel like:** a SaaS landing page, a crypto/AI dashboard, a streaming service with an
auto-playing hero carousel, a game, a template from a component gallery, or a "tech demo" of effects.
The marketing sites in the UI library (UI §1 #1 Linear, #2 Stripe, #3 Raycast) are exactly the gradients,
mesh backgrounds and glass we are *not* making; the useful lessons there are UI §1 #9 Cron (typographic
precision, calm) and UI §3 #26 Paco Coursey (fine lines, calm contrast, instant interactions), UI §3 #32
Maggie Appleton (editorial UI) and UI §4 #38 Aesop (warm earthy palette, unhurried browsing).

---

## 2. Anti-slop list (hard rules; each is a review item)

A PR that does any of these is rejected at design review (§14). The lint in §13 catches the mechanical ones.

| # | Never | Do instead |
|---|---|---|
| S-1 | Purple/blue/teal gradient heroes, mesh or aurora backgrounds, gradient text | Flat paper or ink background; colour comes from covers |
| S-2 | Glassmorphism: `backdrop-filter` blur, translucent frosted panels (incl. the reader chrome) | Solid surfaces; reader chrome is solid ink at 94 % opacity, no blur |
| S-3 | Emoji as icons or decoration in UI copy (✨🚀📚) | Lucide line icons with a text label (§8). The only emoji allowed is a profile avatar the user picked (user content) |
| S-4 | Identical card grids with drop shadows and rounded-2xl corners for everything | Covers stand on a shelf board with a 3 px radius and a hairline; lists are lists; shadows only on overlays (§5.4) |
| S-5 | Lorem ipsum, "Item 1", fake numbers, placeholder avatars in shipped UI or screenshots | Real copy from §10, real fixture titles (incl. Arabic) [GD AP-11] |
| S-6 | Decorative icons with no meaning (a sparkle beside a heading, an icon on every list row) | An icon only when it names an action or a state, always with text or an accessible name |
| S-7 | Centered-everything marketing layouts (big centered headline + subline + two buttons) | Start-aligned content on a grid. Centering is allowed only on one-decision screens: setup, picker, PIN |
| S-8 | Generic greetings and filler: "Welcome back!", "Let's get started", "Oops! Something went wrong", "Unleash…", "Seamless" | Say what is there and what to do (§10) [UX-ERROR-002] |
| S-9 | Marketing banners, auto-rotating carousels, "featured" slabs sold by a source | On a phone Home opens on "Continue reading" [LIB-UX-001]. On a desktop the owner chose the **stage** (§7, 2026-12-25): real works from the chosen sites, moved only by the reader, with "Continue reading" in sight under it |
| S-10 | Pill-shaped everything, chunky 3D buttons, neon focus glows | 8 px control radius, flat fills, a 2 px solid focus ring (§5) |
| S-11 | Arabic as an afterthought: smaller, lighter or squeezed beside Latin; letter-spaced; italicised; all-caps Latin labels next to it | Equal visual weight and x-height parity; no tracking on Arabic; no faux italic; no `uppercase` on labels [BRAND §8.2, §8.4; GD AP-09, AP-10] |
| S-12 | Mechanically mirrored images, logos, numerals or media controls | Mirror only directional icons; never mirror covers, pages or the clock/search icons (§8) [BRAND §8.3] |
| S-13 | Spinners for everything, skeletons that shimmer forever, a spinner that never turns into an error | Loading rules in §9: nothing < 400 ms, static skeleton of the real layout, a percentage past 10 s, an explicit error state [UX-PERF-001, MOT §13 #17] |
| S-14 | Colour-only state (a red dot means error) | Icon + text + colour [UX-A11Y-017, DS-ANTI-020] |
| S-15 | Placeholder text as the only label | A visible label above every field [DS-ANTI-021]; the search box alone (`SearchField`) says it with its icon, its words and an accessible name |
| S-16 | More than two type families in the UI, or a third accent colour | Two families (Plex for UI, Naskh/Literata for content) and one accent [GD AP-02, AP-17; BRAND §12 #7, #8] |
| S-17 | Stock/AI imagery or illustrations of "people reading" in empty states | Empty states are a sentence and an action; the only images in the app are covers and pages [BRAND §12 #14, #22] |
| S-18 | Toasts for errors that need action, or toasts that stack | Inline errors where the problem is; a single toast queue only for confirmations ("Added to shelf") [DS-PATTERN-033/034] |

---

## 3. Typography

### 3.1 Families (self-hosted, no font CDN)

| Role | Arabic | Latin | Package (`@fontsource`, OFL) | Why |
|---|---|---|---|---|
| Interface (all app text, buttons, labels, numbers) | **IBM Plex Sans Arabic** 400 / 500 / 600 | **IBM Plex Sans** 400 / 500 / 600 | `@fontsource/ibm-plex-sans-arabic`, `@fontsource/ibm-plex-sans` | Drawn as one family across both scripts, so weights and proportions match without guesswork — the "choose the two together" rule [BRAND §8.2; GD P-30, GD-ARABIC-021]. Plex Arabic stays legible at 13–15 px on phones. |
| Reading (EPUB text, work titles, the "Continue" card titles) | **Noto Naskh Arabic** (variable 400–700) | **Literata** (variable, optical sizes) | `@fontsource-variable/noto-naskh-arabic`, `@fontsource-variable/literata` | Naskh is the book hand Arabic readers expect for long text; Literata was drawn for long reading on screens. Both carry a calm, bookish voice distinct from the UI face. |

Fallback stacks (tokens `--font-ui`, `--font-read`):
`--font-ui: "IBM Plex Sans Arabic", "IBM Plex Sans", "Segoe UI", system-ui, sans-serif;`
`--font-read: "Noto Naskh Arabic", "Literata", "Iowan Old Style", Georgia, serif;`
(Arabic fonts first in both stacks: their Latin glyphs are never used because the Latin face follows and
`unicode-range` subsets make the browser pick per script.)

Loading [PERF-FRONTEND-009]: only the `arabic` and `latin` subsets; WOFF2 only; `font-display: swap` for the UI
face, `font-display: swap` for reading faces (the reader shows text immediately, re-flows once); preload exactly
two files (Plex Arabic 400 and 600) from `index.html`. Budget: ≤ 350 KB of fonts on first load; the reading faces
load only on the reader and work routes. Numerals use `font-variant-numeric: tabular-nums` in counters, lists of
chapters and the scrubber.

### 3.2 Scale (rem at a 16 px root; Arabic one step larger for x-height parity [BRAND §8.2])

| Token | Use | Latin size / line | Arabic size / line | Weight |
|---|---|---|---|---|
| `--text-caption` | metadata, chip labels, timestamps | 12 / 16 | 13 / 20 | 400 |
| `--text-small` | secondary lines, helper text | 14 / 20 | 15 / 24 | 400 |
| `--text-body` | default UI text, buttons | 16 / 24 | 17 / 28 | 400 (buttons 500) |
| `--text-lead` | list titles, card titles (reading face) | 18 / 26 | 19 / 30 | 500 |
| `--text-title-3` | section headings ("Continue reading") | 20 / 28 | 21 / 32 | 600 |
| `--text-title-2` | screen titles | 26 / 32 | 28 / 40 | 600 |
| `--text-display` | the title on the stage (reading face, desktop only) | 44 / 52 | 48 / 64 | 600 |
| `--text-title-1` | the work title on the work page (reading face) | 32 / 40 | 34 / 50 | 600 |

Implementation: the size tokens are defined once with `:root` values for Latin and overridden under
`:lang(ar)`; components never pick a script-specific size themselves [DS-PATTERN-005]. Minimum text size is
12 px Latin / 13 px Arabic, and nothing that must be read is below 14 px Arabic on a phone [BRAND §8.8 small-size
test]. Hierarchy comes from size, weight and space — never from capital letters, letter-spacing or colour alone
[BRAND §8.4]. No `letter-spacing` on any text in Arabic; no `text-transform: uppercase` anywhere (S-11).
Mixed-script lines (an English title inside Arabic UI) are wrapped in `<bdi>` and keep their own font via the
stack.

### 3.3 Reading typography (EPUB; injected by the reader, Readium CSS as the reference for user settings [LIB-EBOOK-015])

| | Arabic book (`dir=rtl` or `lang=ar`) | Latin book |
|---|---|---|
| Face | Noto Naskh Arabic | Literata |
| Default size | 20 px × `font_scale` | 18 px × `font_scale` |
| Line height | `line_height` + 0.3 (default 1.9) — diacritics and descenders need room [BRAND §8.4] | `line_height` (default 1.6) |
| Measure | max 34 em | max 66 ch |
| Paragraphs | first-line indent 1.5 em, no extra space between paragraphs; `text-align: start` (never `justify` with kashida stretching [BRAND §8.4]) | indent 1.5 em, `text-align: start`, `hyphens: auto` |
| Margins | inline 6 vw on phones (min 20 px), centred column on desktop | same |

---

## 4. Colour

All colours are semantic tokens in `frontend/src/styles/tokens.css`; components never contain hex/rgb values
[DS-PATTERN-002/012, DS-ANTI-001]. Themes switch by `[data-theme="light"|"dark"]` on `<html>` with `system`
following `prefers-color-scheme`, set before first paint by an inline script that reads `localStorage` (no theme
flash) [DS-PATTERN-050, UX-PERS-001]. One accent — **henna** (حنّاء), a red-brown taken from paper, leather and
ink, not from tech blue — and it is rare: the primary action of a screen, progress, the bookmark in the reader and the
active navigation item. Everything else is ink on paper.

### 4.1 Interface tokens (contrast measured with the WCAG 2.x formula, 2026-12-19)

| Token | Light | Dark | Checked pair → ratio (light / dark) |
|---|---|---|---|
| `--color-bg` (page) | `#F4EFE6` paper | `#16140F` ink | — |
| `--color-surface` (raised: sheets, dialogs, menus) | `#FBF8F2` | `#201D17` | — |
| `--color-surface-sunk` (bands) | `#EAE3D6` | `#100F0C` | — |
| `--color-fill` / `--color-fill-strong` (quiet controls: secondary buttons, chips, search; hovered) | `#E7DECE` / `#E0D5C3` | `#2A261E` / `#38332A` | text and muted text ≥ 4.5 on both |
| `--color-plank` (the shelf's board, §7.0; decorative) | `#CBBDA6` | `#453D30` | — |
| `--color-text` | `#1F1A14` | `#ECE4D6` | on bg 15.08 / 14.58; on surface 16.29 / 13.31 |
| `--color-text-muted` | `#5C5246` | `#B0A592` | on bg 6.67 / 7.57; on sunk 5.98 / — ; on surface — / 6.92 |
| `--color-border` (hairline, decorative only) | `#DCD2C2` | `#2E2A23` | 1.31 / 1.29 — never the only boundary of a control |
| `--color-border-strong` (inputs, toggles, focusable boundaries) | `#8E8170` | `#7A6F5F` | on bg 3.32 / 3.74 (≥ 3:1, WCAG 1.4.11) |
| `--color-accent` (fill of the one primary action, progress) | `#9E3F1C` | `#E58A5C` | as text on bg 5.76 / 7.12; on surface 6.23 / 6.50 |
| `--color-on-accent` | `#FFF8EF` | `#1A0F08` | on accent 6.26 / 7.28 |
| `--color-focus` (focus ring) | `#1F1A14` | `#ECE4D6` | 15.08 / 14.58 |
| `--color-success` | `#356338` | `#8CC48A` | on bg 6.13 / 9.09 |
| `--color-warning` | `#7F5300` | `#E0B45C` | on bg 5.84 / 9.51 |
| `--color-danger` | `#A1262A` | `#F08A80` | on bg 6.49 / 7.58 |
| `--color-scrim` | `rgb(22 20 15 / 48%)` | `rgb(0 0 0 / 60%)` | — |
| `--color-progress-track` | `#DCD2C2` | `#38322A` | progress fill is accent (≥ 3:1 against the track is not required: progress also has a text value) |

Links are `--color-text` with a 1 px underline offset 3 px (not accent), so the accent keeps its meaning.
Selection: accent at 25 % opacity. Forced-colours mode: every boundary uses `CanvasText`/`Highlight`
system colours; the focus ring stays visible [DS-PATTERN-052].

**The stage's colour (§7).** The ground is the hue of the book's cover at one fixed lightness (`--stage-lightness` 0.36
light, 0.28 dark) with its chroma capped (`--stage-chroma`), so `--color-on-stage` `#FFF8EF` and its muted
`#DCD3C6` stay readable on every hue (≥ 5.5, `tokens.test.ts`). Without a cover, or in a browser without relative colours, it
is `--color-stage` (`#3B3127` / `#2A231B`). Inside the stage and its top bar the interface tokens take these values
(`life.css`), so components need no second look and the primary button is the light one.

### 4.2 Reading themes (EPUB text and the reader around it)

| Theme | Page bg | Text | Muted | Link | Text ratio |
|---|---|---|---|---|---|
| `light` (paper) | `#FAF7F0` | `#1F1A14` | `#5C5246` (7.14) | `#8A3615` (7.49) | 16.14 |
| `sepia` | `#F0E4CC` | `#3A2D1E` | `#6A5741` (5.46) | `#7E3212` (7.09) | 10.59 |
| `dark` (night) | `#100F0D` | `#D6CDBD` | `#9C927F` (6.23) | `#E39A72` (8.33) | 12.16 |

Pictures inside a book stand on the text colour in `dark`: a transparent title page or drawing is black ink meant for
white paper and would vanish on the night background.

**Highlight (phase 5, O-30):** one style in every theme, `--color-reading-highlight` — paper `#ECD9AE`
(text 12.42, link 5.77), sepia `#E2C994` (text 8.27, link 5.53), night `#3D3322` (text 7.86, link 5.39) — drawn
behind the text **plus** a 1 px underline in `--color-reading-muted`, so a highlight is never colour alone. No
colour picker. Region highlights on page images are a 2 px outline in `--color-reader-chrome-accent`.

Page images (manga, PDF) sit on `--reader-canvas: #000000` in every theme (a black surround is what manga readers
expect and it hides letterboxing) [LIB-MANGA-006]. Reader chrome: `--reader-chrome-bg` `#0B0A09` at 94 % opacity,
text `#F2EEE6` (17.10), muted `#A8A093` (7.64), accent `#E58A5C` (7.65). No blur (S-2).

### 4.3 Profile colours (avatar circles; text `#FFF8EF` on each)

`forest #2F5D46` (7.18) · `olive #58662A` (5.95) · `clay #9A4A2F` (5.87) · `sky #2D5F80` (6.51) · `plum #6B3A5E`
(8.33) · `sand #80622A` (5.39). Names stay as in the contract (`ProfileColor`); values change only here.

---

## 5. Space, shape, depth, layers

### 5.1 Spacing (one scale, 4 px base) [DS-ANTI-002]

`--space-1` 4 · `--space-2` 8 · `--space-3` 12 · `--space-4` 16 · `--space-5` 24 · `--space-6` 32 · `--space-7` 48 ·
`--space-8` 64 (px). Screen gutters: 16 phone, 24 tablet, 32 desktop. Vertical rhythm between sections: 32
(phone) / 48 (desktop). Generous negative space is a feature [GD AP-24].

### 5.2 Radius [DS-PATTERN-006]

`--radius-cover` 3 px (books have near-square corners) · `--radius-control` 8 px (buttons, inputs, chips) ·
`--radius-sheet` 16 px (top corners of bottom sheets, dialogs) · `--radius-round` 999 px (avatars and the
scrubber thumb only).

### 5.3 Borders and rules

Hairline `1px solid var(--color-border)` separates sections and list rows like rules in a printed index.
Text fields and selected choices use `--color-border-strong`; other controls are fills (§7.0). No double borders, no border + shadow on the same element.

### 5.4 Elevation [DS-PATTERN-007]

Two levels only. `--elev-0`: none — everything on the page, including covers and cards. `--elev-overlay`:
`0 1px 0 rgb(31 26 20 / 6%), 0 16px 40px rgb(31 26 20 / 18%)` (dark: `0 16px 40px rgb(0 0 0 / 55%)`) for dialogs,
sheets, menus and the toast — things that truly float.

### 5.5 Layers [DS-PATTERN-009]

`--layer-sticky` 10 (search field, work header on scroll) · `--layer-nav` 20 · `--layer-reader-chrome` 30 ·
`--layer-overlay` 40 (scrim + dialog/sheet/menu) · `--layer-toast` 50.

### 5.6 Breakpoints [DS-PATTERN-010, DS-PATTERN-017]

Read from the same tokens [DS-TOKEN-013]: phone < 640 · tablet 640–1023 · desktop ≥ 1024 (top bar appears) · wide ≥ 1280.
A window from 768 px used with a mouse (`pointer: fine`) is a desktop too: half a laptop's screen shows the same design as
the whole of it, and a tablet keeps its own layout. The `lg` variant (`styles/index.css`) and `DESKTOP`
(`lib/useMediaQuery.ts`) hold that one condition. Components prefer
container queries for their own layout.

**A desktop is not a wide phone** (owner request 2026-12-22: «كل شيء ضيق»). Every screen shares one page width,
`--page-max` (1760 px), with 32 px side padding; only running text keeps a reading measure (`max-w-prose`), and only
the setup steps and the note editor stay narrow. Width is spent on content, not on stretched rows: covers use the
shared grid in `components/coverGrid.ts` (152 px minimum, 176 px at wide), plain lists go to two columns at wide, and a
screen with a summary or an index puts it in a sticky side column.

---

## 6. Motion

Tokens (Carbon's documented values [MOT §6]): `--dur-fast` 110 ms (state changes, chrome show/hide) ·
`--dur-moderate` 150 ms (menus) · `--dur-slow` 240 ms (sheets, dialogs) · `--ease-standard`
`cubic-bezier(0.2,0,0.38,0.9)` · `--ease-enter` `cubic-bezier(0,0,0.38,0.9)` · `--ease-exit`
`cubic-bezier(0.2,0,1,0.9)`. Entering and exiting use different curves [MOT §13 #4].

Rules:
- Only `transform` and `opacity` animate [MOT §8; MOT §13 #5]. Nothing animates `width/height/top/left`.
- **Allowed motion:** press/hover colour change (`--dur-fast`); menu fade + 4 px translate; dialog
  and sheet fade + 8 px translate from the bottom (sheets) or none (dialogs, fade only); reader chrome fade;
  the progress bar filling once when a value changes; and the §6.1 vocabulary below. Nothing else.
- **Page turns are instant.** No slide, curl or crossfade between manga pages or PDF pages; a transition that
  delays the content is an anti-pattern [MOT §13 #20]. Scrolling is native (no smooth-scroll library) [MOT §13 #15].
- No parallax, no gradient skeleton shimmer, no stagger beyond the §6.1 cap [MOT §13 #1, #10, #18].
- Interruptible: any motion yields to input immediately [MOT §13 #19].
- **Reduced motion** [UX-A11Y-005, DS-PATTERN-054, MOT §9, MOT-A11Y-001]: under `prefers-reduced-motion: reduce`
  every spatial transform is removed and durations drop to 0.01 ms, except non-spatial opacity feedback which
  stays at ≤ 110 ms so state changes are still perceivable [MOT §13 #11]. Tested by toggling the OS setting.
- RTL: a translate that suggests direction uses the logical sign (`calc(var(--dir-sign) * 8px)`, with
  `--dir-sign` = 1 in LTR and −1 in RTL); bottom sheets are direction-neutral.

### 6.1 Calm, but alive (owner request 2026-12-20: "the interface is too silent")

The first version kept motion to the minimum and the owner found it lifeless. The character stays *calm, papery,
exact*; what changes is that the interface now **answers** every touch and **places** every new screen. Each item
has a purpose (MOT §13 #1) and lives in `frontend/src/styles/life.css` (lead-owned, like `tokens.css`); components use
its classes and never write their own keyframes, durations or curves.

| Class / mechanism | What moves | Purpose | Reference |
|---|---|---|---|
| View Transitions on route change (`<Link viewTransition>` / `navigate(to, { viewTransition: true })`) | the main column cross-fades with an 8 px rise (200 ms, expressive entrance); the navigation (`view-transition-name: os-nav`) stays still | you see where you went; no white flash | MOT-NAV-016, -018, -019; pattern #5/#6 |
| Shared cover (`view-transition-name: os-cover` on the tapped cover and on the work page's cover) | the cover grows into the work page | continuity list → detail | MOT-NAV-007; pattern #4 |
| `.os-enter` | a screen's content on first mount: fade + 8 px rise, once | the screen arrives instead of popping | pattern #1 |
| `.os-stagger` + `--i` | items of one row/list, 35 ms apart, capped at 8 steps (≤ 280 ms) | the eye reads the row in order | pattern #13, MOT §13 #18 |
| `.os-press` | 0.97 scale on `:active` for buttons, rows and covers | the tap registered | UX-FB-002, MOT-MICRO |
| `.os-lift` | covers rise 3 px under a pointer (transform only, no shadow) | "this opens" | MOT-MICRO-006 (calmer) |
| Sliding indicators | the nav accent rule, shelf/section tab underlines and the `Segmented` thumb slide to the new item; the `Switch` knob slides | the state moved, not jumped | pattern #21, MOT-LAYOUT-001 |
| `.os-pop` | a one-shot bump of an icon or badge when something is added or a count rises | it worked | MOT-MICRO-005, -012 |
| Inline success state | a save button shows a check + «حُفظ» / "Saved" for 1.5 s instead of a toast | confirmation where you looked | MOT-MICRO-001; pattern #27; S-18 |
| `.os-breathe` | static skeleton blocks fade 100 % ↔ 55 % slowly | still loading, without a gradient shimmer | S-1, S-13 |
| `.os-fill` | a progress line fills once on first paint, from the inline-start side | progress reads as progress | §6 |
| `.os-stage-cover` / `.os-stage-text` | one step of the stage: the next book comes 40 px from the end side, the previous from the start side; the ground's colour follows | which way you went | §7 |
| Row arrows | a row scrolls by 85 % of what is visible (native smooth scrolling; at once under reduced motion) | the covers you saw stay in sight | NN/g, horizontal scrolling |
| `.os-tint` + `--cover-tint` | the *Continue reading* lead item sits on a band of the page colour mixed with 16 % of its cover's colour | colour comes from covers (§1, S-1) | — |

Rules: never on page turns (still instant); nothing delays content (a route transition starts after the new screen
has rendered; MOT §13 #20); nothing replays on refetch or re-render (#28); all of it is interruptible (#19). Under
reduced motion the tokens remove every spatial part (rise, lift, scale, stagger, shared cover) and keep ≤ 110 ms
opacity feedback (#11). Browsers without View Transitions simply navigate (#26).

---

## 7. Layout, screen by screen

### 7.0 Two ideas carry the whole app (rework, 2026-12-26)

1. **The cover lights the room.** Wherever a page is about *one* book, that book's cover gives the page its ground: the
   desktop stage, the first book of Home on a phone, the head of the work page at every width, the open site on Discover.
   One mechanism: `Stage` / `useStageGround` (`components/Stage.tsx`) and `.os-stage` in `life.css`, which fix the lightness
   (so text is readable on any cover) and remap the interface tokens; components need no second look. One stage a page, always
   its first element. The bars above and the phone browser's own bar take the colour too. Every other page stays paper.
2. **The shelf.** Covers stand on a board (`--plank-h`, `--color-plank`) that runs on under the gaps between them; how far a book
   is read is the part of the board under it filled with the accent; the title is the shelf's label under the board. One
   component, `BookTile`, in one of two lists, `COVER_GRID` or `COVER_ROW` (`components/coverGrid.ts`). There is no
   ribbon and no second progress line on a cover.

Everything around these two is quiet: secondary buttons, chips, the search box and segmented controls are a **fill**
(`--color-fill`), not an outline; pressed = ink. Outlines are left to text fields and selected choices. A page says each fact
once (source and language in one place, not three). Its first line is `PageHeader`: the title, the page's own buttons and, on a
phone, the avatar. An empty state is a sentence standing on an empty board (`EmptyState`), and its one action.

**Navigation**: five destinations, Home · Discover · Search · My shelf · Updates, at the foot of a phone and in the tablet's
rail (on a desktop, search is the box in the top bar). What belongs to the person is behind their avatar (`AccountMenu`):
Settings, Downloads, Following, Switch profile.

General: one language at a time — the active profile's UI language; never side-by-side Arabic/English labels
(each language is its own full version of the screen [GD-ARABIC-004]). Content titles appear in whatever
language the source gives, isolated with `<bdi>`. Logical CSS only [DS-PATTERN-015, UX-PERS-002].

**Navigation shell** [UX-NAV-001, UX-NAV-006, UX-NAV-013]
- Phone/tablet: bottom bar, 6 destinations always labelled (الرئيسية · بحث · اكتشف · رفّي · التحديثات · الإعدادات / Home ·
  Search · Discover (Lucide `Compass`, since the Discover slice) · My shelf · Updates · Settings; «التحديثات» since phase 4, O-24, Lucide `Bell` with the `count` Badge at the
  icon's inline-end top corner), 64 px + `env(safe-area-inset-bottom)`, solid `--color-bg` with a top hairline, active item in
  accent text with a 2 px accent rule above it. No floating action button.
- Desktop (since 2026-12-25, was a 232 px sidebar): a sticky 72 px top bar (`--header-h`): the wordmark (text "OneShelf" in
  Plex 600 — the Arabic name is an open owner decision, §15), Home · Discover · My shelf · Updates as words with a 2 px line
  sliding under the open one (the count Badge beside Updates), then at the end search drawn as the field it opens (gone on the
  search page, which has the field), Settings as an icon, and the avatar with the "Switch profile / تبديل الملف" menu.
  While a page has a stage the bar takes the stage's colour. Anything sticky below it starts at `--header-h`.
- Skip link ("تخطَّ إلى المحتوى" / "Skip to content") and landmarks on every screen.

**Setup (first run)** — the one place with a stepped flow [UX-NAV-007]. One column, max 420 px, no box. Step 1: the
title, "1 من 2" under it, then the book being made standing on a board (it takes the colour, avatar and name as they
are chosen), then name, avatar, colour, language. Step 2: choose and repeat the PIN over one keypad (the field it types
into has a border), what the PIN protects and the reset command. No illustration.

**Profile picker** ("مين يقرأ؟" / "Who's reading?") [FEAT-PERS-006] — each person is a book standing on the shelf:
a 2:3 binding in their profile colour with a hinge line, the avatar on the front and the name under a rule in the
reading face. One board runs the width of the screen under each row. The PIN note ("محمي برمز", lock icon) sits under
the board. 1–2 people stand large, 4 two by two on a phone, otherwise three to a shelf; on a desktop one row of up to
eight. Centred: the choice is the content. Arrow keys move focus in visual order (RTL-aware).
- The owner sees "إدارة الملفات" / "Manage profiles" as a quiet text link below.
- With accounts on (ARCHITECTURE §4.6) it lists only who signed in on this device, with a secondary button
  "الدخول بحساب آخر" / "Sign in with another account" and one muted line saying so.

**Sign-in** (accounts on; also what a new device shows first) — one column, max 420 px (400 px on desktop), the title
standing on a board (`AuthShell`, shared with change password): username, password, one full-width primary button, a
"نسيت كلمة المرور؟" / "Forgot your password?" disclosure. It names nobody. While the owner allows it, a
secondary button "إنشاء حساب" / "Create an account" swaps the form for name, username, password and repeat, nothing
more; picture and colour are chosen for the person and changed later in Settings. Settings › Profiles then lists the
people the current person added, with the username as the muted line and "هذه القائمة لك وحدك." / "Only you see this
list." above it.

**PIN pad** [UX-FORM-011/012] — phone: a bottom sheet; desktop: a dialog. Masked dots (4–8) on a fill inside
`<bdi dir="ltr">`; the 3×4 keypad (1–9, then empty · 0 · backspace) in LTR order in both languages (S-12); keys are
fills 64 px tall; real `<input inputmode="numeric">` so a hardware keyboard and paste work. A wrong PIN turns the dots
and their edge `--color-danger`, with an icon and the tries left. Locked: keys disabled, and between the dots and the
keys a lock icon with the countdown in a polite live region. "نسيت الرمز؟" / "Forgot the PIN?" disclosure below.

**Home** [LIB-UX-001, FEAT-MEDIA-001/002/005]
- *Phone and tablet*: the first *Continue reading* item is the page's **stage**, at the very top: the profile's name (the
  `h1`, not a greeting, S-8) and the avatar, the title in the reading face, chapter and percentage, a progress line, the one
  primary button «تابع: الفصل 12» / "Continue: Ch. 12" (full width on a phone), and the cover standing on the stage's lower
  edge (under the words on a phone, beside them on a tablet). Nothing else on it.
- With nothing in progress the stage holds one pick from the profile's sites (the desktop stage's list), stepped by two
  arrows with "1 من 12"; it never moves by itself. With no picks there is no stage: the name, then the empty state.
- The other Continue items are a shelf row below (`COVER_ROW` + `BookTile`, progress on the board, "chapter · percent").
- *Desktop*: the stage holds the picks (below), then *Continue reading* as a shelf row that is half as tall: each item
  is a panel (a fill) that holds the small cover with its title and "chapter · percent" beside it, and the panel's lower edge
  is the board that shows how far it is read. Sections stand 48 px apart, rows 24 px between covers. Two site rows of one or
  two books stand side by side from 1280 px. The first five sites have rows; «الجديد في بقية مواقعك» / "New on your other sites" opens the rest. The name is a heading for screen readers.
- *Recently on your shelf* (up to 12, "عرض الرف" / "Open shelf") and one *New on {source}* row per site of the profile's
  Discover are `COVER_ROW` rows at every width. Section headers carry no counts.
- A site whose list fails has no row. All the failed ones are named in one muted line after the rows, with one retry;
  Discover itself shows each site's error. A site whose last request failed is still asked: "unavailable" is a result,
  not a reason to leave it out.

**Stage** (`features/stage`) — *desktop*: one large work: cover (`--stage-h`), what the list is, title, author, three lines of
description (fewer where the title leaves less room, never half a line), one primary button «افتح صفحته» / "Open its page" and the site's name; the words and the
button keep together, centred against the cover. At the end stand up to five next covers, small and all one size
(`--stage-next`), so one book asks for attention; they are buttons too (only whole covers: one that does not fit is left out,
the arrows still reach it), with "1 من 12" and the two arrows right above them. On Home: up to 12 works with covers from the profile's Discover sites, in turns, «اقتراحات من
مواقعك» / "Picks from your sites"; what is shown never moves while slow sites answer. A cover with enough pixels opens it
(`coverQuality.ts`), small ones follow, strips on a plain card come only when there is nothing else; works rated above
"safe" and testimony of violence stay in the rows, not here. A small cover is drawn at most 1.25× its own pixels. A long
title, and every title in a narrow window, is `text-title-1` on up to three lines instead of being cut at the display size; a long joined name breaks between its words. It never
moves by itself, asks for no list the rows do not, and is not there when no site has anything. *Phone and tablet*: one
book, its title, author and button, the cover standing on the lower edge.

**Discover** — the title, «اختر المواقع» / "Choose sites" as a quiet button, and one row of site chips (sideways on a phone)
are on the open site's stage, followed by its newest: one book on a phone or tablet, up to six on a desktop (four below
1280 px), smaller (`--stage-h-compact`). The grid goes on from there, so no book is shown twice.

**Search** [UX-SEARCH-009/010, UX-CM-005]
- One large `SearchField` at the top, sticky; a submit button appears only while the words differ from what was searched.
  Search runs **on submit**, not per keystroke (ARCHITECTURE §7.3). A pasted link from a supported site opens the book.
- *Before a search*: this profile's recent searches (kept on the device, newest first, 8 at most, each removable, «امسح
  الكل»), then the sites asked, as fills that lead to their newest on Discover (a site Discover cannot show is plain
  text), then one line about links.
- *«الأقرب لبحثك»* comes first: the titles closest to the words (no Arabic marks or article, أإآ as ا, ى as ي, ة as ه,
  no case). One board, the first book tall and the others shorter, each with title, author and site beside it. Its place
  is held while sites answer; after 2.5 s (at once for an exact title) it shows what is in and only adds at the end.
  With no close title by 6 s it gives the place up and stays away.
- Then one shelf per site (`SectionHeader` with count and arrows, `COVER_ROW` of `BookTile`s; author, and the language
  only when it is not the profile's first), in the fixed order of `sourceOrder` (the profile's first content language;
  Arabic words take the Arabic order). «المزيد من {source}» is the last thing on the board.
- Above them, quiet chips الكل · مانجا وقصص مصورة · كتب, only when the sites asked hold both, and one line «جاوب 12 من
  27 موقعًا» (announced when the search starts and ends).
- Sites that did not answer sink below, each with its message and retry; sites that found nothing are named in one line
  at the end. Desktop: a sticky 12rem index of the sites with their counts.
- `/` moves to the search field from any screen, on Latin and Arabic keyboard layouts.

**Work page** (rework 2026-12-26)
- Stage at the top at every width (§7.0), on the cover's colour. Phone: cover (128 px) centred, then title (reading
  face, smaller for very long titles), original title, creator, one line of facts, the primary button full width
  ("تابع: الفصل 41" / "ابدأ القراءة"), then one row of actions, icon over word: الرف · مفضّل · أُكمل · متابعة · خيارات.
  Pressed is a filled tile behind the glyph (hearts and bells fill in) and heavier words, never colour alone. From a
  tablet the cover stands on the stage's lower edge beside the text; on a desktop the title is display size and the
  actions sit beside their words.
- Facts are said once: source (attribution [LIB-UX-024]), language, chapter count, «للبالغين فقط», and for a book how
  much is read. With more than one track the language is said by the choice in the chapters' header instead.
- Under the stage: the description (2 lines on a phone, 3 wider, "المزيد"), new chapters, then the chapters at once.
  The header is one line: title and "حُدّثت قبل …", order, refresh, and one downloads `Menu` (all, unread, the
  Downloads page, delete files). Then, only when they apply: the language choice, the preferred group.
- Chapter rows (56 px): number or title, a caption with date, group and state. The chapter being read is filled and
  says «أنت هنا»; read ones are muted with a check; new ones say «جديد». Above 30 rows a "اذهب إلى فصل" field jumps to
  a number. Two columns at wide when no chapter has several uploads; windowed over 200 rows [PERF-FRONTEND-013].
  External rows show the external-link icon and «عند الناشر». Progressive catalogue (3asq): rows appear as they arrive.
- A book has no list: "التفاصيل" says type, format, language, its page at the source and the server copy.
- Organise is last on a phone and a side column on a desktop.

**Shelf** ("رفّي" / "My shelf")
- Three lines before the books: `PageHeader` «رفّي», the section tabs, then the view as four `Chip`s (الكل · أقرأ الآن ·
  مكتملة · المفضّلة; pressed = ink). The sort is a quiet button that says the current choice (a native select; under
  360 px its icon only). Phone: search is an icon in the header that opens the `SearchField` on its own line (Escape
  closes and clears). From 768 px the field and the sort stand at the end of the chips' line.
- `BookTile` on boards in `COVER_GRID`; title two lines, author one. The "⋯" never covers a cover on touch: it sits at
  the end of the author's line, under the board, and titles keep two lines so one row's buttons line up. With a mouse it
  appears on the cover's end corner on hover or focus. A followed work with new chapters carries the `new` Badge.
- Empty views say what is missing and offer one action (search, show all works, clear search).
- Over 60 works, books off screen are not drawn (`content-visibility`) and nothing animates in.

**Updates** ("التحديثات" / "Updates", `/updates`) — the inbox [UX-FB-010]. `PageHeader` (with the avatar on phones) and a
quiet link "المتابَعة". By local day under section headers (اليوم · أمس · date); "تعليم الكل كمقروء" sits at the end of the
first header. A row: cover, title in the reading face, what arrived in words ("3 فصول جديدة: 60 إلى 62"; a broken run lists
the first three and "…"), and one direct action "اقرأ الفصل 60" (under the words on a phone, at the end from tablet). Unread
is a bold title + dot + the word "غير مقروء" (never colour alone, S-14). The row opens the work; reading marks that row read.
One column, two or three on wide screens. Empty: `EmptyState` with "المتابَعة" (the header link is then left out).

**Following** ("المتابَعة" / "Following", `/following`) — reached from Updates and Settings (O-24). Same rows: cover, title,
"{source} · {language}", new chapters in words when there are any, the check state as a line with an icon, "الإشعارات
متوقفة" when off. A '⋯' `Menu` per row: notifications, "افحص الآن", "إلغاء المتابعة". An unfollowed row stays with "تراجع"
until the undo window ends.

**Work page, follow** (phase 4) — one of the stage's actions: "متابعة" / "Follow", then "تتابعه" / "Following" with a
`Menu` (notifications; "تنزيل الفصول الجديدة" only when the household allows downloads of that source, INV-9; unfollow
with Undo). Several followable tracks open a `Sheet` with one row each. One line under the actions says what following
means now. Nothing renders for a work that cannot be followed (O-22). New chapters are listed above the chapter list.

**Reader** — full screen, no shell (§11 for ergonomics).
- Chrome hidden by default after the first page shows; tap the middle zone, press `m`/Enter, or move the mouse to show it.
  Both bars keep their content in a centred 45rem column. Top: the way back, named by where it goes (chevron, work title,
  chapter under it, one wide target), and full screen where the browser has it. Bottom, under the thumb: the place in words
  ("صفحة 3 من 18"), the scrubber [UX-MEDIA-002], then tools as glyph + word: previous chapter · bookmark · highlights ·
  settings · next chapter, in the work's direction. A book has a progress line instead of a scrubber, and contents. Hidden
  chrome is `inert`.
- Settings sheet: page mode as three small diagrams; direction and side-by-side only when pages are turned; fit. For EPUB:
  a sample of the page that follows every choice, size and line spacing as sliders with a step button at each end, theme
  swatches "ص Aa" on their paper, font, width. No second close button. [LIB-UX-017]
- End of chapter: the one book on the colour of its cover (`.os-stage`): cover, title, "انتهى الفصل 12", one large button
  "الفصل التالي" with the chapter under it (focused), then "تعليمه كمقروء", "العودة إلى العمل" and the credit line (source and
  groups, required by MangaDex). With no next chapter it says so and offers "تابع لتعرف بالفصول الجديدة". [LIB-UX-018]
- Waiting and error states stand in the middle of the black canvas with a worded way back in the corner.

**Settings** (redesigned 2026-12-20, ui-refresh; owner: "make the settings more organised") — the old single
6,700 px page becomes a **hub of short pages** [UX-NAV-001, UX-NAV-009, UX-NAV-003]. Routes `/settings` and
`/settings/:section`; the old `/settings#<id>` links redirect to `/settings/<id>`.
- *Sections, grouped* (group headings `--text-title-3`, muted): **لك / You** — ملفي / My profile · المظهر / Appearance
  · القراءة / Reading; **البيت / Household** (owner) — الملفات / Profiles · الأمان / Security · المصادر / Sources
  (members see Sources read-only only when a source offers a choice); **الخادم / Server** (owner) — التخزين والنسخ
  الاحتياطي / Storage and backup · الاستيراد / Import; **روابط / Shortcuts** — التنزيلات / Downloads · المتابَعة /
  Following (plain links to their screens, external-arrow-free).
- *Phone hub*: it starts with the person (96 px avatar, name in the reading face, "ملفي، العربية"), which opens My
  profile. Then the groups under small muted headings: one row each, a 20 px muted icon, the name, **the current value
  at the row's end** ("حسب الجهاز", "3 ملفات", "8 من 11 تعمل", "متاح 412 GB") and a chevron. 56 px, hairlines between
  rows only, no boxes.
- *Phone* (< 1024): `/settings` is the index; a section is its own page with a back link «الإعدادات» above the
  section title. *Desktop* (≥ 1024): two panes inside the content area — the index as a 256 px column at
  inline-start (quiet 44 px names with icons; the current one on a fill with an accent 2 px rule at inline-start and
  `aria-current="page"`, values hidden) and the open section beside it, max 720 px; `/settings` opens «ملفي».
- *Inside a section*: `SettingGroup`s of `SettingRow`s (`features/settings/SettingRow.tsx`): label + one muted
  line at inline-start, the control at inline-end (stacked under the text on phones for wide controls). Toggles are
  real switches [UX-PERS-007]. Long editors move out of the page: the avatar grid opens in a `Sheet` from an
  "تغيير" / "Change" row; changing the PIN opens a `Dialog` from a row; a profile's content filter and hidden
  sources open in a `Sheet` from that profile's row. A save shows the inline success state (§6.1), not a toast.
- Source rows keep name, status in words with an icon ("يعمل" / "Working", "الموقع يمنع الوصول الآلي" / "The site blocks
  automated access", "لا يمكن الوصول إليه من هذا الخادم" / "Not reachable from this server") and the attribution line
  when it says more than the name, in one bounded line; the detailed controls of a source open on demand (disclosure per
  row, UX-NAV-010), never all at once. Sources that need attention come first (warning colour and words), those that are
  off last; the order holds for the visit. Above 8 sources: a search box by name and two filter chips, "تحتاج انتباهًا
  (n)" / "Needs attention" and "موقوفة (n)" / "Off". The hidden-sources sheet has the same search.

**Monitoring** ("المراقبة" / "Monitoring", `/monitor`, owner only, ARCHITECTURE §4.7) — its own page, reached from
Settings › Shortcuts (the row exists for the owner only; anyone else gets the not-found screen). First the PIN pad, in
the page, max 22.5rem, every time; then a "أقفل الآن" / "Lock now" button beside the title. Three plain figures (free
on the disk, all saved files, everyone but the owner against their total), then the accounts as a hairline-separated
list, most space first after the owner: name and username, one state in words with an icon when there is one, last
activity, and two figures: space, with a 4 px neutral meter (ink on track; danger only at the limit, which the words
also say), and the downloads of the last 24 hours, which have no limit and so no meter. No charts, no cards. "إدارة" /
"Manage" opens a `Sheet` with the two switches, the account's own limits (empty = the general limit) and, below a
rule, cancelling and deleting; deleting files asks in a `Dialog` that says what stays. The people an account added are
one line with a number, never a name.

**Downloads** ("التنزيلات" / "Downloads", `/downloads`) — reached from Settings and the work page. Two sections, "جارٍ" and
"انتهى", side by side at wide. A row: cover (from the shelf; the title stands in otherwise), title, chapter and source, the
state in words with an icon, a progress line under a running one, why a waiting or failed one is so, and a quiet "إلغاء" or
"إعادة المحاولة" at the end. The owner also sees who asked; a paused queue is one filled line with "استئناف". Empty:
`EmptyState` with "رفّي".

**Storage & backup** (Settings section for the owner, "التخزين والنسخ الاحتياطي" / "Storage and backup", phase 3) —
one block per storage root (database, cache, saved files, backups): name, state in words with an icon at the row's
end, free and total space in `<bdi>` with Western digits over a 4 px meter. An unavailable root explains "القرص غير متصل؛ لم يُحذف شيء" / "Disk not connected;
nothing was deleted" and offers "اعتماد هذا القرص" / "Use this disk" behind a confirmation dialog. Below: the pause
switch, the minimum-free-space field, the backup switch, time and retention fields, the backups list (date, size,
checked or not) and one secondary button "نسخ احتياطي الآن" / "Back up now". Toggles follow §7 Settings (label at
inline-start, control at inline-end).

**Phase 5 — Organise** (plan `docs/plan/phase-5.md`; components `Chip` and `Field` from §13)
- *Shelf area*: under the screen title of Shelf, Collections, a smart shelf and History, the same text tabs as the
  shelf views — الرف · المجموعات · السجل / Shelf · Collections · History (`ShelfSectionNav`). The shell's four
  destinations do not change.
- *Collections*: each collection is a short shelf: up to four covers on a board, the name, the count, one line of
  description and a "⋯" (rename, move, delete); one to four shelves a row (`CoverRun`). Smart shelves follow in the same
  form with what matches now. Each of the two has a `SectionHeader` with its "new" button (in the empty state when there
  is none). A collection's or smart shelf's page: tabs, name, its actions, count, then the shelf grid; members hidden by
  the filter are one muted line, never named.
- *Work page*: "تنظيم" / "Organise", last on a phone (one summary line that opens) and a side column on a desktop:
  collections and "أضف إلى مجموعة", tags, note preview and link, "العلامات والتمييزات (n)", "تصحيح البيانات". Blocks
  separated by hairlines, quiet buttons, no boxes, no accent.
- *Note*: a single column (max 720 px), one large `Field` in the reading face, Save as the one primary action.
- *Reader*: a bookmark toggle in the top bar (the ribbon icon, filled in the chrome accent when set); a list
  Sheet of this chapter's bookmarks and highlights. EPUB selection shows a small action bar above the selection
  (Highlight · Highlight with note), in the chrome colours; page images offer "Highlight this page" and, with a
  pointer, a drawn rectangle.
- *History* (redesigned 2026-12-23; owner: the old one was cluttered): one figure, **time read**, in words in
  `--text-display` — 24 hours of actual reading make one day, so "يومان و5 ساعات و12 دقيقة" — with the same total in
  minutes on one muted line. No streaks, days read, chapters finished, top works, periods or charts. Then the days
  ("اليوم" · "أمس" · date) as headings over a rule; **one row per work per day**: small cover, title, the chapter (or
  "3 فصول، آخرها الفصل 14"), the time in a column at the end and a "⋯"; two columns at wide. On desktop the figure stays
  beside the list. Pausing and clearing sit in the "⋯" of the page header; while paused, one line says so with
  "استئناف السجل" / "Resume history". The clear dialog says what is kept.

---

### 7.1 Phones and tablets (owner request 2026-12-20: «تحكمه افضل للجوالات والتابلتات»)

Touch is the main way this app is used (phone in bed, tablet on the sofa), so every control is designed for a
thumb first [UX-NAV-006, UX-A11Y-006, UX-A11Y-012].
- **Tablet portrait (640–1023 px) gets a navigation rail**, not the phone's bottom bar: an 80 px column at
  inline-start with the five destinations as icon + label stacked (labels always visible), the same sliding accent
  indicator, the profile avatar at the bottom; content gets the full height. Phones (< 640) keep the bottom bar.
- **The phone bottom bar steps aside while you scroll down** a long list and comes back on any scroll up, on
  reaching the end, or on focus inside it (MOT pattern #40; transform only; never on screens shorter than two
  viewports; always visible under reduced motion is NOT required — it moves without animation instead).
- **Sheets are touch objects**: a visible 36 × 4 px grab handle at the top (in a 44 px tall grab area) and a drag
  down to close — the sheet follows the finger with `transform`, closes past 30 % of its height or a fast flick,
  springs back otherwise. The close button stays (UX-A11Y-012: every gesture has a button).
- **Coarse pointers** (`@media (pointer: coarse)`): every interactive control is ≥ 44 × 44 px (IconButton, Chip,
  Menu items, Segmented segments, small `sm` buttons become `md`); the '⋯' row menus are always visible (no
  hover-only affordance); hover-only styling never hides information.
- **Reader on touch** (§11 still binding): a page follows the finger during a horizontal swipe in paged mode
  (`transform`, up to the screen width, with resistance at the first/last page) and either completes the turn —
  the next page then appears instantly, no slide animation of the new page — or springs back when the swipe is
  short or slow; vertical movement and pinch never start a drag. On the first open of the reader on a touch device
  a one-time overlay shows the three tap zones for *this work's* direction as panels with arrows
  («السابق · القائمة · التالي»), mentions swiping and has a «فهمت» button; dismissed
  by any tap and never shown again on that device. Chrome buttons are 48 px on touch and 56 px on tablets; the
  scrubber has a 44 px tall hit area.
- Grids breathe at tablet widths: shelf/home covers `minmax(132px, 1fr)` from 640 px.

## 8. Iconography and numerals

### 8.1 Icons

`lucide-react` only (already a dependency), stroke 1.75, sizes 20 (UI) and 24 (reader chrome), colour
`currentColor`. Icons name actions or states (S-6); an icon without visible text is an `IconButton` with a
required accessible name and a tooltip on hover/focus [UX-A11Y-013]. No filled/duotone mixing, no custom
illustration set.

### 8.2 Direction [BRAND §8.3 item 3, DS-ANTI-012]

Mirrored in RTL: back/forward chevrons and arrows, "next/previous chapter", list disclosure chevrons, the scrubber
fill direction **of the UI**. Not mirrored: search, settings, clock, check, lock, external-link, download,
play/pause shapes, covers, page images. **Inside the reader, page-turn icons, tap zones, swipe and the scrubber
follow the work's reading direction, not the UI direction** — an English UI reading an RTL manga turns pages to
the left (§11).

### 8.3 Numerals [BRAND §8.3 item 2 — decide once, be consistent]

Decision: **Western digits (0–9) for all data** in both languages — chapter numbers, page counters, sizes, times,
PIN — formatted with `Intl` locale `ar-u-nu-latn` in Arabic. Reason: sources publish chapter numbers in Western
digits, the PIN pad is a physical keypad, and mixing digit systems on one screen reads as a mistake. Arabic-Indic
digits typed by the user are still accepted everywhere (PIN, search, page jump).

---

## 9. Loading, empty and error states

Timing rule [UX-FB-003, UX-PERF-001, UX-PERF-009]: under 400 ms show nothing new (no flash); 400 ms – 10 s show a
**static skeleton of the real layout** (same sizes as the content, so nothing jumps [UX-PERF-002,
DS-PATTERN-031]) or, for a single action, the button's own inline spinner with its label kept; over 10 s (a PDF
download) show a determinate bar with a percentage and what is happening. Every loading state has a terminal
error state with a retry [MOT §13 #17]. Empty states are a sentence + one action, no illustration
[DS-PATTERN-032]; they distinguish *nothing yet*, *no results* and *filtered out*.

Errors say what happened, why if known, and what to do, near where it happened [UX-ERROR-002, LIB-UX-029]; one
failing source never blanks the others [UX-ERROR-005]; raw codes and server text are never shown
(ARCHITECTURE §9).

## 10. Copy (real strings; Arabic written first)

Voice: plain, warm, short; second person singular; no exclamation marks; no "Oops"; no blame. Arabic is modern
standard Arabic with a light, friendly register, proofread by the owner (native speaker) before release
[BRAND §8.5, §8.8]. Placeholders in `{braces}`; plurals through `tn()` (Arabic: zero/one/two/few/many/other).

| Key (area) | Arabic | English |
|---|---|---|
| `profiles.title` | مين يقرأ؟ | Who's reading? |
| `profiles.pin.title` | أدخل رمز {name} | Enter {name}'s PIN |
| `profiles.pin.wrong` (plural) | الرمز غير صحيح. بقيت {n} محاولات. (محاولة واحدة / محاولتان / 11 محاولة) | Wrong PIN. {n} tries left. |
| `profiles.pin.locked` | محاولات خاطئة كثيرة. جرّب بعد {time}. | Too many wrong tries. Try again in {time}. |
| `profiles.pin.forgot` | نسيت الرمز؟ أعد تعيينه من جهاز الخادم بهذا الأمر: | Forgot the PIN? Reset it on the server with: |
| `home.continue.title` | تابع القراءة | Continue reading |
| `home.continue.empty` | لا شيء قيد القراءة بعد. ابحث عن عمل وافتح أول فصل. | Nothing in progress yet. Find a work and open its first chapter. |
| `home.continue.empty.action` | ابحث | Search |
| `home.continue.resume` | الفصل {chapter} · صفحة {page} | Ch. {chapter} · p. {page} |
| `home.continue.next` | التالي: الفصل {chapter} | Next: Ch. {chapter} |
| `search.hint` | ابحث في العاشق وMangaDex ونور بوك وغوتنبرغ، أو الصق رابط عمل. | Search 3asq, MangaDex, Noor Book and Project Gutenberg, or paste a link to a work. |
| `search.none` | لا نتائج لـ «{q}» في {source}. جرّب كلمة أقصر أو العنوان بالإنجليزية. | No results for “{q}” on {source}. Try a shorter word or the English title. |
| `search.filtered` | بعض النتائج مخفية بإعدادات المحتوى لهذا الملف. | Some results are hidden by this profile's content settings. |
| `search.source.rateLimited` | طلب {source} منّا التمهّل. نعيد المحاولة بعد {seconds} ث. | {source} asked us to slow down. Retrying in {seconds}s. |
| `search.source.robots` | {source} لا يسمح بالبحث الآلي، فأوقفناه. الصق رابط العمل بدلًا من ذلك. | {source} doesn't allow automated search, so it's off. Paste a link to the work instead. |
| `search.catalogBuilding` | نجهّز فهرس {source} لأول مرة، وقد يأخذ دقائق. ستظهر النتائج وحدها. | Preparing the {source} catalogue for the first time. It can take a few minutes; results will appear on their own. |
| `shelf.empty.all` | رفّك فارغ. أضف عملًا من صفحته بزر «إلى الرف». | Your shelf is empty. Add a work from its page with “Add to shelf”. |
| `shelf.empty.favorites` | لا مفضّلات بعد. | No favourites yet. |
| `shelf.empty.filtered` | لا شيء على رفّك يطابق «{q}». | Nothing on your shelf matches “{q}”. |
| `work.catalog.loadingOlder` | نحمّل الفصول الأقدم… ({n} حتى الآن) | Loading older chapters… ({n} so far) |
| `work.catalog.stale` | تعذّر تحديث قائمة الفصول. هذه النسخة المحفوظة من {time}. | Couldn't refresh the chapter list. Showing the copy saved {time}. |
| `work.unit.external` | عند الناشر | On the publisher's site |
| `work.remove.confirm` | إزالة «{title}» من رفّك؟ يبقى تقدّمك في القراءة محفوظًا. | Remove “{title}” from your shelf? Your reading progress is kept. |
| `reader.page.failed` | لم تُحمَّل هذه الصفحة. | This page didn't load. |
| `reader.page.removed` | لم تعد هذه الصفحة موجودة في {source}. ربما أُزيلت من هناك. | {source} no longer has this page. It may have been removed there. |
| `reader.page.retry` | أعد المحاولة | Try again |
| `reader.offline` | لا نصل إلى المصدر الآن؛ الصفحات المحفوظة فقط تعمل. | The source can't be reached; only saved pages open. |
| `reader.external` | هذا الفصل منشور عند الناشر فقط. | This chapter is only on the publisher's site. |
| `reader.external.open` | افتحه عند الناشر | Open on the publisher's site |
| `reader.book.preparing` | نجهّز الكتاب… {percent}٪ ({received} من {total}) | Preparing the book… {percent}% ({received} of {total}) |
| `reader.book.preparing.slow` (after 4 s) | قد يطول أول فتح لكتاب كبير، وبعده يفتح فورًا. يمكنك الخروج، والتنزيل يكمل وحده. | The first open of a large book can take a while; after that it opens at once. You can leave, the download carries on. |
| `reader.book.invalid` | ملف الكتاب تالف أو محمي بكلمة مرور، فلا يمكن فتحه هنا. | The book file is damaged or password-protected, so it can't be opened here. |
| `reader.book.tooLarge` | الكتاب أكبر من الحد المسموح ({size}). | This book is larger than the {size} limit. |
| `reader.noor.unreachable` | لا يصل الخادم إلى نور بوك الآن. يمكنك فتح الكتاب على موقعهم. | The server can't reach Noor Book right now. You can open the book on their site. |
| `reader.end.title` | انتهى الفصل {chapter} | End of chapter {chapter} |
| `reader.end.next` | الفصل التالي | Next chapter |
| `reader.conflict` | وصلت إلى {where} على {device} قبل {time}. | You reached {where} on {device} {time}. |
| `reader.conflict.go` / `.stay` | اذهب إلى هناك / ابقَ هنا | Go there / Stay here |
| `settings.saved` | حُفظ | Saved |
| `settings.filter.readonly` | يحدّد {owner} إعدادات المحتوى لهذا الملف. | {owner} sets the content settings for this profile. |
| `errors.SOURCE_FAILED` | ردّ {source} بشيء لم نفهمه. ربما تغيّر الموقع؛ أخبر صاحب الخادم. | {source} sent something we couldn't read. The site may have changed; tell the server's owner. |
| `errors.INTERNAL` | حدث خطأ في الخادم (الرمز {id}). أعد المحاولة، وإن تكرّر فأخبر صاحب الخادم. | The server hit an error (code {id}). Try again; if it keeps happening, tell the server's owner. |

P4/P5 own the remaining strings; every new string follows this voice and gets both languages in the same PR.

---

## 11. Reader ergonomics [LIB-MANGA-006, LIB-UX-017/018, UX-A11Y-012, UX-MEDIA-002]

**Direction comes from the work** (`ReaderContext.reading_direction`, overridable per reader session), never from
the UI language.

| Mode | Tap zones (thirds of the width) | Swipe | Keys |
|---|---|---|---|
| Paged, RTL (manga, Arabic books, Arabic PDFs) | **left third = next**, right third = previous, middle = chrome | finger moves left → right = next (the next page comes in from the left, as in a printed manga) | ← next, → previous; Space / PageDown next; Shift+Space / PageUp previous |
| Paged, LTR | right third = next, left third = previous, middle = chrome | finger moves right → left = next | → next, ← previous; same Space/Page keys |
| Long strip (webtoon / vertical) | middle tap = chrome; no page-turn zones (scrolling is the navigation) | native scroll | ↓/↑ scroll 10 %, Space/Shift+Space one screen minus 64 px, Home/End |

- The scrubber fills in the work's direction (an RTL work's scrubber starts at the right) and has a visible
  label and value text "صفحة 3 من 18" / "Page 3 of 18" [UX-MEDIA-002]; keyboard arrows on it also follow the work
  direction. Every gesture has a button alternative (chrome buttons, the scrubber) [UX-A11Y-012].
- **Fit modes**: `width` (page fills the width, scrolls vertically if taller — phone portrait default for manga),
  `height` = **whole page** visible (contain; desktop and landscape default, PDF default), `original` (1:1, pans).
  Native pinch-zoom is never disabled (`touch-action` allows it); double-tap toggles 2× at the tap point in paged
  mode.
- **Long strip** (default for manhwa/manhua/webtoons, `reading_direction = vertical`): pages stacked with **no
  gap** (webtoons are drawn as one continuous strip), width capped at 720 px on desktop (1120 px with fit = width) and centred on the black
  canvas, height placeholders reserve the last known aspect ratio (default 2:3 manga / 1:4 strips) so nothing jumps
  [PERF-FRONTEND-004]. Only a window of pages is mounted (3 before, 6 after) [PERF-FRONTEND-013].
- **Paged manga**: one page at a time, and two facing pages on a wide landscape screen when the whole page fits
  (`spread = auto`; "One" and "Two" are the other choices). The first page and any page wider than tall stand alone,
  the rest pair up in the work's direction and turn together; the counter reads "4–5 / 18", the first of the two is
  saved, and a drawn highlight works on one page. When nothing scrolls, the mouse wheel turns one page per gesture, but
  never leaves the chapter. A full screen button sits in the top bar where the browser has it (key `f`).
- **PDF** (Noor Book): paged, fit = whole page, direction from the book (`rtl` for Arabic books); the same chrome as
  manga; while the file is downloading the reader shows `reader.book.preparing` with a determinate bar.
- **EPUB**: vertical scrolling inside the sandboxed iframe, chapter navigation buttons in the chrome, TOC in a
  sheet; tap zones are off (text selection and links must work); keys ←/→ follow the book's `dir` for
  previous/next spine item.
- Safe areas: chrome and the end card respect `env(safe-area-inset-*)`; the canvas extends under them.
- The first page is never hidden behind chrome, a dialog or a progress fetch; the conflict dialog appears only
  after the page is visible (ARCHITECTURE §8.5).
- Screen readers: each page image has `alt` "صفحة {n} من {total}" / "Page {n} of {total}"; page changes are
  announced through one polite live region, throttled to one announcement per second [UX-A11Y-004].

---

## 12. Accessibility (WCAG 2.2 AA; the bar for every PR) [DS-A11Y-002]

- Full keyboard operation, including the reader and the PIN pad; no traps [UX-A11Y-001]; dialogs use the native
  `<dialog>` element with `showModal()` (focus containment and `inert` background for free), labelled by the title,
  described by the description, focus restored on close [UX-A11Y-003, DS-PATTERN-024, DS-ANTI-019].
- Focus ring: `outline: 2px solid var(--color-focus); outline-offset: 2px` on `:focus-visible`, everywhere, never
  removed, never covered by sticky elements [UX-A11Y-002, DS-PATTERN-053, DS-ANTI-008].
- Targets: ≥ 44 × 44 px for primary touch targets (nav, reader buttons, PIN keys, list rows) and never below
  24 × 24 px [UX-A11Y-006].
- Text resizes to 200 % and reflows at 320 px width without loss; spacing overrides do not break layout
  [UX-A11Y-007, UX-A11Y-016].
- Status is never colour-only [UX-A11Y-017]; contrast pairs in §4 are enforced by the token test (§13).
- Live regions for async status (search per source, PIN lockout countdown, book preparing) [UX-A11Y-004].
- `lang` and `dir` on `<html>` from the profile; every foreign-script fragment in `<bdi>` with its own `lang` when
  known [UX-PERS-002].
- Reduced motion per §6; forced colours per §4.1.
- `axe-core` runs in the Vitest suites named in the phase plan [DS-A11Y-003]; it is necessary, not sufficient
  (manual keyboard + screen-reader pass in the design review).

---

## 13. Implementation contract (files, components, enforcement)

- **`frontend/src/styles/tokens.css`** (owner: P0-FE; read-only for P4/P5 — a change goes through the lead): every
  token in §3–§6 as CSS custom properties: primitives first, then semantic tokens for `light`/`dark`, the three
  reading themes, the reader canvas/chrome, profile colours, type scale (+ `:lang(ar)` overrides), spacing, radius,
  elevation, layers, motion (+ reduced-motion overrides). Tailwind 4's `@theme` maps utilities onto these variables
  so `bg-surface`, `text-muted`, `p-4`, `rounded-control` etc. are the only way to style [DS-TOKEN-013,
  DS-ANTI-018].
- **`frontend/src/styles/fonts.css`** (P0-FE): `@font-face` imports from the four `@fontsource` packages, subsets
  `arabic` + `latin` only.
- **`frontend/src/styles/tokens.test.ts`** (P0-FE) — the token test [DS-PATTERN-056]: parses `tokens.css`; asserts
  every semantic token exists in both UI themes and every reading token in all three reading themes; computes
  the contrast of each pair listed in §4 (≥ 4.5:1 text, ≥ 3:1 `--color-border-strong`/focus/accent-as-boundary);
  asserts the reduced-motion block sets every `--dur-*` to ≤ 0.01 ms; asserts the Arabic type sizes are ≥ the
  Latin ones and ≥ 13 px.
- **`frontend/scripts/check-design.mjs`** (P0-FE), run by `npm run lint` after Biome: fails on, outside
  `src/styles/`: hex/`rgb(`/`hsl(` colour literals [DS-ANTI-001]; physical-direction CSS or utilities (`left:`,
  `right:`, `margin-left`, `padding-right`, Tailwind `ml-/mr-/pl-/pr-/left-/right-/text-left/text-right/
  rounded-l/rounded-r`) [DS-ANTI-012]; `backdrop-filter`/`backdrop-blur` (S-2); `gradient` utilities or
  `linear-/radial-gradient(` (S-1); `uppercase`/`tracking-*`/`letter-spacing` (S-11); Extended_Pictographic emoji
  in `.tsx`/`.ts` outside `src/features/profiles/avatars.ts` (S-3); `shadow-*` utilities other than
  `shadow-overlay` (S-4); `lorem`/`ipsum` anywhere (S-5). Each rule prints the DESIGN.md rule number.
- **Components** stay the small set from the phase plan §5.5 (Button, IconButton, Spinner, Skeleton, ErrorState,
  EmptyState, Cover, Avatar, Dialog, Segmented) plus `Sheet` (bottom sheet on phones, dialog on desktop) and
  `ProgressLine`, `Badge` (phase 4) and from phase 5 `Chip` (toggle with `aria-pressed`, or removable with a labelled remove
  button; selected = ink fill `bg-text`, never accent) and `Field` (labelled input or textarea with hint and error,
  `dir="auto"`) — about a dozen, nothing speculative [DS §9.2, DS-ANTI-014/015]. Button variants: `primary`
  (accent fill — at most one per view), `secondary` (a quiet fill; ink when pressed), `quiet` (text only), `danger`; sizes
  `md` (44 px) and `sm` (36 px, desktop only) [DS-ANTI-004]. Every component ships its full state matrix: default,
  hover, active, focus-visible, disabled, loading, error where relevant [DS-ANTI-006].
- `Menu` (`components/Menu.tsx`) is the one menu: a WAI-ARIA menu button. The trigger slot takes a `Button` or `IconButton`;
  items are `menuitem` or, with `checked`, `menuitemcheckbox`. Arrows wrap, Home/End jump, Escape and Tab close with focus
  returned, an outside press closes, and a checkbox item keeps the menu open. The panel is a popover in the top layer and
  places itself: under the trigger, over it where the bottom bar would cover it, never off the screen. `ItemMenu` is the '⋯' trigger around it.
- `Badge` (`components/Badge.tsx`) is the one small chip, in two tones. `count`: an ink chip (`bg-text text-bg`) with a
  number, hidden at 0, "99+" above 99, `dir="ltr"` so Arabic never moves the plus (S-12); used on the Updates
  destination, placed at the icon's inline-end top corner. `new`: an accent chip with a short text such as "12 new" /
  "12 جديد" (`follows.badge.short`), one line, never truncated, sized to fit the 104 px shelf cell; used on a work
  tile's cover. The chip is decorative (`aria-hidden`); the full phrase ("12 new chapters") is `sr-only` text placed
  after the title, and the nav link's `aria-label` carries the count [DS-PATTERN-019]. No other badge look is added.
- `Cover` draws the fallback for a missing image as the title set in the reading face on `--color-surface-sunk`
  inside the same 2:3 box — not a generic icon. In a tile (`lg`) it reads like a title page: from the top, at the
  start, a short rule under it, the same on Home, Discover and the shelf; small covers centre it.
- A clamped title carries `dir="auto"` and `os-title` on the clamped element itself (not a `bdi` inside): the "…" then
  stands at the title's own end, the text keeps to the page's side, and a word longer than the box breaks.
- The site chips on Discover are one sideways-scrolling row on a phone, however many sites there are, with the open
  site scrolled into view; they wrap on a tablet, and are one row with arrows on a desktop's stage.
- `RowArrows` / `useRowArrows` (`components/RowArrows.tsx`) are the one pair of arrows for a sideways row on a desktop.

## 14. Design review (acceptance step for P0-FE, P4, P5)

Each frontend PR attaches screenshots of every screen it changed at **390 × 844** and **1440 × 900**, in
**Arabic/light** and **English/dark** (the reader also in sepia and with an RTL and an LTR work), taken from the
dev server with fixture data (any browser's device mode; no new dependency). The lead reviews them against:

1. The anti-slop list §2 — every row, S-1 … S-18, answered "pass" or fixed.
2. Typography §3 (two families, Arabic sizes, no tracking/uppercase, `<bdi>` on mixed text).
3. Colour §4 (one accent use per view; links not accent; no colour-only state).
4. Layout §7 for that screen on both widths; RTL and LTR each look *designed*, not mirrored.
5. Motion §6 with reduced motion on.
6. Copy §10 voice; no string missing in either language.
7. Accessibility §12: keyboard pass, axe green, focus visible on every control shown.

`npm run lint` (incl. `check-design.mjs`) and the token test must be green before review.

## 15. Open design decisions for the owner

- **Arabic name / wordmark.** Branding is the owner's call (ARCHITECTURE §9). Until decided the wordmark is the
  Latin "OneShelf" in Plex 600 in both languages; an Arabic-led bilingual lockup is recommended once a name exists
  [BRAND §8.1, §8.8].
- **Home density.** Phase 1 shows two rows; a "Discover" row arrives only in phase 6.

## 16. References used

UI §1 #1–#3 (counter-examples), UI §1 #9, UI §3 #26, #32, UI §4 #38 · DS §9.2, DS-TOKEN-013, DS-A11Y-002/003,
DS-PATTERN-002/005/006/007/009/010/012/015/017/024/031/032/033/034/050/052/053/054/056, DS-ANTI-001/002/004/006/008/
012/014/015/018/019/020/021 · UX-NAV-001/006/007/013, UX-SEARCH-009/010, UX-FB-003, UX-ERROR-002/005,
UX-PERF-001/002/009, UX-A11Y-001/002/003/004/005/006/007/012/013/016/017, UX-PERS-001/002/007, UX-MEDIA-002,
UX-CM-004/005, UX-FORM-011/012 · MOT §6, §8, §9, §13 (#1, #4, #5, #11, #15, #17, #18, #19, #20), MOT-A11Y-001 ·
LIB-UX-001/017/018/024/029, LIB-MANGA-006, LIB-EBOOK-015 · BRAND §8.1–§8.6, §8.8, §12 (#1, #7, #8, #14, #22),
BRAND-ARABIC-012 · GD P-30, GD-ARABIC-004/021, GD AP-02/05/09/10/11/17/24 · FEAT-PERS-006,
FEAT-MEDIA-001/002/005 · PERF-FRONTEND-004/009/013. Contrast ratios in §4 were computed, not taken from a
reference. No reference covers Arabic UI font metrics for these exact faces: the sizes in §3.2 are a starting
point that the design review checks on real phones.
