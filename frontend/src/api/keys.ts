// Query keys: phase-1 plan §5.2. Contract file (lead-owned). Invalidation rules: §5.3.
export const keys = {
  session: ['session'] as const,
  profiles: ['profiles'] as const,
  people: ['profiles', 'people'] as const,
  myAccount: ['me', 'account'] as const,
  contentFilter: (profileId: string) => ['profiles', profileId, 'content-filter'] as const,
  me: ['me'] as const,
  meSettings: ['me', 'settings'] as const,
  // `keys.sources` stays the phase-1 array (prefix of the list and every `latest` key); phase 2 adds helpers.
  // After E19 invalidate `sources.all` plus, for that source id, `['search', id]` (every search key starts there).
  sources: Object.assign(['sources'] as const, {
    all: ['sources'] as const,
    latest: (sourceId: string, page: number) => ['sources', sourceId, 'latest', page] as const,
  }),
  search: (sourceId: string, q: string, page: number, langs: string[]) =>
    ['search', sourceId, q, page, langs] as const,
  work: (workId: string) => ['work', workId] as const,
  workLanguages: (workId: string) => ['work', workId, 'languages'] as const,
  units: (trackId: string) => ['track', trackId, 'units'] as const,
  tracks: {
    units: (trackId: string) => ['track', trackId, 'units'] as const,
    preferences: (trackId: string) => ['track', trackId, 'preferences'] as const,
  },
  hiddenSources: (profileId: string) => ['profiles', profileId, 'hidden-sources'] as const,
  shelfAll: ['shelf'] as const,
  shelf: (view: string, q: string, sort: string) => ['shelf', 'list', view, q, sort] as const,
  /** the first works of the shelf, for a row */
  shelfRow: (limit: number) => ['shelf', 'row', limit] as const,
  shelfEntry: (workId: string) => ['shelf', 'entry', workId] as const,
  progressAll: ['progress'] as const,
  progressUnit: (unitId: string) => ['progress', 'unit', unitId] as const,
  progressWork: (workId: string) => ['progress', 'work', workId] as const,
  continue: ['progress', 'continue'] as const,
  reader: (unitId: string) => ['reader', unitId] as const,
  pages: (unitId: string) => ['reader', unitId, 'pages'] as const,
  book: (unitId: string) => ['reader', unitId, 'book'] as const,
  // phase 3 (phase-3 plan §4.6). `scope` is the E46 query: active or finished jobs (members see their own, the owner all).
  files: {
    all: ['files'] as const,
    jobs: (scope: 'active' | 'finished') => ['files', 'jobs', scope] as const,
  },
  storage: ['files', 'storage'] as const,
  filesSettings: ['files', 'settings'] as const,
  backups: ['files', 'backups'] as const,
  monitor: ['monitor'] as const,
  // phase 4 (docs/plan/phase-4.md §4.5). Invalidate `follows.all` after E62/E63/E64/E69 and on every live event
  // of type follow/units/notification/resync; `notifications.all` after E66 and on notification/
  // notifications_read/resync. E66 also changes `follows.summary` (it sits under `follows.all`).
  follows: {
    all: ['follows'] as const,
    list: ['follows', 'list'] as const,
    summary: ['follows', 'summary'] as const,
    work: (workId: string) => ['follows', 'work', workId] as const,
  },
  notifications: {
    all: ['notifications'] as const,
    list: ['notifications', 'list'] as const,
  },
  // ---- phase 5: Organise (docs/plan/phase-5.md §4.4; invalidation rules there) ----
  collections: {
    all: ['collections'] as const,
    /** `workId` adds `has_work` per collection (E80 `?work_id=`) */
    list: (workId?: string) => ['collections', 'list', workId ?? null] as const,
    detail: (collectionId: string) => ['collections', 'detail', collectionId] as const,
  },
  tags: {
    all: ['tags'] as const,
    list: ['tags', 'list'] as const,
    work: (workId: string) => ['tags', 'work', workId] as const,
  },
  note: (workId: string) => ['work', workId, 'note'] as const,
  correction: (workId: string) => ['work', workId, 'correction'] as const,
  annotations: {
    all: ['annotations'] as const,
    unit: (unitId: string) => ['annotations', 'unit', unitId] as const,
    work: (workId: string) => ['annotations', 'work', workId] as const,
  },
  history: {
    all: ['history'] as const,
    list: ['history', 'list'] as const,
    stats: (range: string, tz: string) => ['history', 'stats', range, tz] as const,
    settings: ['history', 'settings'] as const,
  },
  smartShelves: {
    all: ['smart-shelves'] as const,
    list: ['smart-shelves', 'list'] as const,
    detail: (shelfId: string) => ['smart-shelves', 'detail', shelfId] as const,
    items: (shelfId: string) => ['smart-shelves', 'items', shelfId] as const,
    /** its first works and its count, for the list of shelves */
    short: (shelfId: string) => ['smart-shelves', 'items', shelfId, 'short'] as const,
    /** `queryJson` = JSON.stringify of the SmartQuery being edited */
    preview: (queryJson: string) => ['smart-shelves', 'preview', queryJson] as const,
  },
};
