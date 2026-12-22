import type { BookManifest, PageList, Progress, ReaderContext } from '../../api/types';
import type { MockRoute } from '../../test';

export const unit = (id: string, number: string, title: string | null = null) => ({
  id,
  track_id: 't1',
  title,
  number,
  volume: null,
  unit_type: 'chapter' as const,
  order: Number(number),
  published_at: null,
  availability: 'available' as const,
  external_url: null,
  groups: [],
  missing: false,
  local: 'none' as const,
});

export function context(over: Partial<ReaderContext> = {}): ReaderContext {
  return {
    unit: unit('u1', '12', 'الحبر الأول'),
    track: {
      id: 't1',
      work_id: 'w1',
      source_id: 'mangadex',
      source_key: 'k',
      language: 'ar',
      title: 'الفترة الزرقاء',
      source_url: null,
      cover_id: null,
      reading_direction: 'rtl',
      catalog: { fetched_at: null, complete: true, unit_count: 30, refreshing: false },
      local_units: 0,
    },
    work: { id: 'w1', title: 'Blue Period', content_type: 'manga', creator: null, cover_id: null },
    kind: 'pages',
    page_source: 'images',
    prev_unit_id: 'u0',
    next_unit_id: 'u2',
    reading_direction: 'rtl',
    attribution: 'MangaDex · Group A',
    local: false,
    ...over,
  };
}

export function pageList(count: number, aspect: number | null = null, unitId = 'u1'): PageList {
  return {
    unit_id: unitId,
    count,
    version: 'a1b2c3.data',
    from_cache: true,
    pages: Array.from({ length: count }, (_, index) => ({
      index,
      url: `/api/reader/units/${unitId}/pages/${index}?v=a1b2c3.data`,
      cached: false,
      aspect,
    })),
  };
}

export function progress(over: Partial<Progress> = {}): Progress {
  return {
    unit_id: 'u1',
    work_id: 'w1',
    state: 'unread',
    locator: null,
    fraction: null,
    revision: 0,
    client_id: null,
    client_label: null,
    updated_at: null,
    ...over,
  };
}

/** One page at a time: jsdom's 1024 x 768 screen is wide enough for two, which the spread tests turn on. */
export const settings = (over: Record<string, unknown> = {}) => ({
  content_languages: ['ar', 'en'],
  reader_pages: { mode: 'paged', direction: 'auto', fit: 'auto', spread: 'single' },
  reader_book: { theme: 'light', font: 'serif', font_scale: 1, line_height: 1.6, measure: 'normal' },
  content_filter: { mangadex: ['safe', 'suggestive'] },
  ...over,
});

export function manifest(over: Partial<BookManifest> = {}): BookManifest {
  return {
    unit_id: 'u1',
    title: 'ألف ليلة وليلة',
    language: 'ar',
    direction: 'rtl',
    spine: [0, 1, 2, 3].map((index) => ({
      index,
      url: `/api/reader/units/u1/book/spine/${index}`,
      linear: true,
    })),
    toc: [
      { label: 'المقدمة', spine_index: 0, fragment: null, depth: 0 },
      { label: 'الليلة الأولى', spine_index: 1, fragment: null, depth: 0 },
      { label: 'حكاية التاجر', spine_index: 2, fragment: 'merchant', depth: 1 },
    ],
    sanitizer_version: 1,
    ...over,
  };
}

/** Routes every reader screen needs; spread first, then override. */
export function readerRoutes(opts: {
  ctx?: ReaderContext;
  pages?: PageList;
  progress?: Progress;
  settings?: unknown;
}): MockRoute[] {
  const ctx = opts.ctx ?? context();
  return [
    { method: 'GET', path: `/api/reader/units/${ctx.unit.id}`, body: ctx },
    ...(opts.pages
      ? [{ method: 'GET' as const, path: `/api/reader/units/${ctx.unit.id}/pages`, body: opts.pages }]
      : []),
    { method: 'GET', path: `/api/progress/units/${ctx.unit.id}`, body: opts.progress ?? progress() },
    { method: 'PUT', path: `/api/progress/units/${ctx.unit.id}`, body: progress({ revision: 1 }) },
    { method: 'GET', path: '/api/me/settings', body: opts.settings ?? settings() },
  ];
}
