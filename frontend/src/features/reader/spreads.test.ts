import { describe, expect, it } from 'vitest';
import { buildSpreads, spreadAt } from './spreads';

const none = () => false;

describe('buildSpreads', () => {
  it('leaves the cover alone and pairs the rest', () => {
    expect(buildSpreads(6, none)).toEqual([
      [0, 0],
      [1, 2],
      [3, 4],
      [5, 5],
    ]);
  });

  it('shows a page that is already a spread alone, and never pairs across it', () => {
    expect(buildSpreads(7, (i) => i === 2)).toEqual([
      [0, 0],
      [1, 1],
      [2, 2],
      [3, 4],
      [5, 6],
    ]);
  });

  it('covers every page exactly once', () => {
    for (const count of [0, 1, 2, 3, 18, 19]) {
      const pages = buildSpreads(count, (i) => i % 5 === 4).flatMap(([a, b]) => (a === b ? [a] : [a, b]));
      expect(pages).toEqual(Array.from({ length: count }, (_, i) => i));
    }
  });
});

describe('spreadAt', () => {
  it('finds the pair from either page, and passes the end card through', () => {
    const spreads = buildSpreads(6, none);
    expect(spreadAt(spreads, 1)).toEqual([1, 2]);
    expect(spreadAt(spreads, 2)).toEqual([1, 2]);
    expect(spreadAt(spreads, 6)).toEqual([6, 6]);
  });
});
