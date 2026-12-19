# Phase 2 design-review screenshots (P2-7)

Real backend with `ONESHELF_FAKE_SOURCES=1` serving the built SPA from one origin, Chrome via Playwright. Name:
`<screen>.<language>-<theme>-<width>.png`; widths 390 (844 high; long pages are captured full height) and 1440 (900
high). Arabic/light is the owner profile (PIN-unlocked); English/dark is a member profile.

Screens: `home` (Continue, Recently, and the "New on" row; the last tile has no cover and shows the title-page
placeholder), `work-duplicates` (preferred group chosen, one row per chapter) and `work-duplicates-open` (the
"1 more upload" disclosure open), `search-linkonly` (sources without search and "Paste a link"), `search-results`,
`shelf` (titles in body size, 2-line clamp), `settings-sources` (access level per source for the owner; read-only
words for the member), `settings-hidden-sources` (owner only: per-profile source picker), `reader-epub-settings`
(text size as a percentage).

Not from live data: the 3asq "latest" answer is stubbed in the browser (eight titles, the last without a cover) because
the sandbox has no network and the fake source's own latest list has two entries. WEBTOON and Tapas are the real
adapters' stubs offline (access levels, no search). The anti-slop rows (DESIGN section 2) and the section 14 checklist
are answered by the lead's review.
