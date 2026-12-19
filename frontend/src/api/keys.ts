// Query keys: phase-1 plan §5.2. Contract file (lead-owned). Invalidation rules: §5.3.
export const keys = {
  session: ['session'] as const,
  profiles: ['profiles'] as const,
  contentFilter: (profileId: string) => ['profiles', profileId, 'content-filter'] as const,
  me: ['me'] as const,
  meSettings: ['me', 'settings'] as const,
  sources: ['sources'] as const,
  search: (sourceId: string, q: string, page: number, langs: string[]) =>
    ['search', sourceId, q, page, langs] as const,
  work: (workId: string) => ['work', workId] as const,
  workLanguages: (workId: string) => ['work', workId, 'languages'] as const,
  units: (trackId: string) => ['track', trackId, 'units'] as const,
  shelfAll: ['shelf'] as const,
  shelf: (view: string, q: string, sort: string) => ['shelf', 'list', view, q, sort] as const,
  shelfEntry: (workId: string) => ['shelf', 'entry', workId] as const,
  progressAll: ['progress'] as const,
  progressUnit: (unitId: string) => ['progress', 'unit', unitId] as const,
  progressWork: (workId: string) => ['progress', 'work', workId] as const,
  continue: ['progress', 'continue'] as const,
  reader: (unitId: string) => ['reader', unitId] as const,
  pages: (unitId: string) => ['reader', unitId, 'pages'] as const,
  book: (unitId: string) => ['reader', unitId, 'book'] as const,
};
