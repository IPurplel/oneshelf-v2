# Phase 4 design-review screenshots (reviewer B, frontend)

Real backend from `phase-4` @ 33f9c0c with `ONESHELF_FAKE_SOURCES=1` and a fresh data directory, serving the
built SPA from one origin (port 8473), Chromium via Playwright. Name: `<screen>.<language>-<theme>-<width>.png`;
widths 390 (844 high; long pages captured full height) and 1440 (900 high). Arabic/light is the owner profile
(PIN-unlocked; the PIN was generated at runtime and never written into the repository); English/dark is a member
profile.

Screens:
- `updates`: the Updates inbox with unread rows (bold, dot) and read rows, grouped by day; "Mark all as read".
- `following`, `following-menu`: the Following list with the four check states (checked, waiting, incomplete
  list, couldn't check) and one follow with notifications off; the row menu open.
- `work-follow`, `work-follow-menu`: the work page follow panel (following, three new chapters) and its menu
  open (notifications on, no download item because `download_allowed` is false).
- `home`, `shelf`: tiles with the new-chapter badge; the Shell with the Updates count in the bottom bar and the
  sidebar.
- `shelf-badges-long.*-390`: the shelf at 390 with the E67 summary **stubbed in the browser** (2, 7, 12 and 120
  new chapters, 137 unread) to check badge truncation and the "99+" nav count.
- `work-follow-scrolled.en-dark-1440`: the work page after scrolling 2 600 px: the sticky column keeps the
  follow panel's lower half (menu, new-chapter links) below the fold.

How the data was made (not committed): follows through E62; the follow states and the notifications were
written into the review database with plain SQL (release notifications for chapters 4, 100-111, 115-117 and
118-120 of the fake works; `track_watch`/`catalog_trust` rows for the four check states), because the fake
source does not grow. During the captures the work page's O-26 `POST /api/notifications/read` was answered in
the browser without reaching the server, so every shot shows the same unread state; the real flow was checked
separately (see the review, S1). The anti-slop rows (DESIGN section 2) and the section 14 checklist are answered
in `docs/reviews/phase-4-frontend.md` section 6.

## Re-check after the fix round and the phase-3 merge (P4-12, lead, 2026-12-20)

Re-taken: `updates`, `following`, `following-menu`, `work-follow`, `work-follow-menu`, `home`, `shelf` at 390×844 and
1440×900, Arabic/light (owner) and English/dark (member), from `phase-4` after the merge of `main` (phase 3), with the
built SPA served by the backend on port 8420 (`ONESHELF_FAKE_SOURCES=1`, a fresh data directory under `/tmp`, a random
owner PIN chosen at setup and never written down). Phone shots of list screens are full height; the work page is one
viewport. Data: follows through E62; the releases were made by the **real** `FollowChecker` (detect + fan-out) after
the newest units' `first_seen_at` was moved past the baseline in the scratch database, so the notifications, badges
and E67 counts are the product's own. The work page's O-26 mark-read was answered in the browser so every shot shows
the same unread state. `work-follow-menu` now shows "Download new chapters", because phase 3 is wired and the
household allows downloads of the fake source (INV-9: the item is a switch, default off).

What changed since the first round and was checked: the shared `Badge` (count chip in the nav, `new` chip on tiles),
the shared `Menu` (Following rows and the work page), `NewChapters` in the main column of the work page, the Following
undo row, the Updates rows. DESIGN §2 rows S-1…S-18: pass (flat surfaces, one accent per view: the primary action on
the work page and the `new` chip on tiles; no colour-only state: unread is bold + dot + "Unread" text; no uppercase or
tracking; real fixture titles in both scripts).

Fixed in this round:
- **The follow menu was clipped on desktop.** At 1440×900 the work page's sticky aside (`overflow-y-auto`) cut the open
  menu below "Notifications", so "Download new chapters" and "Unfollow" were out of sight. `Menu` now scrolls its open
  panel into view (`block: 'nearest'`); `work-follow-menu.*-1440` shows the whole menu.
- The toast's Undo button is `md` (44 px) on phones (DESIGN §12; review LATER 4).

Noted, not changed: the Home "New on 3asq" row shows its error state in these shots because the fake-source dev mode
has no 3asq (a phase-2 dev artefact, not phase 4); "Following" still looks like "Follow" without a check icon (review
LATER 8). `shelf-badges-long.*-390` are from the first round (the long-badge layout did not change); the old
`work-follow-scrolled` shot was removed, the menu fix supersedes it.
