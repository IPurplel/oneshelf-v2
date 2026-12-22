import { unit } from '../shelf/testdata';
import { pickTarget } from './hooks';
import { collapseUploads, groupNames } from './uploads';

const dawn = 'مجموعة الفجر';
const a = (n: number, order = n) => unit(n, { id: `u-${n}a`, order, groups: ['Group A'] });
const b = (n: number, order: number) => unit(n, { id: `u-${n}b`, order, groups: [dawn] });

describe('collapseUploads', () => {
  it('keeps one row per chapter number and the others behind it, in reading order', () => {
    const rows = collapseUploads([a(1), a(2), b(2, 3), a(3, 4)], []);
    expect(rows.map((r) => [r.rep.id, r.others.map((o) => o.id)])).toEqual([
      ['u-1a', []],
      ['u-2a', ['u-2b']],
      ['u-3a', []],
    ]);
  });

  it('the preferred group wins, in the order the preferences were given', () => {
    const rows = collapseUploads([a(2), b(2, 3)], [dawn, 'Group A']);
    expect(rows[0]?.rep.id).toBe('u-2b');
    expect(collapseUploads([a(2), b(2, 3)], ['Group A', dawn])[0]?.rep.id).toBe('u-2a');
  });

  it('a preferred group that has no upload of that chapter falls back to the first upload', () => {
    expect(collapseUploads([a(2), b(2, 3)], ['Nobody'])[0]?.rep.id).toBe('u-2a');
  });

  it('a readable upload beats a preferred one that is only on the publisher’s site', () => {
    const external = unit(2, {
      id: 'u-2x',
      order: 3,
      groups: [dawn],
      availability: 'external',
      external_url: 'https://x.test/2',
    });
    expect(collapseUploads([a(2), external], [dawn])[0]?.rep.id).toBe('u-2a');
  });

  it('units without a number never merge', () => {
    const one = unit(1, { id: 'u-s1', number: null, order: 1 });
    const two = unit(2, { id: 'u-s2', number: null, order: 2 });
    expect(collapseUploads([one, two], [])).toHaveLength(2);
  });
});

describe('collapseUploads with volumes', () => {
  const vol = (id: string, order: number, volume: string | null) =>
    unit(1, { id, order, volume, groups: ['Group A'] });

  it('the same number in another volume is another chapter', () => {
    const rows = collapseUploads([vol('v1', 1, '1'), vol('v2', 2, '2'), vol('v3', 3, '3')], []);
    expect(rows.map((r) => r.rep.id)).toEqual(['v1', 'v2', 'v3']);
  });

  it('an upload that names no volume still merges by number', () => {
    const rows = collapseUploads([vol('v1', 1, '1'), vol('none', 2, null)], []);
    expect(rows.map((r) => [r.rep.id, r.others.map((o) => o.id)])).toEqual([['v1', ['none']]]);
  });
});

describe('groupNames', () => {
  it('lists each distinct group once, most uploads first', () => {
    expect(groupNames([a(1), a(2), b(2, 3)])).toEqual(['Group A', dawn]);
  });
});

describe('pickTarget with duplicate uploads', () => {
  const units = [a(1), b(1, 2), a(2, 3), b(2, 4)];
  it('Start opens the preferred upload of the first chapter', () => {
    expect(pickTarget(units, undefined, [dawn])?.unit.id).toBe('u-1b');
    expect(pickTarget(units, undefined, [])?.unit.id).toBe('u-1a');
  });
  it('a chapter in progress continues in the upload that was opened, not the preferred one', () => {
    const progress = {
      work_id: 'w',
      last_unit_id: 'u-1a',
      last_read_at: null,
      units: { 'u-1a': { state: 'partial' as const, fraction: 0.3 } },
    };
    expect(pickTarget(units, progress, [dawn])?.unit.id).toBe('u-1a');
  });
  it('a finished chapter moves on to the next chapter number, never to its other upload', () => {
    const progress = {
      work_id: 'w',
      last_unit_id: 'u-1a',
      last_read_at: null,
      units: { 'u-1a': { state: 'read' as const, fraction: 1 } },
    };
    expect(pickTarget(units, progress, [])?.unit.id).toBe('u-2a');
    expect(pickTarget(units, progress, [dawn])?.unit.id).toBe('u-2b');
  });
});
