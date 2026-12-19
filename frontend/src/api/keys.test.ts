import { describe, expect, it } from 'vitest';
import { keys } from './keys';

describe('phase-2 query keys', () => {
  it('latest rows are keyed per source and page, under the sources tree', () => {
    expect(keys.sources.latest('3asq', 1)).toEqual(['sources', '3asq', 'latest', 1]);
    expect(keys.sources.latest('3asq', 1)).not.toEqual(keys.sources.latest('3asq', 2));
    expect(keys.sources.all).toEqual(['sources']);
  });

  it('track preferences sit beside the units of the same track', () => {
    expect(keys.tracks.preferences('t1')).toEqual(['track', 't1', 'preferences']);
    expect(keys.tracks.units('t1')).toEqual(keys.units('t1'));
  });

  it('hidden sources are per profile', () => {
    expect(keys.hiddenSources('p1')).toEqual(['profiles', 'p1', 'hidden-sources']);
  });

  it('the phase-1 sources key still works as an array (invalidation prefix)', () => {
    expect(Array.from(keys.sources)).toEqual(['sources']);
  });
});
