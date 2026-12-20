# ui-refresh — organised Settings and a livelier interface

Owner requests (2026-12-20): «ودي الاعدادات تكون مرتبه اكثر… اعاده تصميمها هي و الواجهه» (organise Settings, redesign
it and the interface, using the references) and «الواجهه جدا صامته» (the interface is far too silent). Frontend
only: the backend is out of scope (another thread is changing `backend/oneshelf/sources/`). No API or schema change.

Binding design text: `docs/DESIGN.md` §6.1 (new motion vocabulary), §7 Settings (rewritten), §7 Home (ui-refresh
bullet). Read DESIGN.md in full before starting (CLAUDE.md).

## 0. Lead contracts (P-0, done on the integration branch before the workers start)

| File | What |
|---|---|
| `frontend/src/styles/tokens.css` | motion tokens `--dur-route`, `--dur-settle`, `--ease-expressive`, `--ease-enter-expressive`, `--rise`, `--lift`, `--press-scale`, `--stagger-step`, `--stagger-cap`, `--tint-strength` (+ reduced-motion values) |
| `frontend/src/styles/life.css` | the classes `.os-enter`, `.os-stagger` (+ `--i`), `.os-press`, `.os-lift`, `.os-pop`, `.os-breathe`, `.os-fill`, `.os-tint` (+ `--cover-tint`), View-Transition CSS (`root`, `os-nav`, `os-cover`) |
| `frontend/src/features/settings/SettingRow.tsx` | `SettingGroup`, `SettingRow` |
| `frontend/src/features/settings/{ProfileSection,AppearanceSection,SecuritySection}.tsx` | section components split out of `SettingsScreen.tsx` (stubs that work today) |
| `frontend/src/i18n/strings/settings{Nav,Profile,Reading,Household,Sources,Server}.ts` | one string area per package, already registered in `strings/index.ts`; delete the `placeholderKey` when you add your first key |

These are read-only for workers. A missing token/class/component → stop and report; do not improvise one.

## 1. Packages (one Sonnet worker each, in its own git worktree; edit only the files you own)

| Pkg | Owns | Does |
|---|---|---|
| **U-1 Settings hub** | `features/settings/SettingsScreen.tsx` (+ test), new `features/settings/SettingsLayout.tsx`, `SettingsIndex.tsx`, `sections.ts`, `useSettingsSummaries.ts`; `app/routes.tsx` (settings routes only); `strings/settingsNav.ts`; the one link in `features/profiles/ProfilePickerScreen.tsx` (`/settings#profiles` → `/settings/profiles`) | §7 Settings: routes `/settings` + `/settings/:section`, grouped index with icons and live one-line summaries, phone list → page with back link, desktop two-pane with `aria-current`, `#hash` redirect, unknown section → index, owner-only sections hidden for members (and a member visiting one gets the index), document title per section. Section pages render the existing section components. Tests for routing, grouping, owner/member visibility, redirect, summaries. |
| **U-2 Profile & appearance** | `ProfileSection.tsx`, `AppearanceSection.tsx`, `ProfileForm.tsx`, `strings/settingsProfile.ts` | Profile as `SettingGroup`s: name field row; avatar row showing the current avatar + "Change" opening a `Sheet` with the emoji grid / two letters; colour swatches row; UI language row (`Segmented`); inline success state on save (check + «حُفظ» 1.5 s, `aria-live`), switch-profile row. Appearance: theme row, and a live preview line is NOT added (no speculative UI). Keep `ProfileForm` working for `SetupScreen` (it is shared with setup — do not break its props; run the setup tests). |
| **U-3 Reading** | `ReadingSettings.tsx` (+ test), `strings/settingsReading.ts` | Content languages as toggle `Chip`s (ordered, first = primary, said in a muted line), prefetch as a row with `Segmented`, downloads/following as shortcut rows, member's read-only content-filter summary as a row. |
| **U-4 Household** | `ProfilesSection.tsx`, `ContentFilterEditor.tsx` (+ test), `HiddenSourcesEditor.tsx` (+ test), `SecuritySection.tsx`, `ChangePinSection.tsx` (+ test), `strings/settingsHousehold.ts` | Profiles: one row per profile (avatar, name, "owner"/filter summary), a `⋯` `Menu` (edit, content settings, hidden sources, delete); editors open in a `Sheet`; "New profile" secondary button. Security: a row "رمز صاحب الخادم" + "Change" opening a `Dialog` with the three PIN fields; success inline. |
| **U-5 Sources** | `SourcesSection.tsx`, `SourcesSettings.test.tsx`, `strings/settingsSources.ts` | One compact row per source: name, status in words with icon, attribution line; its controls (access level, budgets, etc. — whatever exists today) behind a per-row disclosure (`aria-expanded`), one open at a time; a summary line above ("8 من 11 تعمل"). Member read-only variant keeps working. |
| **U-6 Server** | `StorageSection.tsx` (+ test), `BackupSection.tsx` (+ test), `ImportSection.tsx` (+ test), `strings/settingsServer.ts`, `strings/storage.ts` | Storage roots as rows (name, state, free/total with a 2 px usage line `.os-fill`), the pause/min-free/backup settings as `SettingRow`s, backups list as rows; Import as a group with its file picker row and job rows. Nothing lost from today's behaviour. |
| **U-7 Components in motion** | `components/{Button,IconButton,Segmented,Chip,Badge,Skeleton,ProgressLine,Menu}.tsx`, `components/components.css`, `features/settings/Switch.tsx`, `app/toast.tsx` (+ their tests) | Apply §6.1: `.os-press` on Button/IconButton/Chip; `Segmented` gets a sliding thumb (one absolutely positioned element moved with `transform`, logical direction); `Switch` knob uses `--ease-expressive`; `Badge` count pops (`.os-pop`) when the number rises (not on first render); `Skeleton` uses `.os-breathe`; `ProgressLine` fills with `.os-fill` on first paint; toast enters with rise. Add a `Button` prop `success?: boolean` that shows a Check icon + the given `successLabel` (for the inline success state, U-2/U-4 use it); keep every existing prop. Tests: classes present, reduced-motion respected via tokens, success state announced. |
| **U-8 Shell & transitions** | `app/Shell.tsx` (+ test), `app/providers.tsx`, new `lib/viewTransition.ts`, `strings/shell.ts`, `app/dev/DesignPage.tsx` | Nav (`view-transition-name: os-nav` on the sidebar and on the bottom bar); the active indicator slides between items (desktop: a 2 px accent rule at inline-start; phone: the rule above the item) with `transform`; nav `NavLink`s use `viewTransition`; `lib/viewTransition.ts` exports `coverTransitionName(workId)` (returns `os-cover` only for the one element being navigated, set just before navigation — document why) and a helper hook `useViewTransitionNavigate()`; main column gets `.os-enter` keyed by pathname. Add the new pieces to `/dev/design`. |
| **U-9 Home** | `features/home/*` (+ tests), `components/Cover.tsx`, new `lib/coverTint.ts` (+ test), `strings/home.ts` | §7 Home ui-refresh bullet: the lead *Continue* item with `.os-tint` (colour from the loaded cover image: draw it to a 1×1… 8×8 canvas, average, skip near-white/near-black, set `--cover-tint` as "r g b"; fail silently on tainted canvas); section headers with count + link; `.os-stagger` on rows; `Cover` gets optional `lift` and `transitionName` props (`.os-lift`, `style.viewTransitionName`). Links to works use `viewTransition`. |
| **U-10 Shelf, search & work** | `features/shelf/{ShelfScreen,WorkTile}.tsx` (+ tests), `features/search/SearchScreen.tsx`, `features/work/WorkScreen.tsx` (cover element and the header only), `features/updates/UpdatesScreen.tsx`, `strings/shelf.ts` | Shelf grid and search results enter with `.os-stagger`; tiles use `Cover lift`; tile → work and search row → work navigate with `viewTransition` and the shared `os-cover` name; the work page's cover carries `os-cover`; tabs' underline slides (`ShelfSectionNav` if it lives here); Updates rows stagger. No layout changes beyond this. |

Sequencing: all ten start at once from the P-0 commit. U-9 adds `Cover` props first thing and commits, so U-10 can
rebase on it if needed; until then U-10 may pass the class through `className` (check `Cover`'s props).

## 2. Rules for every worker (from CLAUDE.md; mandatory)

- Invoke `superpowers:test-driven-development` before writing code, `superpowers:systematic-debugging` on any
  unexpected failure, `superpowers:verification-before-completion` before you report done.
- References: read `/mnt/project-files/reference/REFERENCE_INDEX.md`, then only excerpts (rg by ID) of `UX` and
  `MOT` (and `DS` for components). Cite only IDs you actually read.
- Design: tokens/classes only; logical CSS only; no colour literals; no new dependency; every string in both
  languages, Arabic first; Western digits; `<bdi>` for mixed text; ≥ 44 px targets; focus visible; reduced motion.
- Commit on your branch in small commits as the repo-local identity (do not change git config); **no
  `Co-Authored-By` or any AI trailer**; never `git stash` (shared across worktrees); never touch `backend/`.
- Done = `npm run lint && npm run typecheck && npm test && npm run build` green in your worktree, output pasted in
  your report, plus a list of files changed, references used, skills invoked and anything you could not do.

## 3. Integration and review (lead)

Merge U-1…U-10 into the integration branch; run the full frontend gate; take screenshots of Settings (index and
every section), Home, Shelf, Work at 390 × 844 and 1440 × 900 in Arabic/light and English/dark into
`docs/design-review/ui-refresh/`; an Opus reviewer checks them against DESIGN §2 and §14; one fix round; PR into
`main` (the owner approves the merge).

## 4. Round 2 — phones and tablets (owner request 2026-12-20, DESIGN §7.1)

| Pkg | Owns | Does |
|---|---|---|
| **M-1 Reader touch** | `features/reader/{PagedView,ReaderChrome,ChromeControls,Scrubber,direction}.tsx/ts`, `features/reader/reader.css`, new `features/reader/TapZoneHint.tsx`, `strings/reader.ts` (+ tests) | swipe follow-the-finger + spring back, tap-zone first-run hint (localStorage), 48/56 px chrome targets, 44 px scrubber hit area |
| **M-2 Shell for tablets and phones** | `app/Shell.tsx` (+test), new `app/useScrollDirection.ts` (+test), `features/shelf/ShelfScreen.tsx` grid, `features/home/*` grid classes only | tablet nav rail 640–1023, phone bottom bar hides on scroll down, grid minmax at tablet widths |
| **M-3 Touch components** | `components/{Sheet,DialogShell,Dialog,IconButton,Chip,Menu,Segmented,Button}.tsx`, `components/components.css` (+tests), `features/shelf/ItemMenu.tsx` | Sheet grab handle + drag-to-close, coarse-pointer 44 px sizing, always-visible row menus |
| **M-4 Settings test integration** | `features/settings/SettingsScreen.test.tsx` | fix the 9 integration tests broken by U-2…U-6 markup (open disclosures/menus/sheets first), restore the dropped label-style and member checks against the new rows |
