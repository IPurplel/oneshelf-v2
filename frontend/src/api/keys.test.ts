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

describe('phase-3 query keys', () => {
  it('job lists are keyed per scope under one files tree', () => {
    expect(keys.files.jobs('active')).toEqual(['files', 'jobs', 'active']);
    expect(keys.files.jobs('active')).not.toEqual(keys.files.jobs('finished'));
    expect(keys.files.jobs('finished').slice(0, 1)).toEqual(keys.files.all);
  });

  it('storage, settings and backups share the files prefix', () => {
    for (const k of [keys.storage, keys.filesSettings, keys.backups]) {
      expect(k.slice(0, 1)).toEqual(keys.files.all);
    }
    expect(new Set([keys.storage, keys.filesSettings, keys.backups].map((k) => k.join('/'))).size).toBe(3);
  });
});

describe('phase-5 query keys', () => {
  it('collections: one tree, the work-scoped list and each detail under it', () => {
    expect(keys.collections.all).toEqual(['collections']);
    expect(keys.collections.list()).toEqual(['collections', 'list', null]);
    expect(keys.collections.list('w1')).toEqual(['collections', 'list', 'w1']);
    expect(keys.collections.detail('c1')).toEqual(['collections', 'detail', 'c1']);
  });

  it('tags: the profile list and one work’s tags share a prefix', () => {
    expect(keys.tags.all).toEqual(['tags']);
    expect(keys.tags.list).toEqual(['tags', 'list']);
    expect(keys.tags.work('w1')).toEqual(['tags', 'work', 'w1']);
  });

  it('a note and a correction hang under their work', () => {
    expect(keys.note('w1')).toEqual(['work', 'w1', 'note']);
    expect(keys.correction('w1')).toEqual(['work', 'w1', 'correction']);
    expect(keys.note('w1').slice(0, 2)).toEqual(keys.work('w1'));
  });

  it('annotations per unit and per work under one prefix', () => {
    expect(keys.annotations.all).toEqual(['annotations']);
    expect(keys.annotations.unit('u1')).toEqual(['annotations', 'unit', 'u1']);
    expect(keys.annotations.work('w1')).toEqual(['annotations', 'work', 'w1']);
  });

  it('history: list, stats by range and zone, and settings', () => {
    expect(keys.history.all).toEqual(['history']);
    expect(keys.history.list).toEqual(['history', 'list']);
    expect(keys.history.stats('30d', 'Asia/Riyadh')).toEqual(['history', 'stats', '30d', 'Asia/Riyadh']);
    expect(keys.history.settings).toEqual(['history', 'settings']);
  });

  it('smart shelves: list, detail, items and preview', () => {
    expect(keys.smartShelves.all).toEqual(['smart-shelves']);
    expect(keys.smartShelves.list).toEqual(['smart-shelves', 'list']);
    expect(keys.smartShelves.detail('s1')).toEqual(['smart-shelves', 'detail', 's1']);
    expect(keys.smartShelves.items('s1')).toEqual(['smart-shelves', 'items', 's1']);
    expect(keys.smartShelves.preview('{"v":1}')).toEqual(['smart-shelves', 'preview', '{"v":1}']);
  });
});
