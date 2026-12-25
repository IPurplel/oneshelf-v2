import type { Listing } from '../../api/types';
import { listing } from '../shelf/testdata';
import { mergePicks, STAGE_LIMIT, suitsHome } from './picks';

const from = (source: string, n: number, cover = true): Listing[] =>
  Array.from({ length: n }, (_, i) =>
    listing({ source_id: source, source_key: `${source}-${i}`, cover_id: cover ? `c-${source}-${i}` : null }),
  );
const names = (items: Listing[]) => items.map((i) => i.source_key);

describe('mergePicks', () => {
  it('takes one work per site while others are still loading, then fills up in turns', () => {
    const early = mergePicks([], [from('a', 3), undefined, from('b', 3)], false);
    expect(names(early)).toEqual(['a-0', 'b-0']);
    expect(names(mergePicks(early, [from('a', 3), from('c', 1), from('b', 3)], true))).toEqual([
      'a-0',
      'b-0',
      'c-0',
      'a-1',
      'b-1',
      'a-2',
      'b-2',
    ]);
  });

  it('never moves or drops a work that is already shown', () => {
    const shown = from('late', 1);
    expect(mergePicks(shown, [from('a', 2)], true)[0]).toBe(shown[0]);
  });

  it('stops at the limit', () => {
    expect(mergePicks([], [from('a', 40)], true)).toHaveLength(STAGE_LIMIT);
  });

  it('shows works with a cover, and those without only when there is nothing else', () => {
    expect(names(mergePicks([], [from('a', 2, false), from('b', 1)], true))).toEqual(['b-0']);
    expect(names(mergePicks([], [from('a', 2, false)], false))).toEqual([]);
    expect(names(mergePicks([], [from('a', 2, false)], true))).toEqual(['a-0', 'a-1']);
  });
});

describe('suitsHome', () => {
  it.each([
    [null, '3asq', true],
    ['safe', 'mangadex', true],
    ['suggestive', 'mangadex', false],
    ['erotica', 'mangadex', false],
    [null, 'positivenegatives', false],
  ] as const)('rating %s from %s: %s', (content_rating, source_id, expected) => {
    expect(suitsHome(listing({ content_rating, source_id }))).toBe(expected);
  });
});
