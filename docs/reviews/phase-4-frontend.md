# Phase-4 review (frontend, UX, design, API seam): branch `phase-4` @ 33f9c0c (P4-1…P4-11 merged)

Reviewer B. Scope: `git diff origin/main...phase-4 -- frontend` (base 2149bbb): 39 files, +2 262 / −20, plus the
API seam the frontend consumes (E60–E69, the live-event contract). The backend is reviewer A's (in its own
file); backend items found here are listed as seam notes only. The spec is CLAUDE.md, docs/DESIGN.md (read in full), docs/plan/phase-4.md (§2 O-21…O-26, §3, §4.3–§4.5,
P4-7…P4-11) and docs/ARCHITECTURE.md. No code was edited. Skills invoked: `superpowers:requesting-code-review`
(to frame the review; the review was done directly, not dispatched) and `superpowers:systematic-debugging` (the
flaky WorkScreen test, §3 S10). Reproduction scripts and the review database live in `/tmp/p4seed/` and
`/tmp/p4-review-data/` on the review machine and are not committed. The owner PIN there was generated at runtime.

## Verdict

**One MUST-FIX before the phase-4 PR.** Every open tab keeps its own `EventSource`, and the server speaks plain
HTTP/1.1 on the LAN. Chrome allows six connections per host, so with six OneShelf tabs open in one browser every
further request from every tab hangs, the reader included (reproduced: §2 M1). This is new in phase 4.

Everything else works as the plan says: the five-destination Shell with the unread count, the live-event client
(one stream per document, closed on profile switch, invalidation per contract event type), the inbox with day
groups and keyset "More", the Following list with its four check states, the follow panel with the INV-9 rule
(the download item is absent unless `download_allowed`, a follow PUTs `{notify: true, download_new: false}`),
O-26 mark-read on the work page, and the tile badges with one E67 request per screen. axe is clean on all four
screens in both languages (one pre-existing landmark note). The ten SHOULD-FIX items are mostly small. The most
visible ones are the nav count covering the bell (and showing "+99" in Arabic), the English tile badge cut to
"12 new chapt…", the inbox staying unread after O-26, and the desktop follow panel stuck below the fold.

Counts: **MUST-FIX 1 · SHOULD-FIX 10 · LATER 13.**

## 1. Checks (run fresh on 33f9c0c, from `frontend/`)

| Command | Result |
|---|---|
| `npm run lint` | Biome: "Checked 184 files in 355ms. No fixes applied." `check-design: ok` (exit 0) |
| `npm run typecheck` | `tsc --noEmit`, exit 0 |
| `npm test` | `Test Files 48 passed (48)`, `Tests 600 passed (600)`, Duration 41.68 s (exit 0). A second full run: 600 passed, 25.83 s |
| `npm run build` | `✓ built in 804ms`; `index` 422.58 kB (131.58 kB gzip), `UpdatesScreen` 5.22 kB, `FollowingScreen` 3.94 kB, `WorkScreen` 20.68 kB |

- **Authorship:** all 30 commits in `origin/main..phase-4` are by `IPurplel`; no commit message has an AI trailer.
- **Ownership:** P4-10 added exactly two lines to `WorkScreen.tsx` (import, `<FollowPanel workId={workId} />`);
  P4-7…P4-11 touched only their files; the contract files (`types.ts`, `keys.ts`, `mockApi.ts`, `toast.tsx`,
  `useFollowSummary.ts`) carry only the P4-0 blocks.
- **Live run:** real backend with `ONESHELF_FAKE_SOURCES=1` on 127.0.0.1:8473 serving `frontend/dist`, Chromium
  through Playwright. Two profiles (owner ar/light, member en/dark), follows through E62, notifications and
  check states written into the review database (README in `docs/design-review/phase-4/`).
- **axe-core in the browser** (wcag2a/2aa/21aa/22aa + best-practice) on `/updates`, `/following`, `/shelf`,
  `/works/{id}`: no violations for the member (en); for the owner (ar) only `landmark-unique` on the work page
  (the Shell `<aside>` and the work page `<aside>` are both unlabelled; pre-existing, LATER 10).

---

## 2. MUST-FIX (blocks the PR; each fix starts with a failing test)

### M1: one SSE stream per tab exhausts the browser's six HTTP/1.1 connections; with six tabs every request hangs
- **Files:** `frontend/src/api/events.ts:32-47` (`connectEvents` opens `new EventSource('/api/events')`),
  `frontend/src/app/LiveEvents.tsx:8-14` (one per mounted Shell, so one per tab).
- **Reproduced** (`/tmp/p4seed/tabs*.cjs`, one Chromium context = one browser profile, member signed in):
  - 5 tabs open on `/shelf`: `fetch('/api/follows/summary')` from tab 1 → `status 200 after 10 ms`.
  - 6 tabs open: the same fetch from tab 1 → `still pending after 8001 ms`.
  - 7 tabs: the seventh tab's fetch → `still pending after 8006 ms`; its page never finishes loading.
- **Problem:**
  - The server is uvicorn on plain HTTP (the LAN deployment, ARCHITECTURE §12), so the browser uses HTTP/1.1 and
    caps open connections per host at six. Each `EventSource` holds one for its whole life. API-EVENT-003 names
    exactly this limit ("HTTP/1.1 per-domain connection limits").
  - Opening works in new tabs is ordinary reader behaviour. At the sixth tab the whole app stalls (pages,
    reader context, progress saves), which breaks ARCHITECTURE §1 goal 6 / P-6 on every tab of that browser.
  - Across browsers and devices the server's `EVENTS_MAX_PER_PROFILE = 8` adds a second effect: beyond eight
    streams of one profile the server closes the oldest, that tab reconnects after `retry: 5000` and evicts the
    next one, a reconnect loop. One stream per browser keeps a household far below eight.
- **Fix (frontend only):** one stream per browser, not per tab.
  - In `events.ts`, elect one leader per origin with the Web Locks API
    (`navigator.locks.request('oneshelf-events', …)` held for the leader's lifetime). Only the leader opens the
    `EventSource`; it relays every parsed `LiveEvent` on a `BroadcastChannel('oneshelf-events')`. Other tabs
    listen on the channel. When the leader tab closes, its lock is released, the next tab takes it, opens the
    stream and treats the takeover as a `resync` (invalidate both families) because it may have missed events.
  - A simpler alternative, if the lead prefers it: close the stream while the tab is hidden and resync when it is
    shown again. It bounds streams to visible tabs, but six visible windows would still hang; leader election is
    the complete fix.
  - Fallback where `navigator.locks` or `BroadcastChannel` is missing: today's behaviour (one stream).
  - The relay also carries the profile id; a tab whose session profile differs ignores the message (a household
    PC can have two tabs on two profiles; each profile then gets its own leader lock name,
    `oneshelf-events:{profileId}`).
- **Failing test first** (`events.test.ts`, fake `EventSource`, fake `navigator.locks`, fake
  `BroadcastChannel`): `two tabs of one profile open one EventSource and both invalidate on an event`;
  `when the leader closes, the follower opens the stream and resyncs`; `two profiles hold two leaders`.

---

## 3. SHOULD-FIX (fix in this phase; each is small)

### S1: after O-26 marks a work read, the Updates inbox still shows it unread for up to 30 s
- **File:** `frontend/src/features/follows/hooks.ts:39`: `useMarkWorkNotificationsRead` invalidates only
  `keys.follows.summary`.
- **Reproduced live:** member on `/updates` with two unread rows; tap "Fake Long Series" → the work page posts
  `{"work_id": …}` (E66 200), the nav badge drops to 0; back → the row is still bold with "Unread" and "Mark all as
  read" is still shown, 2.3 s later as well. No `GET /api/notifications` is made on return because the inbox query
  is younger than the app-wide `staleTime: 30_000` (`app/providers.tsx:13`).
- **Problem:** the nav says 0 unread and the inbox says 2. `keys.ts` (contract comment) says "`notifications.all`
  after E66".
- **Fix:** on success also invalidate `keys.notifications.all` and `keys.follows.list` (E60 `new_units` comes from
  unread notifications). Do **not** invalidate `keys.follows.work(workId)`: that would refetch E61 and drop the
  "new chapters" links from the page the reader is looking at (O-26 intends them to stay for this visit).
- **Test:** `hooks.test.tsx`: `marking a work read invalidates the inbox and the Following list but not E61`.

### S2: `notifications_read` does not refresh the Following list or the work page; the backend never sends it
- **File:** `frontend/src/api/events.ts:10-14`.
- **Problem:**
  - The contract (`events/types.py`, `types.ts`) has six event types; the client handles all six correctly
    (`notification`/`notifications_read` → notifications + summary; `follow`/`units` → `follows.all`; `resync` →
    both; `hello` → nothing). But a read changes E60 `new_units` and E61 `new_unit_ids` too, and
    `notifications_read` leaves them stale.
  - Seam (for reviewer A / the lead): no backend code publishes `notifications_read` or `hello`; E66 should
    publish `notifications_read {unread}` so a second device or tab clears its badges. With M1's relay the
    same-browser case can also be broadcast locally after E66.
  - The plan text (§4.3, P4-7) still names the old types `notification`, `follows`, `resync`; P4-12 should
    update it to the contract's six names.
- **Fix:** `notifications_read` also invalidates `keys.follows.all`. **Test:** extend
  `events.test.ts` `notifications_read invalidates notifications and the summary` to assert `['follows']`.

### S3: the nav count covers the bell and shows "+99" in Arabic; it is a private component
- **File:** `frontend/src/app/Shell.tsx:98` (`absolute top-1.5 ms-5`), `:109-123` (`CountBadge`, `<bdi>` with no
  `dir`).
- **Seen** (`shelf.*-390.png`, zoomed): in the bottom bar the "2" chip covers about half the bell in English and
  most of it in Arabic (the absolute badge is placed by its static position plus a margin, not at the icon's
  corner). With 137 unread (`shelf-badges-long.ar-light-390.png`) the chip reads "+99": the `<bdi>` holds only
  weak characters, so in RTL it resolves right-to-left and the plus sign moves to the front (S-12: numerals must
  not be mirrored).
- **Decision on the component:** P4-7 was told to use a §13 component or ask the lead; it wrote a private
  `CountBadge`, and P4-11 wrote `NewBadge` with a different look. Two badge looks for one idea is what §13 is meant
  to prevent. **Promote one `components/Badge.tsx`** with two tones (`count`: ink chip, used on the nav; `new`:
  accent chip, used on tiles, as P4-11 specifies) [DS-PATTERN-019 composable variants], and have the lead add it
  to DESIGN §13. Both callers then use it.
- **Fix:** wrap the bottom-bar icon in a `relative inline-flex` box and put the badge at its top inline-end corner
  (`absolute -top-1 -end-2`), so it overlaps the corner only, mirrored correctly; `dir="ltr"` on the number.
- **Test:** `Shell.test.tsx` `the 99+ count is LTR in an Arabic UI` (the badge element has `dir="ltr"` and text
  `99+`); `Badge.test.tsx` for tones and the hidden-at-0 rule.

### S4: the tile badge is cut at 390 px in English, and it is read before the title
- **Files:** `frontend/src/features/follows/NewBadge.tsx:12` (`truncate`), `frontend/src/features/shelf/WorkTile.tsx`
  (badge inside the link, before the title).
- **Seen:** `shelf-badges-long.en-dark-390.png`: "12 new chapt…", "120 new chap…" in the 104 px cells; "3 new
  chapters" just fits. Arabic fits ("12 فصلًا جديدًا"). The link's text is "12 new chaptersFake Long SeriesFake
  Author" (badge first, no separator).
- **Problem:** P4-11 asked for a small "{n} new" badge; the implementation reuses the long panel phrase, and the
  number that matters is what gets cut. A screen reader hears the count before the title.
- **Fix:** visible short plural `follows.badge.short.*` (en "{n} new"; ar one "فصل جديد", two "فصلان جديدان", few
  "{n} جديدة", many "{n} جديدًا", other "{n} جديد"); the full phrase stays as the accessible text, placed after
  the title (an `sr-only` span after the title, the visible badge `aria-hidden`).
- **Test:** `WorkTile.test.tsx` `the badge shows "12 new" and the link name reads the title first`.

### S5: on desktop the follow panel and the new-chapter links sit below the fold in the sticky column
- **Files:** `frontend/src/features/work/WorkScreen.tsx:168` (`<aside … lg:sticky lg:top-6>`), `:226`
  (`<FollowPanel/>` inside it); `frontend/src/features/follows/FollowPanel.tsx:70, 198-219` (`NewUnits`).
- **Seen:** `work-follow-menu.en-dark-1440.png`: at 1440×900 the menu's "Unfollow" item is cut by the viewport;
  `work-follow-scrolled.en-dark-1440.png`: after scrolling 2 600 px of a 7 001 px page the "Following" button is
  still at y = 782 and two of the three new-chapter links stay below the fold, because the column is sticky and
  taller than the viewport. They come into view only at the end of the chapter list.
- **Problem:** the plan says new chapters are listed "above the chapter list" (P4-10 item 1); on desktop the chapter
  list is the main column, so they are in the wrong column. The sticky-taller-than-viewport column is
  pre-existing; the panel makes it bite.
- **Fix:** export a `NewChapters` part from `FollowPanel.tsx` and render it in the main column right above the
  chapter list (phones: same order as now). Give the aside `lg:max-h-[calc(100dvh-theme(spacing.6))]
  lg:overflow-y-auto` (or drop `sticky` when it is taller than the viewport). This is more than P4-10's two lines
  in `WorkScreen.tsx`: the lead approves it, and P4-12 carries it through the phase-3 rebase.
- **Test:** `WorkScreen.test.tsx` `new chapters render in the main column before the chapter list`.

### S6: the follow menu is a second hand-made `role="menu"`, and neither menu supports the keyboard pattern
- **Files:** `frontend/src/features/follows/FollowPanel.tsx:87-195`, `frontend/src/features/shelf/ItemMenu.tsx`.
- **Reproduced** (work page, owner, keyboard only): Enter on "تتابعه" opens the menu and focuses "الإشعارات";
  ArrowDown does nothing; Tab moves to "إلغاء المتابعة" and then out to the first chapter link while the menu stays
  open.
- **Problem:** `role="menu"` promises arrow-key navigation (screen readers switch to menu mode); Tab should close
  it [DESIGN §12, UX-A11Y-001]. P4-10 copied `ItemMenu` and added `menuitemcheckbox`, so the gap is now in two
  places.
- **Decision:** standardize. Promote **one `components/Menu.tsx`** (trigger slot; items `menuitem` and
  `menuitemcheckbox`; ArrowUp/Down with wrap, Home/End, Escape returns focus, Tab closes; outside press closes).
  `ItemMenu` becomes the "⋯" trigger around it; `FollowPanel` uses it with its "Following" button. The lead adds
  `Menu` to DESIGN §13 (the row menu is already in §7 Shelf).
- **Test:** `Menu.test.tsx`: arrows move focus, Tab closes, Escape returns focus; checkbox items keep the menu open.

### S7: failed follow actions are silent
- **Files:** `FollowPanel.tsx:168-191` (notify/download toggles, unfollow, the toast's undo:
  `actions.write`/`remove`/`restore` errors are never rendered once following), `FollowingScreen.tsx:68-97`
  (no error rendering for `write`, `restore`, `unfollow`, `check`).
- **Problem:** a failed Undo (the 10-minute window passed, or the network dropped) shows nothing; the user believes
  the follow is back. S-18 says errors are inline where the problem is.
- **Fix:** render `ErrorState` (it already maps codes to text) under the control or row whose mutation failed,
  including the restore that a toast's Undo started.
- **Tests:** `FollowPanel.test.tsx` `a failed undo says so inline`; `FollowingScreen.test.tsx` `a failed notify
  toggle shows an inline error on that row`.

### S8: the Following list has no Undo row (plan §2, "undo")
- **File:** `frontend/src/features/following/FollowingScreen.tsx:77-85`.
- **Problem:** the plan says "A toast with Undo shows for 8 s, **and the Following list keeps an Undo row until the
  window ends**." After unfollow the row disappears with the E60 refetch; after 8 s there is no way back although
  E64 accepts the restore for 10 minutes.
- **Fix:** keep the `FollowRemoved` answers (`undo_until`) in screen state; render each as a muted row ("No longer
  following" + an Undo button) until `undo_until`, then drop it. Strings in `following.ts` (en + ar).
- **Test:** `unfollowed row stays with Undo until undo_until, then disappears` (fake timers).

### S9: Arabic copy
- **Files:** `frontend/src/i18n/strings/shell.ts`, `updates.ts`, `following.ts`; `UpdatesScreen.tsx:183-187`.
- **Items:**
  - The nav count has no noun: "التحديثات، غير مقروء واحد / غير مقروءين / 3 غير مقروءة". Use "تحديث واحد غير
    مقروء / تحديثان غير مقروءين / {n} تحديثات غير مقروءة / {n} تحديثًا غير مقروء / {n} تحديث غير مقروء".
  - Inbox rows say "الفصل 118, 119, 120": singular before a list, and a Latin comma inside Arabic. Use a plural
    key ("الفصل 4" / "الفصول 118، 119، 120"), and join with "، " in Arabic and ", " in English (Western digits
    stay; the list stays in `<bdi>`).
  - "المتابَعة" as the Following title and link is understandable only through the diacritic. Suggest "ما
    أتابعه" (title, Updates header link, empty-state action); the owner decides (DESIGN §10, proofreading).
- **Test:** `UpdatesScreen.test.tsx` Arabic row: `الفصول 118، 119، 120`; `Shell.test.tsx` Arabic name has "تحديثات".

### S10: the flaky `WorkScreen.test.tsx > a long catalogue renders only a window of rows` (pre-existing, slightly worse)
- **File:** `frontend/src/features/work/WorkScreen.test.tsx:335-340`.
- **Investigation** (systematic-debugging; temporary worktrees of `origin/main` and `phase-4`, removed after):
  - Alone the test takes 0.7–1.2 s. Under CPU contention (12 parallel runs on 4 cores) it fails with
    `TestTimeoutError: Test timed out in 5000ms` (6.2–9.3 s) **on `origin/main` too**, so it is pre-existing.
  - The cost is mounting the 400-unit work page in jsdom, not the queries: instrumented, `getAllByRole` takes
    20–120 ms and `getAllByText` 6–22 ms on a 702-node DOM, while the wait for "Chapter 400" takes 0.7–3.2 s.
  - Interleaved A/B under the same load (10 runs each): main 2.6–5.0 s, phase-4 3.2–5.1 s, all passing; phase 4
    adds ~5–10 % (FollowPanel's E61/E67/sources queries). With FollowPanel removed in a scratch copy, the failure
    rate under heavy load dropped but did not vanish.
- **Fix:** give this test its own budget: `it('…', async () => {…}, 15_000)` and
  `findByRole('link', { name: /Chapter 400/ }, { timeout: 10_000 })`; optionally 250 units instead of 400 (still
  above the 200-row virtualisation threshold).
- **Check:** 12 parallel runs of the file pass.

---

## 4. LATER (P4-12 or phase 5)

1. **O-24 says Following is reachable from Settings**; only the Updates header and the inbox empty state link it.
   Settings is phase-3 territory, so P4-12 adds the link.
2. **"New on …" tiles (`LatestRow.tsx`, phase 3) carry no badge.** Wire `useNewUnitsLookup` there in P4-12.
3. **`FollowPanel` marks read once per mounted instance** (`marked` ref). A work-to-work navigation that keeps
   the component mounted would skip E66 for the second work. Key the panel by `workId`.
4. **The toast's Undo is `size="sm"` (36 px)** on phones; DESIGN §13 says `sm` is desktop-only and §12 wants 44 px
   targets. `toast.tsx` is a P4-0 contract file → lead.
5. **Inbox empty state action goes to Following**, which is empty too when there are no follows; offer Search
   when E60 is empty.
6. **`UpdatesScreen.tsx:134`** shows the "next page" `ErrorState` (retry = `fetchNextPage`) also when a background
   refetch failed.
7. **Unread dot** sits at the far inline end (about 750 px from the title at 1440) and uses the accent; the lead
   should confirm the accent for an unread marker (DESIGN §4 lists primary action, progress, ribbon, active nav).
8. **"Following" looks exactly like "Follow"** (secondary button, only the word changes). A Check icon with the
   text would show the state at a glance.
9. **`useNewUnitsLookup` (`NewBadge.tsx`) duplicates `useNewUnits`**; Home uses one, Shelf the other. Keep one.
10. **Two unlabelled `<aside>` landmarks on the work page** (Shell and WorkScreen; axe `landmark-unique`,
    pre-existing).
11. **The Following header link "Updates" has no `min-h-11`** (the Updates header link has it).
12. **Seam notes for reviewer A:** E66 publishes nothing (`notifications_read`, S2); `hello` is never sent. The
    frontend handles both, so nothing breaks today.
13. **Following rows do not show `new_units`** although E60 returns it. Not required by the plan; a "3 new" line
    would help.

**Reference citations in the plan:** UX-FB-010 is "Notification Inbox", not undo (P4-9 cites it for undo; the undo
guidance is UX-FB-008 "⚙ Undo ability"). UX-NAV-006 is "exposed vs hamburger navigation" ("expose the top 3–5
destinations"), not a badge pattern; five destinations is at its upper bound. P4-12 can correct the citations.

---

## 5. What was checked and is fine

- **Live events (P4-7).** `invalidateForEvent` maps all six contract types as `keys.ts` documents; malformed data
  is dropped; `onerror` is silent and the browser reconnects with the server's `retry:`. `LiveEvents` depends on
  the session profile id, so a profile switch or logout closes the stream and opens a new one; in the live run
  SPA navigation (click, back) opened no second stream. Server-side, a `Last-Event-ID` newer than the bus (server
  restart) gets `resync` (`events/bus.py:137`), so a reconnect after restart refetches.
- **Query keys.** Everything follow-related lives under `['follows', …]` and is refreshed with `follows.all` after
  E62/E63/E64; the inbox uses `['notifications','list','pages']` under `notifications.all`; mark-all updates the
  cached pages in place and then invalidates. One E67 request per screen (shared query; screen tests assert it).
- **Shell.** Five labelled destinations; the link's accessible name is "Updates, 3 unread" / "التحديثات، …" (visible
  label first, WCAG 2.5.3); the badge is `aria-hidden`, hidden at 0, "99+" above 99 with the real count in the name.
- **Inbox (P4-8).** Day groups by local date ("اليوم", "أمس", then "17 ديسمبر 2026"); plural rows; first three
  chapter numbers in `<bdi>` with "…" when cut; unread = bold + dot + "Unread" text (S-14); "More" sends
  `before=`; empty and error states; tap opens the work.
- **Following (P4-9).** The four check-state lines match the plan's copy in both languages; relative time with
  Western digits ("آخر فحص قبل 3 ساعات"); source · language with the language name from `Intl.DisplayNames`;
  notify toggle PUTs `download_new` unchanged; "check now" says "Checked recently" when E69 answers `queued:
  false`; unfollow → toast Undo → E64.
- **Follow panel (P4-10).** Nothing renders without a followable track (O-22); follow PUTs `{notify: true,
  download_new: false}`; the download item exists only with `download_allowed` (INV-9); E66 `{work_id}` once on
  mount, only with unread; new-chapter links open the reader; exactly two lines in `WorkScreen.tsx`.
- **Badges (P4-11).** Accent token only, flat, no glow; logical `end` placement; Arabic plurals correct for all
  six categories (checked 1, 2, 7, 12, 120: "120 فصلًا جديدًا" is `many`, correct).
- **Bidi and numerals.** Work titles in `<bdi>`; the translator isolates mixed-script values (phase-2 S3), so
  "Fake Source · العربية" reads correctly in RTL; every date and count uses Western digits (`ar-u-nu-latn`).
- **Tests.** The plan's acceptance tests exist for P4-7…P4-11 (events, Shell, Updates incl. Arabic snapshot,
  Following, FollowPanel incl. axe, NewBadge, WorkTile, Home/Shelf one-E67).

## 6. Design review (DESIGN.md §2 and §14)

**Screenshots looked at:** the 31 in `docs/design-review/phase-4/` (Updates, Following, Following with the row
menu, the work page with the follow panel and with its menu open, Home, Shelf, at 390×844 and 1440×900,
Arabic/light owner and English/dark member; plus two stubbed long-badge shelves and one scrolled desktop work page).

| Row | Verdict |
|---|---|
| S-1 gradients, S-2 blur | pass: flat surfaces; menus are `bg-surface` + `shadow-overlay` |
| S-3 emoji, S-6 decorative icons | pass: Lucide `Bell` names a destination; `Check` names a state; the owner avatar emoji is user content |
| S-4 card grids, S-10 pills | pass: lists are lists with hairlines; badges use `rounded-control` (6 px) |
| S-5 placeholder content | pass: fixture titles (Latin and Arabic) |
| S-7 centring, S-9 hero | pass: start-aligned; nothing added to Home but the tile badges |
| S-8 filler copy | pass: "No updates yet. Follow a work to hear about its new chapters." says what to do |
| S-11 Arabic as afterthought | pass, with the copy items in S9 |
| S-12 mirrored numerals | **fix S3**: "+99" in the Arabic nav count |
| S-13 spinners | pass: static skeletons behind `Pending` (400 ms), inline button spinners |
| S-14 colour-only state | pass: unread = weight + dot + "Unread" text; check states are words |
| S-15 placeholder as label, S-17 imagery | pass |
| S-16 families / third accent | pass: Plex + Naskh/Literata; one accent (see LATER 7 on its use for the unread dot) |
| S-18 toasts for errors | pass for what exists (confirmations and Undo only); **fix S7**: the errors that should be inline are missing |

- **Typography §3:** titles in the reading face, app text in Plex; no tracking or uppercase; `<bdi>` on titles,
  numbers and counts.
- **Colour §4:** one primary per view (the work page's Start); the nav count is ink, not accent; links are text
  colour with underline.
- **Layout §7:** phone layouts are right in both directions; desktop work page needs S5.
- **Motion §6:** no new motion.
- **Copy §10:** voice is right; S9 fixes three Arabic phrasings; every key exists in both languages (typed).
- **Accessibility §12:** axe green (one pre-existing landmark note); keyboard needs S6; targets ≥ 44 px except
  LATER 4 and 11.

**Verdict:** passes the anti-slop list once S3 is fixed; sign-off after S3–S6 and a re-shoot of `shelf` (390, both
languages, long counts), `work-follow-menu` (1440, both), and the bottom bar.

## 7. References used

- API-EVENT-003 (SSE): its "HTTP/1.1 per-domain connection limits" caveat is M1's root cause.
- UX-FB-008 (toast; "⚙ Undo ability"): S7, S8 and the citation note in §4.
- UX-A11Y-001 (keyboard, via DESIGN §12) and UX-A11Y-006 (target size): S6, LATER 4 and 11.
- DS-PATTERN-019 (composable variants; badges named): the one-`Badge`-with-tones decision in S3.
- UX-FB-010, UX-NAV-006: checked only to verify the plan's citations (§4 note).

---

## Fix round plan

Four packages, frontend only, disjoint file sets. S5 and the new `components/Badge.tsx` and
`components/Menu.tsx` need the lead's approval first (DESIGN §13 amendment; `WorkScreen.tsx` beyond P4-10's two
lines). Each package starts with the failing test named, runs `npm run lint && npm run typecheck && npm test &&
npm run build`, and re-shoots the screenshots it changes.

### F4F-1: live events and read state (M1, S1, S2)
- **Files:** `frontend/src/api/events.ts`, `frontend/src/api/events.test.ts`, `frontend/src/app/LiveEvents.tsx`,
  `frontend/src/app/LiveEvents.test.tsx` (new), `frontend/src/features/follows/hooks.ts`,
  `frontend/src/features/follows/hooks.test.tsx` (new).
- **Failing tests first:** `two tabs of one profile open one EventSource and both invalidate on an event`;
  `when the leader closes, the follower opens the stream and resyncs`; `two profiles hold two leaders`
  (events.test.ts, fake EventSource/locks/BroadcastChannel); `notifications_read also invalidates follows`;
  `marking a work read invalidates the inbox and the Following list but not E61` (hooks.test.tsx).

### F4F-2: badges and the nav count (S3, S4, S9 nav-count copy)
- **Files:** `frontend/src/components/Badge.tsx` (new), `frontend/src/components/Badge.test.tsx` (new),
  `frontend/src/app/Shell.tsx`, `frontend/src/app/Shell.test.tsx`, `frontend/src/features/follows/NewBadge.tsx`,
  `frontend/src/features/follows/NewBadge.test.tsx`, `frontend/src/features/shelf/WorkTile.tsx`,
  `frontend/src/features/shelf/WorkTile.test.tsx`, `frontend/src/i18n/strings/shell.ts`,
  `frontend/src/i18n/strings/follows.ts`.
- **Failing tests first:** `the 99+ count is LTR in an Arabic UI`; `the Arabic accessible name says تحديثات`
  (Shell.test.tsx); `the badge shows "12 new" and the link name reads the title first` (WorkTile.test.tsx);
  `Badge hides at 0 and renders the count and new tones` (Badge.test.tsx).

### F4F-3: work page panel, shared menu, flaky test (S5, S6, S7 panel half, S10)
- **Files:** `frontend/src/components/Menu.tsx` (new), `frontend/src/components/Menu.test.tsx` (new),
  `frontend/src/features/shelf/ItemMenu.tsx`, `frontend/src/features/follows/FollowPanel.tsx`,
  `frontend/src/features/follows/FollowPanel.test.tsx`, `frontend/src/features/work/WorkScreen.tsx`,
  `frontend/src/features/work/WorkScreen.test.tsx`.
- **Failing tests first:** `arrows move focus, Tab closes, Escape returns focus, checkbox items keep it open`
  (Menu.test.tsx); `a failed undo says so inline` (FollowPanel.test.tsx); `new chapters render in the main column
  before the chapter list` (WorkScreen.test.tsx). For S10 the "failing test" is the stress run: 12 parallel runs of
  `WorkScreen.test.tsx` fail before the budget change and pass after.

### F4F-4: inbox and Following screens (S7 list half, S8, S9 inbox/Following copy)
- **Files:** `frontend/src/features/updates/UpdatesScreen.tsx`, `frontend/src/features/updates/UpdatesScreen.test.tsx`,
  `frontend/src/features/updates/__snapshots__/UpdatesScreen.test.tsx.snap`,
  `frontend/src/features/following/FollowingScreen.tsx`,
  `frontend/src/features/following/FollowingScreen.test.tsx`, `frontend/src/i18n/strings/updates.ts`,
  `frontend/src/i18n/strings/following.ts`.
- **Failing tests first:** `unfollowed row stays with Undo until undo_until, then disappears`; `a failed notify
  toggle shows an inline error on that row` (FollowingScreen.test.tsx); `Arabic row reads الفصول 118، 119، 120`
  (UpdatesScreen.test.tsx; update the snapshot after).

LATER items stay with P4-12 (1, 2, 4, 12 and the citation note) or a later polish pass; LATER 3 can ride along in
F4F-3 and LATER 5, 6, 11, 13 in F4F-4 if the packages have room, without adding files.
