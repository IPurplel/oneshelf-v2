# Phase-3 review B (frontend, UX, design, API seams): OneShelf v2, branch `phase-3` @ 22d6f33

Reviewer: lead reviewer B. Scope: P3-6 and P3-7 (`git diff 2149bbb..22d6f33 -- frontend`: 43 files, +3 637 / −127),
plus every seam where the SPA calls the phase-3 API (E46–E56, E22 for `local`, `SourceInfo.downloads`,
`Unit.local`, `Track.local_units`, `MeSettings.auto_download`). Backend and security are reviewer A's
(`docs/reviews/phase-3.md`); they appear here only where the frontend and the API disagree. The spec is CLAUDE.md,
docs/DESIGN.md (read in full), docs/plan/phase-3.md (P3-6, P3-7, O-16…O-20, §4.5) and the phase-2 review format.
No code was edited. Skill invoked: `superpowers:requesting-code-review`, used to structure the review; the review
was done directly, not dispatched. No reference-library IDs were used: the findings rest on the spec, the code and
the live reproductions below.

**Live run:** the real backend from a detached worktree of 22d6f33 (`/tmp/revB`), fresh temp
`ONESHELF_DATA_DIR`/`CONTENT_DIR`/`BACKUP_DIR`/`CACHE_DIR`, `ONESHELF_FAKE_SOURCES=1`, port 8471, serving the built
SPA. A review launcher slowed the fake adapter to 0.8 s per fetch so running jobs are visible; nothing else was
stubbed. Setup through E3 with an owner PIN generated at runtime in memory and discarded (never written down);
a member profile created by the owner. Driven by Chrome through Playwright and by a small API client. Import files
from `backend/tests/fixtures/import/build.py` (CBZ with Arabic ComicInfo, EPUB en/ar, PDF, `no_images`, `bomb`,
a fake PDF) and one 1.6 MB CBZ of noise pages for upload progress. Screenshots and scripts: `/tmp/p3reviewB/` and
`/tmp/p3tools/` on the review machine (not committed).

## Verdict

**Five MUST-FIX before the phase-3 PR.** The screens look right and pass the anti-slop list, the mocks match the
real paths and bodies, and most flows work end to end. But on the real API:
- the Downloads screen loses every job that finishes while it is open, and keeps saying "paused" after a resume;
- an import that fails validation never says why (the reason never reaches the client);
- every failed or cancelled import offers a Retry that always answers 404;
- "add to an existing work" on import never appears (E54 `work_id` is unreachable from the UI);
- on a fresh install the owner is told the backup disk is not connected, and asked to adopt disks that the
  server adopts by itself.

Each was invisible to the unit tests because the mocks answered what the worker assumed. Ten SHOULD-FIX items are
mostly small (failure texts, labels built on the server, bidi of Arabic file names, stale counts, focus loss,
Arabic copy).

Counts: **MUST-FIX 5 · SHOULD-FIX 10 · LATER 8.**

## 1. Checks (run fresh on 22d6f33, frontend; reviewer A runs the backend set)

| Command | Result |
|---|---|
| `npm run lint` | Biome: 182 files, no fixes. `check-design: ok` |
| `npm run typecheck` | exit 0 |
| `npm test` | 44 files, 616 passed (616) |
| `npm run build` | built in 408 ms; `index` 438 kB (135 kB gzip), `SettingsScreen` 37 kB, `WorkScreen` 22 kB |
| axe-core (wcag2a/aa, 21aa, 22aa) on the live pages | clean: owner `/downloads`, `/settings`, work page; member `/downloads`, work page |

- **Authorship:** the 21 commits in `2149bbb..22d6f33` are by `IPurplel`. No commit message has an AI trailer.
- **Paths and bodies:** every frontend call matches a backend route: E46 `?scope=`, E47 `{unit_ids}` and
  `{track_id, scope}`, E48/E49, E50, E51, E52, E53, E54 query `name,type,direction,language,work_id` with a raw body,
  E55 full-object PUT, E56, PATCH `me/settings {auto_download}`, and E22 resolve for `local`. The mismatches are in
  §5.

---

## 2. MUST-FIX (blocks the PR; each fix starts with the failing test named)

### M1: the Downloads screen drops finished jobs and keeps a stale "paused" banner
- **Files:** `frontend/src/features/downloads/hooks.ts:16`; `frontend/src/features/downloads/DownloadsScreen.tsx:46`
  (`providers.tsx` has `refetchOnWindowFocus: false`).
- **Reproduced:**
  - Owner and member each had `/downloads` open. The owner pressed Resume. Two jobs (a book, a chapter) ran and
    finished.
  - Both screens then showed neither job in Active or in Finished. The finished list is fetched once and only
    refetched after a mutation on *that* page, so a job that ends on its own disappears until a reload.
  - On the member's screen the banner "Downloads are paused by the owner" stayed up while a row said "Saving
    4 of 6 pages" (screenshot `downloads-running.en-dark-390`). The cause is
    `paused = active.paused || finished.paused`: the finished query still holds `paused: true` from before the
    resume.
- **Fix:**
  - When the active list shrinks (the same `previous.current` pattern `useWorkDownloads` already uses), invalidate
    `keys.files.jobs('finished')`.
  - Take `paused` from the active query only. It is the one that polls.
- **Failing test first (`DownloadsScreen.test.tsx`):**
  - "a job that leaves the active list appears under Finished": mock the first active poll with one running job,
    the second with none, and finished as `[]` then `[done]`; expect the row under Finished.
  - "resume elsewhere clears the banner": finished `{paused:true}`, active `{paused:false}` → no banner.

### M2: import failure reasons never reach the screen (contract gap)
- **Files:**
  - `backend/oneshelf/files/importer.py:312-316`: `_finish` logs the reason and stores bare `error_code="IMPORT_INVALID"`.
  - `frontend/src/features/settings/importJobs.ts:47-71` (`REASONS`, `importReasonKey`).
  - `frontend/src/features/settings/ImportSection.tsx:295`.
- **Reproduced:**
  - `no-images.cbz` and `bomb.cbz` were accepted (202), then failed in the worker. E46 shows
    `error_code: "IMPORT_INVALID"` with no reason, so the UI always says "The file is damaged, or is not a supported
    comic or book."
  - The plan's acceptance ("an `IMPORT_INVALID` reason is shown as a sentence") passes only against a mock that
    sends `"IMPORT_INVALID:no_images"`, which the server never sends.
  - The synchronous E54 reasons do not match the frontend tokens either. The server sends `type_mismatch` (a
    `.pdf` that is not a PDF) and `incomplete_upload`. The frontend maps neither, and it lists `bad_magic`, which E54
    never sends.
  - Worker reasons with no sentence: `drm`, `invalid_epub`, `invalid_pdf`, `missing_pages`, `unreadable`,
    `not_a_local_work`, `crashed`.
- **Fix:**
  - Lead (contract): add `error_reason: str | None` to `FileJob` (`schemas.py`, `types.ts`). `_finish` keeps the
    token in `import_meta["reason"]` (no migration: `import_meta` is already JSON) and `_schema`/`job_view` expose it.
  - Frontend: map from `job.error_reason`. Extend `REASONS` and the strings to the full server token list above.
    Unknown tokens stay `other`.
- **Failing tests first:**
  - `test_imports_api.py::test_failed_import_job_carries_reason` (upload `_no_images()`, poll E46, expect
    `error_reason == "no_images"`).
  - `ImportSection.test.tsx` "a job failed with error_reason no_images shows its sentence" and "E54 type_mismatch
    shows its sentence".

### M3: Retry is offered on import jobs, and E49 answers 404 for them
- **Files:**
  - `frontend/src/features/downloads/DownloadsScreen.tsx:179`: Retry for any `failed`/`cancelled` job.
  - `backend/oneshelf/api/downloads.py:263`: `_own_job(conn, me, job_id)` refuses `kind == "import"` with 404 by
    design (the bytes are gone).
- **Reproduced:** `POST /api/files/jobs/{failed import}/retry` → 404 `NOT_FOUND`. Every failed or cancelled import on
  the owner's Downloads screen shows a Retry button. Pressing it shows "We couldn't find what you're looking for".
- **Fix:** show Retry only for `kind === 'download'`. For a failed import, the row may link to Settings → Import
  files instead.
- **Failing test first:** `DownloadsScreen.test.tsx` "a failed import has no Retry".

### M4: "Add to an existing work" never appears; E54 `work_id` is unreachable from the UI
- **Files:**
  - `frontend/src/features/settings/importJobs.ts:41`: `GET /api/sources/local/search?q=`.
  - `backend/oneshelf/api/sources.py:119`: `q` has `min_length=1`.
- **Reproduced:**
  - Every Settings load as owner logs `422 GET /api/sources/local/search?q=`. `useLocalWorks` fails silently, and
    the select is never rendered (8 selects for 4 chosen files: direction and language only).
  - With a non-empty `q` the same endpoint and E22 `resolve {source_id:"local"}` work. An E54 with `work_id`
    appended unit 2 to an imported work correctly.
  - Without the select, the UI cannot build a multi-chapter imported work. INV-3 forbids grouping by title, so
    every chapter becomes its own work.
- **Fix (frontend only; no contract change):** replace the select with a labelled search field, "Add to an existing
  work in My files (type its title)". It queries `local/search?q=<typed>` (≥ 1 character) and lists matches as a
  radio list. The default stays "a new work".
- **Failing test first:** `ImportSection.test.tsx` "typing a title lists local works and the upload sends
  `work_id`". The mock must answer 422 to an empty `q`, as the server does.

### M5: storage and backup state words are wrong on a fresh install and stay stale after a backup
- **Files:**
  - `frontend/src/features/settings/StorageSection.tsx:50-66`
  - `frontend/src/features/settings/BackupSection.tsx:131`
  - `frontend/src/features/settings/filesHooks.ts:75`
  - `frontend/src/i18n/strings/storage.ts` (`storage.state.unadopted`, `storage.unadopted.note`)
- **Reproduced:**
  - **Unadopted roots.** On a fresh install, `content` and `backup` are `unadopted`.
    - The server adopts an unadopted root by itself on first use (`StorageRoots.ensure_marker`).
    - The UI still says "يحتاج إلى تأكيد المالك" / "Needs to be confirmed by the owner" and "هذا القرص جديد وفارغ.
      أكّده لنبدأ استخدامه.", and offers "اعتماد هذا القرص".
  - **False "not connected".** Under Backups it says "القرص غير متصل؛ لم يُحذف شيء." because
    `location_state !== 'ok'`. That is false: the disk is there.
  - **Stale after a backup.** "Back up now" adopted the backup root (`location_state: ok`). The storage list still
    showed "Needs to be confirmed" and the adopt button, because `useRunBackup` invalidates only `keys.backups`.
  - **Why it matters.** Exit criterion 3 and INV-18 rest on "Disk not connected; nothing was deleted" being true
    whenever it is shown.
- **Fix:**
  - `unadopted` → state "جاهز؛ يُستخدم عند أول حفظ" / "Ready; used on the first save". No note, no adopt button.
    Adopt stays for `unavailable` only (DESIGN §7).
  - The backup note shows only for `location_state === 'unavailable'`.
  - `useRunBackup` and `useSaveFilesSettings` also invalidate `keys.storage`.
- **Failing test first:** `StorageSection.test.tsx` "an unadopted root shows ready and no adopt button";
  `BackupSection.test.tsx` "an unadopted backup location shows no not-connected note" and "Back up now refreshes
  storage".

---

## 3. SHOULD-FIX (fix in this phase; each is cheap)

### S1: failed-download texts use `errors.*` without variables and miss most engine codes
- **Files:** `DownloadsScreen.tsx:140-147`; `backend/oneshelf/files/downloads.py:385-428` (the codes).
- **Problem:**
  - The engine stores `NOT_FOUND`, `ROBOTS_DISALLOWED`, `FORBIDDEN_HOST`, `CAPABILITY`, `TOO_LARGE`, `PARSE_ERROR`,
    `UNAVAILABLE`, `RATE_LIMITED`, `CBZ_INVALID`, `BOOK_INVALID`, `PDF_*`, `INTERNAL`, `STORAGE_FULL`.
  - `t('errors.INTERNAL')` is rendered without `{id}`, so the row reads "…(code {id})…" literally.
  - `UNAVAILABLE` and `RATE_LIMITED` are not the `SOURCE_*` keys, so they fall to the generic text.
  - `NOT_FOUND` says "…not available for this profile", which is wrong for a source-side 404.
- **Fix:** add `downloads.failed.<CODE>` strings (en + ar) for the engine codes, each naming the source with
  `{source}` filled from the row. Fall back to generic, never to `errors.*`.
- **Test:** "a job failed with INTERNAL shows no braces"; "ROBOTS_DISALLOWED names the source".

### S2: `FileJob.unit_label` is built on the server and is not the work page's label (contract)
- **Files:** `backend/oneshelf/files/downloads_repo.py:47`; `DownloadsScreen.tsx:131`; mock `jobFixtures.ts`.
- **Problem:**
  - The label is the source's unit title, else `#12`, else the work title.
  - The work page shows "الفصل 12" / "Ch. 12" from `number`. The Downloads screen shows "#12" in an Arabic UI.
  - A book shows "A Fake Book · A Fake Book · Fake Source".
  - Two uploads of chapter 2 are indistinguishable.
  - The P3-6 mocks used "الفصل 4", which the server never sends.
- **Fix:**
  - Lead: add `unit_number`, `unit_volume` and `unit_title` to `FileJob` (keep `unit_label` for compatibility).
  - Frontend: format with the work page's `label()` rules (`work.chapter`, `work.volume`). Omit the unit line for a
    book whose unit has no number and no title.
- **Test:** "a job with unit_number 12 reads الفصل 12 in Arabic".

### S3: Arabic file names reorder ("هجوم العمالقة cbz.3")
- **Files:** `backend/oneshelf/api/downloads.py:84` (E46 import title = full file name, while E54's `job_view`
  uses `importer.stem_of`); `DownloadsScreen.tsx:155-159`; `ImportSection.tsx:176` (`<bdi dir="ltr">`) and `:242`
  (`import.progress` repeats the name).
- **Reproduced:**
  - On `/downloads` the import "هجوم العمالقة 3.cbz" renders as "هجوم العمالقة cbz.3" in an RTL `<bdi>`.
  - In Settings → Import files, the LTR isolate garbles every Arabic name.
- **Fix:**
  - Backend: E46 uses `stem_of` for import titles, as E54 does.
  - Frontend: show `<bdi dir="auto">{stem}</bdi>` and the type on its own line (it already is). Drop the name from
    the progress sentence ("جارٍ الرفع: 3٪"); the row is already labelled.
- **Test:** `ImportSection.test.tsx` "an Arabic file name is shown as its stem with dir=auto".

### S4: the work page's "N of M on the server" and the owner's delete count go stale after a download
- **Files:** `frontend/src/features/work/downloads.tsx:40-44`; `WorkScreen.tsx:334-341`.
- **Reproduced:** the member downloaded chapter 1. The row changed to "On the server", but the summary stayed
  "3 of 5". `Track.local_units` comes from `keys.work`, which is not invalidated.
- **Fix:** when a job leaves the active list, invalidate `keys.work(workId)` as well. E47/E48/E49 also invalidate
  the work.
- **Test:** `WorkScreen.test.tsx` "the summary updates when a job finishes".

### S5: keyboard focus is lost after a row download, a cancel or a retry, and nothing is announced
- **Files:** `ChapterList.tsx:194-208`; `DownloadsScreen.tsx:165-187`.
- **Reproduced:**
  - Focus a row's "تنزيل الفصل 4" and press Enter: the button unmounts and `document.activeElement` is `<body>`.
  - On `/downloads`, Cancel and Retry move the row between sections, and focus falls to the next section's first
    link.
  - Job completion has no live region. The ProgressLine `aria-valuenow` changes are not announced. DESIGN §12 asks
    for live regions for async status.
- **Fix:**
  - Keep a focusable element in the row: the state text as a `tabIndex={-1}` target that receives focus, or keep
    the button disabled with the state label.
  - Move focus to the moved row's new button.
  - Add one polite live region per screen, throttled to one message a second: "Chapter 1 saved" / "حُفظ الفصل 1".
- **Test:** "after Enter on Download, focus stays in the row"; "a finished job is announced once".

### S6: deleting the last file of an imported work leaves the owner on "not found … for this profile"
- **Files:** `frontend/src/features/work/downloads.tsx:136-143`; `strings/work.ts`
  (`work.delete.worksBody.*`, `work.delete.imported`).
- **Reproduced:**
  - Delete all files of the imported "Saga". The server prunes the work (`catalog_local.prune_after_file_delete`)
    and the page re-fetches into 404: "لم نجد ما تبحث عنه… لهذا الملف" with "Try again".
  - The dialog had just said "your shelf and reading progress are kept".
- **Fix:**
  - On success for an imported work, `navigate('/shelf')` with the toast.
  - The imported-work dialog says "يُحذف الملف وهذا العمل من «ملفاتي». لا يمكن استعادته إلا برفعه من جديد." /
    "The file and this work are removed from My files. Only uploading it again brings it back."
- **Test:** "deleting an imported work's files navigates away".

### S7: backup times and time input
- **Files:** `BackupSection.tsx:52, 145, 159`.
- **Problems:**
  - `formatDate` drops the time. "النسخة التالية: 20 ديسمبر 2026" hides 04:30, and two backups on one day look the
    same.
  - The time field is `inputMode="numeric"`, and iOS's numeric keypad has no ":".
  - `TIME.test` runs before `normalizeDigits`, so "٤:٣٠" is refused (DESIGN §8.3: Arabic-Indic digits accepted
    everywhere). "4:30" is also refused.
  - The error lines are not tied to the fields with `aria-describedby`.
  - The label does not say "server time" (O-19).
- **Fix:**
  - Date and time formatting for `next_run_at` and items.
  - `inputMode="text"` (or `type="time"`).
  - Normalise digits and pad the hour before testing.
  - `aria-describedby` on the three fields.
  - Label "وقت النسخ (بتوقيت الخادم)" / "Backup time (server time)".
- **Test:** "٤:٣٠ is saved as 04:30"; "next run shows the time".

### S8: Arabic copy
- `storage.root.content` "الملفات" is also the Settings section "الملفات" (Profiles). Next to "ملفي" (my profile)
  and "ملفاتي" (My files), the owner cannot tell them apart. Use "الملفات المحفوظة" (matches "Saved files").
  `downloads.requestedByOther` "طلبه ملف آخر" → "طلبه ملف شخصي آخر".
- `downloads.state.failed` "تعذّر" is an unfinished sentence → "تعذّر الحفظ".
- `downloads.progress.pages` "3 من 6 صفحة" is wrong Arabic for 3–10. Use `tn('downloads.progress.pages', total, …)`
  with plural forms ("3 من 6 صفحات", "9 من 24 صفحة").
- `settings.reading.autoDownload.1..3` "التالي 1" / "Next 1" → "فصل واحد · فصلان · 3 فصول" / "1 chapter ·
  2 chapters · 3 chapters" (the segmented label already says "the next chapters").
- The owner reads "أوقف المالك التنزيلات." about themself. Add an owner variant: "التنزيلات متوقفة مؤقتًا." /
  "Downloads are paused."
- `work.delete.unitBody` "لـ {unit}" glues "لـ" to an isolated Latin title. Use "ملف {unit} المحفوظ".
- Test: string snapshot in `i18n` tests for the plural keys. The owner (native speaker) proofreads before release
  (DESIGN §10).

### S9: the `local` source shows "ملفاتي · My files" and "Imported files" in an Arabic UI
- **Files:** `backend/oneshelf/sources/local.py:126,131`; the language chips on the work page, the Downloads rows
  and Settings → Sources.
- **Problem:**
  - For real sources a bilingual brand is their name. For `local` it is the app's own label, so DESIGN §7 "one
    language at a time" (and S-11) applies.
  - The attribution "Imported files" is English text on an Arabic screen.
- **Fix:** in the frontend, a `sourceName(source)` helper that returns `t('sources.local.name')` ("ملفاتي" / "My
  files") and `t('sources.local.attribution')` for id `local`. Use it in WorkScreen, DownloadsScreen and
  SourcesSection.
- **Test:** "the local source reads ملفاتي only in Arabic".

### S10: a cancelled upload cannot be sent again, and the server records it as INTERNAL
- **Files:** `ImportSection.tsx:130`; `backend/oneshelf/api/imports.py:138-150` (reviewer A's side).
- **Reproduced:**
  - Cancel during the upload: the entry ends "أُلغي الرفع." with no action. "رفع" counts idle entries only, so the
    file must be chosen again.
  - The server logged a `ClientDisconnect` traceback and stored the job as `cancelled` with
    `error_code: "INTERNAL"`.
- **Fix:**
  - Frontend: a quiet "Upload again" on a cancelled entry, which resets it to `idle`.
  - Backend: treat `ClientDisconnect` as a cancel with no error code and no traceback.
- **Test:** "a cancelled entry can be uploaded again"; `test_imports_api.py::test_client_disconnect_cancels_quietly`.

---

## 4. LATER

1. The delete dialogs name the count but not the size (plan P3-6: "count and size"). Needs a size in `Track` or a
   preview endpoint.
2. E55 is a full-object PUT, and three components (Sources switch, Pause, Backup form) each send their own
   `current`. Two quick changes in different components can undo each other. Disable all E55 controls while any
   save is pending, or add a PATCH.
3. Rows with `local: 'unavailable'` still offer "Delete file", which answers 503. Hide it while the disk is away.
4. E47 stops silently at `DOWNLOAD_REQUEST_MAX_UNITS`. The toast should say how many were not queued.
5. The toast gives a skipped count without reasons. The `downloads.skip.*` and `downloads.error` strings are
   defined but unused.
6. A direction select is shown for EPUB imports, where the book's own `dir` decides. Hide it for EPUB.
7. "Refresh the list" on an imported work does nothing useful.
8. The finished list grows until server pruning. A "show older" cut at 50 rows would keep the screen short.

## 5. API seams: what the frontend assumed vs. what the server does

| Seam | Frontend assumption (mocks) | Real API | Item |
|---|---|---|---|
| E46 finished jobs | refetched on mutation only | jobs finish on their own; the list goes stale | M1 |
| E46 `paused` | either list's flag | only the polled list is current | M1 |
| Import failure reason | `error_code: "IMPORT_INVALID:<token>"` | bare `IMPORT_INVALID`; reason only in the log | M2 |
| E54 422 reasons | `bad_magic`, … | `type_mismatch`, `incomplete_upload` | M2 |
| E49 on imports | retryable | 404 by design | M3 |
| Local works list | `local/search?q=` lists all | `q` min length 1 → 422 | M4 |
| Root `unadopted` | needs the owner's adopt | auto-adopted on first use | M5 |
| `BackupList.location_state` ≠ ok | disk not connected | `unadopted` on fresh installs | M5 |
| Failed download `error_code` | `errors.*` keys | engine codes (`UNAVAILABLE`, `PARSE_ERROR`, `INTERNAL` …) | S1 |
| `unit_label` | localised "الفصل 4" | source title, `#12` or work title | S2 |
| E46 import title | stem | full file name (E54 gives the stem) | S3 |
| `Track.local_units` after a job | refreshed with units | only with `keys.work` | S4 |
| Upload cancel | job cancelled | cancelled with `error_code: INTERNAL` + traceback | S10 |

Matching and fine: every path and method; the E47 bodies; E48/E49 for downloads (member cancel and retry work,
another member's job is 404); the E52/E53 status codes (204, `{deleted}`, 503 `STORAGE_UNAVAILABLE` while the disk
is away); the E54 query names and values (`direction` rtl/ltr/vertical, `language` incl. `pt-br`); E22 resolve
for `local`; the E55 full object and `source_downloads` overrides (WEBTOON override dropped by the server);
`SourceInfo.downloads` (Noor Book `off`, WEBTOON/Tapas `never`, `local` `off` so no download UI on imported works);
`Unit.local` `ready`/`unavailable` (a renamed content marker turns every row "القرص غير متصل" and back);
`auto_download` PATCH; E56 202 (409 `BACKUP_RUNNING` is handled as "running" in code); a member gets 403 on E55 and sees no owner UI (the full guard suite is reviewer A's).

## 6. Design review (DESIGN.md §2 and §14)

**Screenshots looked at.**
- The 36 committed shots in `docs/design-review/phase-3/`, taken from mocked API states.
- 55 of my own from the live server, at 390×844 and 1440×900, ar-light (owner) and en-dark (member). They cover:
  - Downloads: paused, running with progress, finished with failed and cancelled imports.
  - The work page with download, queued, on-the-server and disk-not-connected states.
  - Both delete dialogs, and an imported work.
  - Settings: Reading, Sources, Storage & backup (fresh, after a backup, content disk unavailable), and the adopt
    dialog.
  - Import files: chosen, uploading at 3 % (throttled), done and failed.
  - Home and Search.

**Anti-slop S-1…S-18:**
- S-1, S-2, S-3 (the only emoji are profile avatars), S-4 (hairline lists, no cards), S-5, S-6 (every icon is a
  state or an action with text), S-8, S-9, S-10, S-12 (download/hard-drive not mirrored; progress fills from
  inline-start), S-13 (static skeleton; determinate upload line), S-14 (failed = icon + word + danger colour),
  S-15 (labels above every field), S-16, S-17, S-18 (toasts only for confirmations; errors inline): **pass**.
- S-7: Downloads and Settings are a centred 720 px column on desktop. This is the existing Settings/Search
  convention, not new in phase 3: **pass**.
- S-11 and §7 "one language at a time": **fails for the `local` source** (S9). File-name bidi fails (S3).

**§14 checklist:**
- Typography: pass. Titles are in the reading face, everything else in Plex; numbers in `<bdi>` with Western
  digits; no tracking.
- Colour: pass. One accent per view (the import "Upload" is the only primary; "Back up now" is secondary).
- Layout: pass against §7 "Downloads" and "Storage & backup". One deviation: the work page has three outlined
  secondary buttons in a row ("Download all", "Download unread", "Delete this work's files"), where the plan says
  secondary *text* buttons, and the destructive one sits beside the downloads. Make "Delete this work's files" a
  quiet danger-text button on its own line (fold into Bundle F1).
- Motion: pass. Only the progress fill transitions; the indeterminate line and durations honour reduced motion.
- Copy: S8.
- Accessibility: axe clean. Keyboard reaches every control. The Delete dialog focuses Cancel and Escape returns
  focus to its trigger. Focus loss and missing announcements: S5.

**Verdict:** the phase-3 screens are calm, flat and editorial and pass the anti-slop list. RTL is designed, not
mirrored. Sign-off after M1–M5 and S3, S8, S9, which are the visible defects: re-shoot `downloads`, `work`,
`settings-storage` and `settings-import` (both themes, both widths) from the live server, not mocks. The committed
shots come from mocks, so they show states the server never produces, such as the label "الفصل 4".

## 7. Work bundles (by file ownership; F1 and F2 run in parallel after the lead step)

**Lead first (contracts and backend, small):**
- `FileJob.error_reason`, plus `importer._finish` and `job_view`/`_schema` (M2).
- `FileJob.unit_number` / `unit_volume` / `unit_title` (S2).
- E46 import title via `stem_of` (S3).
- `ClientDisconnect` → quiet cancel (S10, with reviewer A).
- `types.ts` mirrored.

**Bundle F1: P3-6 ownership** (`src/features/downloads/**`, `src/features/work/**`, `strings/{downloads,work}.ts`):
- M1, M3
- S1, S2 (formatting), S3 (Downloads rows), S4, S5, S6
- S8 items 2, 3, 5, 6
- the work-page button weight (§6)
- the work-page and Downloads parts of S9
- LATER 3–5, 7

**Bundle F2: P3-7 ownership** (`src/features/settings/**`, `src/api/upload.ts`, `strings/{storage,settings}.ts`):
- M2 (mapping), M4, M5
- S3 (Import list), S7
- S8 items 1, 4 (and the `requestedByOther` wording, coordinated with F1)
- the Settings part of S9
- S10 (frontend)
- LATER 2, 6

Each item's named failing test is written first (`superpowers:test-driven-development`). Then both frontend
command sets run, and the shots listed in §6 are taken from the live server.
