// Fixture data for tests and screenshots (DESIGN S-5: real titles, real Arabic). Never imported by app code.
import type {
  CollectionSummary,
  SmartQuery,
  SmartShelf,
  SmartShelfItem,
  SourceInfo,
  Tag,
  WorkSummary,
} from '../../api/types';
import { works } from '../shelf/testdata';

export const emptyQueryFixture: SmartQuery = {
  v: 1,
  on_shelf: null,
  states: [],
  favorite: null,
  tags_all: [],
  tags_any: [],
  tags_none: [],
  collections_any: [],
  sources: [],
  content_types: [],
  has_note: null,
  has_annotations: null,
  text: '',
  sort: 'recent',
};

export const shelves: SmartShelf[] = [
  {
    id: 's-unread',
    name: 'مانغا لم أبدأها',
    query: { ...emptyQueryFixture, states: ['unread'], content_types: ['manga'] },
    created_at: '2026-12-10T08:00:00Z',
    updated_at: '2026-12-10T08:00:00Z',
  },
  {
    id: 's-fav',
    name: 'Favourite novels',
    query: { ...emptyQueryFixture, favorite: true, content_types: ['novel'], sort: 'title' },
    created_at: '2026-12-11T08:00:00Z',
    updated_at: '2026-12-11T08:00:00Z',
  },
];

export const matchItems: SmartShelfItem[] = ([works.onepiece, works.solo] as WorkSummary[]).map((work) => ({
  work,
  entry: null,
  progress: { last_unit_id: null, last_read_at: null, read_units: 0, total_units: 12 },
}));

export const tags: Tag[] = [
  { id: 't-isekai', name: 'Isekai', work_count: 3 },
  { id: 't-classic', name: 'كلاسيكيات', work_count: 2 },
];

export const collections: CollectionSummary[] = [
  {
    id: 'c-night',
    name: 'قراءة الليل',
    description: null,
    item_count: 4,
    cover_ids: [],
    has_work: null,
    created_at: '2026-12-01T08:00:00Z',
    updated_at: '2026-12-01T08:00:00Z',
  },
];

export const sources = [
  { id: 'mangadex', name: 'MangaDex' },
  { id: '3asq', name: 'العاشق' },
] as unknown as SourceInfo[];
