// Fixture data for tests and screenshots: real titles, real Arabic (DESIGN S-5). Never imported by app code.
import type {
  ContinueItem,
  Listing,
  ShelfItem,
  SourceInfo,
  Track,
  Unit,
  WorkDetail,
  WorkSummary,
} from '../../api/types';

export const works: Record<string, WorkSummary> = {
  onepiece: { id: 'w-op', title: 'ون بيس', content_type: 'manga', creator: 'إييتشيرو أودا', cover_id: null },
  solo: { id: 'w-sl', title: 'Solo Leveling', content_type: 'manhwa', creator: 'Chugong', cover_id: null },
  ayyam: { id: 'w-ay', title: 'الأيام', content_type: 'book', creator: 'طه حسين', cover_id: null },
  pride: {
    id: 'w-pp',
    title: 'Pride and Prejudice',
    content_type: 'book',
    creator: 'Jane Austen',
    cover_id: null,
  },
  bamboo: {
    id: 'w-bb',
    title: 'ساق البامبو',
    content_type: 'novel',
    creator: 'سعود السنعوسي',
    cover_id: null,
  },
  vagabond: {
    id: 'w-vg',
    title: 'Vagabond',
    content_type: 'manga',
    creator: 'Takehiko Inoue',
    cover_id: null,
  },
};
const at = (day: number) => `2026-12-${String(day).padStart(2, '0')}T09:00:00Z`;

export const continueItems: ContinueItem[] = [
  {
    work: works.onepiece as WorkSummary,
    unit: { id: 'u-op-1089', track_id: 't-op', title: null, number: '1089' },
    state: 'partial',
    fraction: 0.42,
    updated_at: at(18),
    next_unit_id: 'u-op-1090',
  },
  {
    work: works.solo as WorkSummary,
    unit: { id: 'u-sl-179', track_id: 't-sl', title: null, number: '179' },
    state: 'read',
    fraction: 1,
    updated_at: at(17),
    next_unit_id: 'u-sl-180',
  },
  {
    work: works.ayyam as WorkSummary,
    unit: { id: 'u-ay-1', track_id: 't-ay', title: 'الأيام', number: null },
    state: 'partial',
    fraction: 0.18,
    updated_at: at(15),
    next_unit_id: null,
  },
];

const shelfItem = (key: keyof typeof works, read: number, total: number, extra = {}): ShelfItem => ({
  work: works[key] as WorkSummary,
  entry: {
    work_id: (works[key] as WorkSummary).id,
    added_at: at(2),
    updated_at: at(14),
    is_favorite: false,
    completed_at: null,
    ...extra,
  },
  progress: { last_unit_id: null, last_read_at: at(14), read_units: read, total_units: total },
});
export const shelfItems: ShelfItem[] = [
  shelfItem('onepiece', 1088, 1120),
  shelfItem('solo', 179, 200, { is_favorite: true }),
  shelfItem('ayyam', 0, 1),
  shelfItem('pride', 1, 1, { completed_at: at(10) }),
  shelfItem('bamboo', 0, 1),
  shelfItem('vagabond', 140, 327),
];

export const sources: SourceInfo[] = [
  {
    id: '3asq',
    name: 'العاشق',
    kinds: ['manga', 'manhwa'],
    languages: ['ar'],
    capabilities: ['search', 'work', 'catalog', 'pages'],
    homepage_url: 'https://3asq.org',
    attribution: 'العاشق · 3asq.org',
    enabled: true,
    status: 'ok',
    status_detail: null,
    rated: false,
    downloads: 'off',
    settings: {},
    access_levels: [],
  },
  {
    id: 'mangadex',
    name: 'MangaDex',
    kinds: ['manga', 'manhwa', 'manhua'],
    languages: null,
    capabilities: ['search', 'work', 'catalog', 'pages'],
    homepage_url: 'https://mangadex.org',
    attribution: 'MangaDex',
    enabled: true,
    status: 'ok',
    status_detail: null,
    rated: true,
    downloads: 'off',
    settings: { data_saver: false },
    access_levels: [],
  },
  {
    id: 'noorbook',
    name: 'نور بوك',
    kinds: ['book'],
    languages: ['ar'],
    capabilities: ['search', 'work', 'catalog', 'book_file'],
    homepage_url: 'https://www.noor-book.com',
    attribution: 'نور بوك · noor-book.com',
    enabled: true,
    status: 'ok',
    status_detail: null,
    rated: false,
    downloads: 'off',
    settings: {},
    access_levels: [],
  },
  {
    id: 'gutenberg',
    name: 'Project Gutenberg',
    kinds: ['book'],
    languages: null,
    capabilities: ['search', 'work', 'catalog', 'book_file'],
    homepage_url: 'https://www.gutenberg.org',
    attribution: 'Project Gutenberg',
    enabled: true,
    status: 'ok',
    status_detail: null,
    rated: false,
    downloads: 'off',
    settings: {},
    access_levels: [],
  },
];

export const listing = (over: Partial<Listing> = {}): Listing => ({
  source_id: 'mangadex',
  source_key: 'md-1',
  title: 'Vagabond',
  alt_titles: [],
  description: null,
  creator: 'Takehiko Inoue',
  content_type: 'manga',
  original_language: 'ja',
  languages: ['en'],
  content_rating: 'suggestive',
  cover_id: null,
  source_url: null,
  ...over,
});

export const track = (over: Partial<Track> = {}): Track => ({
  id: 't-op',
  work_id: 'w-op',
  source_id: '3asq',
  source_key: 'one-piece',
  language: 'ar',
  title: 'ون بيس',
  source_url: 'https://3asq.org/manga/one-piece',
  cover_id: null,
  reading_direction: 'rtl',
  catalog: { fetched_at: '2026-12-19T07:00:00Z', complete: true, unit_count: 3, refreshing: false },
  local_units: 0,
  ...over,
});

export const workDetail = (over: Partial<WorkDetail> = {}): WorkDetail => ({
  ...(works.onepiece as WorkSummary),
  original_title: 'ONE PIECE',
  description:
    'قرصان شاب يدعى لوفي يبحر مع طاقمه بحثًا عن الكنز الأعظم، ليصبح ملك القراصنة. رحلة طويلة عبر جزر وبحار ومعارك وصداقات.',
  content_rating: null,
  tracks: [track()],
  ...over,
});

export const unit = (n: number, over: Partial<Unit> = {}): Unit => ({
  id: `u-op-${n}`,
  track_id: 't-op',
  title: null,
  number: String(n),
  volume: null,
  unit_type: 'chapter',
  order: n,
  published_at: `2026-1${n % 3}-0${(n % 8) + 1}T10:00:00Z`,
  availability: 'available',
  external_url: null,
  groups: ['فريق ون بيس'],
  missing: false,
  local: 'none',
  ...over,
});
