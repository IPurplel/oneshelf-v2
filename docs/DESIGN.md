# OneShelf v2: design contract

Binding for every file under `frontend/`: looks, layout, motion and words. Behaviour and API come from
`docs/ARCHITECTURE.md` and the phase plans. Rewritten 2026-12-27, when the owner asked for a completely new design; it
replaces the paper, terracotta and serif direction. Tokens live in `frontend/src/styles/tokens.css`, and `/dev/design`
shows every component.

## 1. Identity: the ribbon

OneShelf is one household's shelf, read in bed, on a sofa and at a desk. The covers on it are loud and nobody chose them
to match. So the interface owns one small thing and keeps everything else quiet.

**The ribbon** (اللسان, the cloth tongue sewn into a book) marks a place. It hangs from a line and means "you are here".
It is used for three things and no others:

1. **In a book**: the reading line at the foot of a cover is filled as far as the book is read, and the ribbon hangs at the
   page reached (`PlaceLine`). A finished book has the whole line and no ribbon. A book not begun has neither.
2. **In the app**: it hangs at the open destination in the bottom bar and the top bar, and comes in from the start edge of
   the rail and the settings index.
3. **In a list of chapters or a book's contents**: it comes in from the start edge at the chapter being read. One ribbon
   to a list: where one file holds several entries, it is at the first.
4. **On "Who's reading?"**: it hangs over the person this device is on now.

It is never a badge, a bullet, a button, a loading sign or decoration. If it does not mark a place, it is not there.

Around it:

- **Sage paper and green ink.** A cool, slightly green ground is far from most cover art, so covers keep their own colour
  on it, in light and in dark. The ribbon is mulberry (توتي), the one accent.
- **A book opens on its endpaper.** A page about one book takes that cover's hue as a flat tint: pale in the light theme,
  deep in the dark one (the stage, §7).
- **Titles in Kufam**, a face drawn from early Kufic whose Latin was made with its Arabic, so «ثلاثية غرناطة» and "One Piece"
  have the same voice. Everything else is Plex.

Directions tried on real covers and rejected (2026-12-27): a saffron band like a manga obi, which fought every warm cover;
indigo margins on blue-grey, which read as any app.

## 2. Never (each row is a review item)

`check-design.mjs` catches the mechanical ones.

| # | Never | Instead |
|---|---|---|
| S-1 | Gradients, mesh backgrounds, gradient text | Flat colour; colour comes from covers |
| S-2 | Glass, backdrop blur, frosted panels | Solid surfaces; reader chrome is solid ink |
| S-3 | Emoji as icons or decoration | Lucide icon with words. A profile's own avatar is user content |
| S-4 | Card grids with shadows; a box around every group | Space and one hairline. Shadows only on overlays |
| S-5 | Lorem ipsum, "Item 1", invented numbers | Real strings and real titles |
| S-6 | An icon that names nothing; an icon on every row | An icon for an action or a state |
| S-7 | Centred marketing layouts | Start-aligned. Centre only one-decision screens (setup, who is reading, PIN) |
| S-8 | Greetings and filler ("Welcome back", "Oops") | Say what is there and what to do |
| S-9 | Banners, carousels that move by themselves | The stage moves only when the reader moves it |
| S-10 | Pills everywhere, 3D buttons, glows | 10 px controls, flat fills, a 2 px focus ring |
| S-11 | Uppercase, letter-spacing, faux italics; Arabic smaller or lighter than Latin | Size and weight |
| S-12 | Mirrored covers, numerals, clocks, media controls | Mirror only directional icons (§8) |
| S-13 | Spinners for everything, shimmer | The timing rules in §9 |
| S-14 | State by colour alone | Words or an icon, and colour |
| S-15 | A placeholder as the only label | A visible label; `SearchField` is the one exception |
| S-16 | A third type family on a screen, a second accent | Kufam and Plex; book text has its own faces |
| S-17 | Stock, AI or "people reading" pictures | The only pictures are covers and pages |
| S-18 | Toasts for errors, stacked toasts | Errors where they happened; one toast, for confirmations |
| S-19 | A small label over a heading; facts joined with "·"; an arrow after link text; a coloured strip on a panel's edge | Delete it, or give each fact its own place |
| S-20 | The same fact twice on a screen | Say it once, where it is used |
| S-21 | A row of controls between the reader and the first cover that could be a menu | One line of controls at most under a title on a phone |

## 3. Type

### 3.1 Families (self-hosted, OFL, WOFF2, `arabic` + `latin` subsets)

| Token | Face | For |
|---|---|---|
| `--font-title` (`font-title`; `h1`, `h2` by default) | Kufam (variable) | screen and section names, a work's title at `title-3` and larger, a cover's stand-in, the wordmark |
| `--font-ui` (default) | IBM Plex Sans Arabic; its Latin is Plex Sans | everything else, titles in lists and tiles included |
| `--font-read` (`font-read`) | Noto Naskh Arabic, Literata | the text of a book, quotations from it, the reader's own notes. Never an interface title |

Kufam runs without its `liga` set (the token does it), so a final yeh keeps the usual shape: «رفّي», «في». Do not turn it on.
The faces for the interface and titles are 283 KB together (budget 350 KB); the reading faces load only where there is book text.

### 3.2 Scale (px, size / line)

| Token | Latin | Arabic | Use |
|---|---|---|---|
| `text-caption` | 12 / 16 | 13 / 20 | metadata, navigation labels |
| `text-small` | 14 / 20 | 15 / 24 | secondary lines, tile titles on a phone |
| `text-body` | 16 / 24 | 17 / 28 | default, buttons, tile titles from a tablet up |
| `text-lead` | 18 / 26 | 19 / 30 | row titles, descriptions on a stage |
| `text-title-3` | 20 / 28 | 22 / 32 | section names on a phone |
| `text-title-2` | 26 / 32 | 28 / 42 | screen names on a phone, section names on a desktop |
| `text-title-1` | 34 / 42 | 36 / 54 | screen names on a desktop, a work's title on a phone |
| `text-display` | 48 / 56 | 50 / 72 | a work's title on a desktop stage; one figure |

A screen uses three or four of these. Weights: 400, 500, 600; the wordmark alone is 700. Components never pick a size per
script. Running text is at most `max-w-prose`.

## 4. Colour

Colours come only from tokens. Contrast is measured (WCAG 2.x) and `tokens.test.ts` keeps it.

### 4.1 Interface

| Token | Light | Dark | For |
|---|---|---|---|
| `bg` | `#EBF0E8` | `#131C17` | the page |
| `surface` | `#F8FBF6` | `#1D2822` | overlays, text fields |
| `surface-sunk` | `#E1E8DE` | `#0D1410` | a well, a picture's empty box |
| `fill` / `fill-strong` | `#DCE4D9` / `#CFD9CC` | `#25322B` / `#324139` | quiet controls, and their hover |
| `text` | `#15231C` | `#E4EBE2` | 14.09 / 14.33 on `bg` |
| `text-muted` | `#47574D` | `#A9B8AD` | 6.63 / 8.41 on `bg`; at least 5.2 on every ground |
| `accent` | `#A3195B` | `#F28DB2` | 6.38 / 7.65 on `bg`; `on-accent` on it 6.91 / 8.13 |
| `border` | `#CDD8CA` | `#2A3830` | hairlines |
| `border-strong` | `#6F8075` | `#75877B` | a field's edge, 3.62 / 4.57 |
| `success` `warning` `danger` | `#1F6A3C` `#7A4E00` `#A8320F` | `#84CC98` `#E3B65A` `#FF9A78` | at least 4.5 on every ground, always with words |

The accent is for the ribbon, the reading line, the one primary button of a view, and the `new` badge. Links are ink with
an underline. Pressed and selected are ink (`bg-text text-bg`), never the accent.

**The stage** (§7) is derived: the cover's hue at a fixed lightness and a capped chroma, for the ground (`--stage-*`) and
for its text (`--stage-ink-*`, `--stage-muted-*`). At every hue its text has at least 9.1 (muted 7.2) in the light theme and
11.6 (7.5) in the dark one. Inside `.os-stage` the interface tokens are remapped, so components need no second look; its
primary button is ink. In forced colours, boundaries and the ribbon use system colours.

### 4.2 Reading themes

Light `#F6F8F3` / `#17211B`, sepia `#EFE3CB` / `#35291B`, dark `#0F1512` / `#CFD8CC`; text, muted and link at least 4.5 on the
page, text and link at least 4.5 on the highlight. The image reader's canvas is black in every theme and its chrome is
always dark, and so is its end card.

### 4.3 Profile colours

Six dark grounds (forest, olive, clay, sky, plum, sand) that carry light text at 4.5 or more. The names are an API contract.

## 5. Space, shape, layers

- **Space**: 4, 8, 12, 16, 24, 32, 48, 64. Inside a group 4 to 12, between groups 24 to 48: the gap between two groups is
  always clearly larger than any gap inside them.
- **Shape**: cover 2 px (paper is cut square), control 10 px, sheet 20 px, avatar round. Nothing else is round.
- **Lines**: one level of border. Rows are separated by a hairline or by space, not by boxes.
- **Elevation**: the page is flat; overlays have `shadow-overlay`. In the dark theme an overlay is also lighter.
- **Layers**: sticky 10, nav 20, reader chrome 30, overlay 40, toast 50.

### 5.6 Widths

Phone < 640, tablet 640 to 1023, desktop from 1024, wide from 1280. A window from 768 px with a mouse is a desktop too: use
the `lg:` variant and `DESKTOP` (`lib/useMediaQuery.ts`), never a width of your own. Page padding is 16, 20 from `md`, 32 from
`lg`; content fills up to `--page-max` (1760 px).

**A desktop is not a wide phone** (owner, 2026-12-22: «كل شيء ضيق»). The width goes to covers and second columns, not to
stretched rows, and not to an empty middle.

## 6. Motion

Calm but alive (owner, 2026-12-20: the interface was "too silent"). Motion answers the reader or shows where something went.

- 110 ms for presses and colour, 180 ms for menus and small moves, 240 ms for sheets and the sliding ribbon, 400 ms for the
  stage's change of colour. Strong ease-out in; exits are faster. Never ease-in.
- Only `transform` and `opacity` move. Hover movement only for a fine pointer. No smooth scrolling, no parallax, no count-up,
  no entrance on scroll. Turning a page in the reader is instant.
- One entrance per navigation: the root cross-fade. A row may use `.os-stagger` once. A list never replays on refetch.
- A cover being opened travels to the work page (`os-cover`).
- Reduced motion: durations go to 0.01 ms and distances to 0 through the tokens; opacity feedback stays.

### 6.1 Classes (`styles/life.css`)

`.os-press`, `.os-lift`, `.os-stagger` (children set `--i`), `.os-enter`, `.os-menu`, `.os-pop`, `.os-breathe`, `.os-fill`,
`.os-ribbon`, `.os-ribbon-side`. A component never writes its own keyframes, duration or curve.

## 7. Screens

**The shell.** Five destinations: Home, Discover, Search, My shelf, Updates. Phone: a 64 px bottom bar that steps aside on
the way down and returns on the way up. Tablet: an 80 px rail. Desktop: a sticky 72 px top bar with the wordmark, the places
as words, search as the field it opens, settings and the avatar. The ribbon slides to the open place. Behind the avatar:
Settings, Downloads, Following, Switch profile. Following is a part of Updates: it has the same
title line, and the ribbon stays at Updates. A skip link and landmarks on every screen. `/` goes to search.

**The stage** (`Stage`) is the first thing on a page about one book: Home on a phone, the picks on a desktop, the open site
on Discover, the work page, the end of a chapter. One per page. The bars above take its colour. With `place`, its lower edge
is the reading line and the ribbon hangs from it into the page.

**The first screen** at 390 x 844 and 1440 x 900 shows what the screen is for. On any screen of works, covers begin in the
upper third.

| Screen | Leads | Second | Phone | Desktop |
|---|---|---|---|---|
| Home | the book being read and its one button | the rest in progress, then what is new | short stage: words at the start, cover at the end (`w-28`), reading line at its foot; the next row's covers show whole in the first screen | stage of picks (owner, 2026-12-25) filled edge to edge, then Continue reading in the same screen |
| Discover | the open site's newest | the other sites | title with "Choose sites", one sideways line of site chips, one book, the grid | the same, stage in its compact height |
| My shelf | covers | the view and the order | the section tabs are the title line; one line of chips with the order at its end; covers by 160 px | one line: chips, then field and order at the end |
| Collections | the collections as short runs of covers | their actions | one to a row | two to four to a row |
| History | one figure: time read | the days | figure, then days | figure stays beside the days |
| Search | the field, then the closest titles | one row per site | sites that found nothing are one line at the end | results take the full width; the list of sites is a menu, not a column |
| Work | title, cover, one button | chapters | cover at the start, words beside it, button full width, actions, chapters | cover, words and actions together; chapters lead, organising is a narrow quiet column |
| Updates | what arrived, by day | reading it | one column | two or three columns |
| Following, Downloads | the rows and their state | the row's menu | one column | two columns |
| Settings | the list of sections with their values | one section | an index, each section its own page | index beside the section |
| Monitoring | three figures | accounts | list | list |
| Who is reading | the people | managing them | two or three to a row | one row |
| Setup, sign-in, PIN | one question | help | one column, max 420 px | the same, centred |
| Reader | the page | nothing | §11 | §11 |

**Owner decisions that stay**: the desktop home opens on picks from the profile's own sites and never moves by itself.
History is one figure, with no streaks and no charts. Settings is a hub of short pages, with the current value at the end of
each row. Failing sites are named in one line with one retry. A cover too small to be sharp is not drawn large.
The closest title in Search waits a moment (2.5 s at most) for a site that has the same title with a cover.

### 7.1 Touch

- A phone in one hand comes first: main actions in the lower half or full width, 44 px targets, the "⋯" always visible.
- Sheets have a grab handle, follow the finger, close past 30 % or on a flick, and keep a close button.
- Coarse pointers get 44 px controls whatever the size prop; nothing depends on hover.
- In the reader the page follows the finger; a first-time overlay shows the tap zones for this work's direction.

## 8. Icons, direction, numerals

**Titles.** Content titles carry `dir="auto"` and `os-title` on the clamped element itself. The text keeps to the page's
side in either script and is cut inside its column; where the script runs against the page, `base.css` gives a clamped
title the room its "…" needs, so keep about 1 em free on its start side. Descriptions and notes are prose: `dir="auto"` with `text-start`, so an
English paragraph starts at its own left. Mixed fragments go in `<bdi>`.

### 8.1 Icons

`lucide-react`, stroke 1.75, 20 px (24 in the reader), `currentColor`. An icon without words is an `IconButton` with a label.

### 8.2 Direction

Logical CSS only. Mirrored in RTL: back and forward, next and previous, disclosure chevrons, the reading line. Not mirrored:
search, settings, clock, check, lock, external link, download, covers, pages. Inside the reader everything follows the
work's direction (§11).

### 8.3 Numerals

Western digits for all data in both languages (`ar-u-nu-latn`). Arabic-Indic digits are accepted in every input.

## 9. Loading, empty, error

- Under 400 ms show nothing new. To 10 s: a still skeleton with the size of the content (`Pending` + `Skeleton`), or the
  button's own spinner with its label. Past 10 s: a percentage and what is happening. Loading always ends in content or an
  error with a retry.
- Empty: one sentence in the title face and one action (`EmptyState`). Nothing yet, nothing found and hidden by a filter are
  three different sentences.
- An error says what happened and what to do, where it happened (`ErrorState`). One failing source never blanks the others.
  Codes and server text are never shown.

## 10. Copy (real strings; Arabic written first)

Voice: plain, warm, short; second person singular; no exclamation marks; no "Oops"; no blame. Arabic is modern
standard Arabic with a light, friendly register, proofread by the owner (native speaker) before release
. Placeholders in `{braces}`; plurals through `tn()` (Arabic: zero/one/two/few/many/other).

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
| `errors.visitorCheck` | يتأكد {source} من أن الزائر إنسان، فلا يستطيع الخادم الدخول. افتحه من متصفحك. | {source} checks that its visitors are people, so the server can't get in. Open it in your browser. |
| `search.onSite` | ابحث في {source} | Search on {source} |
| `reader.end.title` | انتهى الفصل {chapter} | End of chapter {chapter} |
| `reader.end.next` | الفصل التالي | Next chapter |
| `reader.conflict` | وصلت إلى {where} على {device} قبل {time}. | You reached {where} on {device} {time}. |
| `reader.conflict.go` / `.stay` | اذهب إلى هناك / ابقَ هنا | Go there / Stay here |
| `settings.saved` | حُفظ | Saved |
| `settings.filter.readonly` | يحدّد {owner} إعدادات المحتوى لهذا الملف. | {owner} sets the content settings for this profile. |
| `errors.SOURCE_FAILED` | ردّ {source} بشيء لم نفهمه. ربما تغيّر الموقع؛ أخبر صاحب الخادم. | {source} sent something we couldn't read. The site may have changed; tell the server's owner. |
| `errors.INTERNAL` | حدث خطأ في الخادم (الرمز {id}). أعد المحاولة، وإن تكرّر فأخبر صاحب الخادم. | The server hit an error (code {id}). Try again; if it keeps happening, tell the server's owner. |

P4/P5 own the remaining strings; every new string follows this voice and gets both languages in the same PR.

## 11. Reader ergonomics

**Direction comes from the work** (`ReaderContext.reading_direction`, overridable per reader session), never from
the UI language.

| Mode | Tap zones (thirds of the width) | Swipe | Keys |
|---|---|---|---|
| Paged, RTL (manga, Arabic books, Arabic PDFs) | **left third = next**, right third = previous, middle = chrome | finger moves left → right = next (the next page comes in from the left, as in a printed manga) | ← next, → previous; Space / PageDown next; Shift+Space / PageUp previous |
| Paged, LTR | right third = next, left third = previous, middle = chrome | finger moves right → left = next | → next, ← previous; same Space/Page keys |
| Long strip (webtoon / vertical) | middle tap = chrome; no page-turn zones (scrolling is the navigation) | native scroll | ↓/↑ scroll 10 %, Space/Shift+Space one screen minus 64 px, Home/End |

- The scrubber fills in the work's direction (an RTL work's scrubber starts at the right) and has a visible
  label and value text "صفحة 3 من 18" / "Page 3 of 18"; keyboard arrows on it also follow the work
  direction. Every gesture has a button alternative (chrome buttons, the scrubber).
- **Fit modes**: `width` (page fills the width, scrolls vertically if taller — phone portrait default for manga),
  `height` = **whole page** visible (contain; desktop and landscape default, PDF default), `original` (1:1, pans).
  Native pinch-zoom is never disabled (`touch-action` allows it); double-tap toggles 2× at the tap point in paged
  mode.
- **Long strip** (default for manhwa/manhua/webtoons, `reading_direction = vertical`): pages stacked with **no
  gap** (webtoons are drawn as one continuous strip), width capped at 720 px on desktop (1120 px with fit = width) and centred on the black
  canvas, height placeholders reserve the last known aspect ratio (default 2:3 manga / 1:4 strips) so nothing jumps
 . Only a window of pages is mounted (3 before, 6 after).
- **Paged manga**: one page at a time, and two facing pages on a wide landscape screen when the whole page fits
  (`spread = auto`; "One" and "Two" are the other choices). The first page and any page wider than tall stand alone,
  the rest pair up in the work's direction and turn together; the counter reads "4–5 / 18", the first of the two is
  saved, and a drawn highlight works on one page. When nothing scrolls, the mouse wheel turns one page per gesture, but
  never leaves the chapter. A full screen button sits in the top bar where the browser has it (key `f`).
- **PDF** (Noor Book): paged, fit = whole page, direction from the book (`rtl` for Arabic books); the same chrome as
  manga; while the file is downloading the reader shows `reader.book.preparing` with a determinate bar.
- **EPUB type**: Noto Naskh Arabic at 20 px, line `line_height` + 0.3, max 34 em; Literata at 18 px, `line_height`
  (default 1.6), max 66 ch. Both scale with `font_scale`; first-line indent 1.5 em, no space between paragraphs,
  `text-align: start`, never justified. Margins 6 vw on a phone, a centred column on a desktop.
- **EPUB**: vertical scrolling inside the sandboxed iframe, chapter navigation buttons in the chrome, TOC in a
  sheet; tap zones are off (text selection and links must work); keys ←/→ follow the book's `dir` for
  previous/next spine item.
- Safe areas: chrome and the end card respect `env(safe-area-inset-*)`; the canvas extends under them.
- The first page is never hidden behind chrome, a dialog or a progress fetch; the conflict dialog appears only
  after the page is visible (ARCHITECTURE §8.5).
- Screen readers: each page image has `alt` "صفحة {n} من {total}" / "Page {n} of {total}"; page changes are
  announced through one polite live region, throttled to one announcement per second.

## 12. Accessibility (WCAG 2.2 AA)

- Everything works from the keyboard, without traps. Dialogs are native `<dialog>`; focus returns when they close.
- One focus ring, 2 px solid with a 2 px gap, on `:focus-visible`; never removed, never hidden under a bar.
- Targets 44 px on touch and never under 24 px. Text to 200 % and a width of 320 px without loss.
- Very large text on a phone (a window under 17rem of the reader's own text size) has its own variant, `large-text:`: what
  stands side by side goes one under the other, covers stand two to a row, and a title keeps its words whole. The words
  under the bottom bar's icons grow only as far as a fifth of the window holds them.
- State is never colour alone. The reading line is a `progressbar` with its percentage in words; the ribbon is decorative.
  The chapter being read also says «أنت هنا».
- Async status in polite live regions. `lang` and `dir` on `<html>` from the profile.
- `axe` runs in the suites; it is needed, not enough: check by keyboard too.

## 13. Files and components

Contract files, changed only by the lead: `styles/{tokens,fonts,base,life}.css`, `styles/*.test.ts`,
`scripts/check-design.mjs`, everything in `components/`, and the shell in `app/`.

| Component | Is |
|---|---|
| `PlaceLine` | the reading line and ribbon. `value` 0..1 or null; keeps its height when empty; `ribbon={false}` where another ribbon already marks the row |
| `ProgressLine` | work the server is doing (a download, a check). Never a reading place |
| `BookTile` in `COVER_GRID` / `COVER_ROW` (`COVER_ROW_ITEM`) | the one way to show a work in a grid or row |
| `Cover` | always 2:3; without a picture its title is set on it in Kufam, sized by the cover's own width |
| `Stage`, `useStageGround`, `useCoverColour` | the ground from a cover; `place` draws the line at its foot |
| `PageHeader`, `SectionHeader`, `RowArrows` | the first line of a screen; a section's name with its action and arrows (`quiet`: one size down, for sections after the leading one) |
| `Button` | `primary` (one per view), `secondary` (fill), `quiet` (words), `danger`; `sm` is for a mouse only |
| `IconButton`, `Menu`, `Chip`, `Segmented`, `SearchField`, `Field` | controls. `Menu` is the only menu, and its `note` says in one line what the choices add up to now; `Chip` selected is ink. `Segmented` always has a label; `hideLabel` only where a heading right beside it says the same |
| `Badge` | `count` (ink number, nav) and `new` (accent words, on a cover) |
| `Dialog`, `Sheet` | overlays; a dialog never opens a dialog |
| `EmptyState`, `ErrorState`, `Skeleton`, `Spinner`, `Avatar` | states and people |

Every UI string is in `i18n/strings/<area>.ts` in both languages. Something missing here is asked for, not improvised.

## 14. Review

Screenshots at 390 x 844 and 1440 x 900, Arabic/light and English/dark. Then, for each screen:

1. Squint: does the thing in "Leads" (§7) lead? Is there one primary button?
2. On a phone, how many rows of controls stand before the content? More than one is a fault.
3. Is any large area empty, or any row stretched, on the desktop?
4. Does the ribbon mark a place everywhere it appears, and only there?
5. Every row of §2.
6. Arabic reads as the original: nothing cut, nothing outside its column, no mirrored thing that should not be.
7. Long titles, no cover, nothing yet, an error, 200 % text, keyboard only, reduced motion.

`npm run lint`, `typecheck`, `test` and `build` pass first.

## 15. Open for the owner

- An Arabic name. Until there is one, the wordmark is the Latin "OneShelf" in Kufam 700 in both languages.
