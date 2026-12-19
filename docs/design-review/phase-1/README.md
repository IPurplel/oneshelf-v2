# Phase 1 design-review screenshots (P6)

Captured from the integrated app: the real backend with `ONESHELF_FAKE_SOURCES=1` serving the built SPA from one origin
(so works and pages are generated test data, not real covers), Chrome via Playwright. File name:
`<screen>.<language>-<theme>-<width>.png`; widths 390 (844 high) and 1440 (900 high); Arabic/light is the owner
profile (PIN-unlocked), English/dark is a member profile.

Screens: setup (step 1, step 2 with PIN typing), picker, pin (owner only), home (continue row + shelf), search, shelf, work,
settings, reader paged (RTL manga), reader strip, reader EPUB (paper theme in Arabic/light, night in English/dark; sepia
for both), reader PDF (server-rendered page).

Not in this set: end-of-chapter card, conflict dialog and the reading-settings sheet (they need mocked API states; the
P5 and fix-round captures cover them), empty states, error states. The DESIGN.md section 2 anti-slop rows and section 14
checklist are answered by the lead's review, not here.
