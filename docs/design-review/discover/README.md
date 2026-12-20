# Design review: Discover (`/discover`) and Home rows

Screenshots from the dev server with fake sources (`ONESHELF_FAKE_SOURCES=1`), Playwright/Chromium, profile
"سارة" (owner). Suffix `-ar-light` = Arabic/light, `-en-dark` = English/dark; `390` = 390x844, `1440` = 1440x900.

- `discover-*` : /discover?source=fake (chip row, cover grid, "load more").
- `choose-*-390` : the "choose sites" sheet (phone).
- `home-*` : Home with the new rows ("see all" link per row, "Discover more" link at the end).

Environment notes. The real `3asq` adapter runs in the fake-source server but has no network here, so its chip
and its Home row show the error state with "Try again" (this is the intended error path, and shows that a
failing site never blanks the others). The backend in this branch did not yet accept `discover_sources` in
PATCH /me/settings (422), so saving the checklist is covered by the Vitest tests (request body asserted), not by
these screenshots.

## Anti-slop list (DESIGN.md section 2)

| # | Verdict | Note |
|---|---|---|
| S-1 | pass | flat paper/ink background, no gradients |
| S-2 | pass | no blur; the sheet is a solid surface |
| S-3 | pass | no emoji; no icons added at all |
| S-4 | pass | covers with hairline, 2 px radius, no shadows; a grid of covers, not cards |
| S-5 | pass | fixture titles only (real Arabic/English), no lorem |
| S-6 | pass | no decorative icons |
| S-7 | pass | start-aligned content on a grid; nothing centred |
| S-8 | pass | copy says what is there and what to do ("You haven't chosen any sites for Discover.") |
| S-9 | pass | Home still opens on Continue reading; Discover is a link and per-source rows, no hero/carousel |
| S-10 | pass | existing Button/Chip: 6 px radius, flat fills, 2 px focus ring |
| S-11 | pass | Arabic and Latin at equal weight, no tracking, no uppercase |
| S-12 | pass | covers not mirrored; no directional icons used |
| S-13 | pass | static skeleton of the real grid after 400 ms; load-more button shows its inline spinner; every failure ends in an error state with retry |
| S-14 | pass | error = icon + text + colour; selected chip = ink fill AND `aria-pressed` |
| S-15 | pass | the chip group has a visible-to-AT legend ("Site"/"الموقع"); checkboxes have visible labels |
| S-16 | pass | Plex for UI, reading face for titles; one accent (only the sheet's Save button) |
| S-17 | pass | empty states are a sentence and one action, no imagery |
| S-18 | pass | errors inline where they happen; no toasts |

Other checks: logical CSS only, Western digits, `<bdi>` on source names (Chip/WorkTile), axe green in Vitest for
Arabic and English, keyboard: chips and sheet are native buttons/checkboxes inside the native `<dialog>`.
