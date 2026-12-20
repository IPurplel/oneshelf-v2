// Fixture data for collection tests and screenshots (DESIGN S-5: real titles, real Arabic). Never imported by app code.
import type { CollectionDetail, CollectionSummary, WorkSummary } from '../../api/types';
import { works } from '../shelf/testdata';

const at = '2026-12-10T09:00:00Z';
export const summary = (
  id: string,
  name: string,
  over: Partial<CollectionSummary> = {},
): CollectionSummary => ({
  id,
  name,
  description: null,
  item_count: 0,
  cover_ids: [],
  has_work: null,
  created_at: at,
  updated_at: at,
  ...over,
});

export const collectionSummaries: CollectionSummary[] = [
  summary('c-1', 'قبل النوم', {
    description: 'قصص قصيرة وهادئة',
    item_count: 3,
    cover_ids: ['cv-1', 'cv-2', 'cv-3'],
  }),
  summary('c-2', 'Weekend binge', { item_count: 12, cover_ids: ['cv-4'] }),
  summary('c-3', 'روايات عربية', { item_count: 0 }),
];

const member = (key: keyof typeof works, onShelf: boolean, read = 0, total = 10) => ({
  work: works[key] as WorkSummary,
  added_at: at,
  on_shelf: onShelf,
  progress: { last_unit_id: null, last_read_at: null, read_units: read, total_units: total },
});

export const collectionDetail = (over: Partial<CollectionDetail> = {}): CollectionDetail => ({
  ...summary('c-1', 'قبل النوم', { description: 'قصص قصيرة وهادئة', item_count: 3 }),
  items: [member('ayyam', true, 0, 1), member('vagabond', false, 140, 327), member('solo', true, 179, 200)],
  hidden_count: 0,
  ...over,
});
