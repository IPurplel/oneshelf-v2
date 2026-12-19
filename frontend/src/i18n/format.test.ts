import { makeFormat } from './format';

const ar = makeFormat('ar');
const en = makeFormat('en');

describe('numbers use Western digits in both languages (DESIGN §8.3)', () => {
  it('formats Arabic numbers with Latin digits', () => {
    expect(ar.formatNumber(1234.5)).toMatch(/^1.234[.,٫]5$/);
    expect(ar.formatNumber(12)).toBe('12');
    expect(ar.formatNumber(12)).not.toMatch(/[٠-٩]/);
  });
  it('formats English numbers', () => {
    expect(en.formatNumber(1234.5)).toBe('1,234.5');
  });
});

describe('dates', () => {
  const iso = '2026-12-19T10:30:00Z';
  it('short Arabic date has Western digits', () => {
    const text = ar.formatDate(iso, 'short');
    expect(text).toMatch(/19/);
    expect(text).toMatch(/2026/);
    expect(text).not.toMatch(/[٠-٩]/);
  });
  it('short English date', () => {
    expect(en.formatDate(iso, 'short')).toMatch(/Dec/);
  });
  it('relative dates are measured from now', () => {
    const now = new Date('2026-12-19T12:00:00Z');
    expect(en.formatDate('2026-12-19T11:00:00Z', 'relative', now)).toBe('1 hour ago');
    expect(en.formatDate('2026-12-17T12:00:00Z', 'relative', now)).toBe('2 days ago');
    const text = ar.formatDate('2026-12-17T12:00:00Z', 'relative', now);
    expect(text).not.toMatch(/[٠-٩]/);
  });
});

describe('formatBytes', () => {
  it.each([
    [0, /^0 byte/],
    [1023, /^1,023 byte/],
    [1536, /^1\.5\s?kB/i],
    [5 * 1024 * 1024, /^5\s?MB/],
    [3.2 * 1024 ** 3, /^3\.2\s?GB/],
  ])('%d bytes in English', (n, re) => {
    expect(en.formatBytes(n)).toMatch(re);
  });
  it('Arabic bytes use Western digits', () => {
    expect(ar.formatBytes(5 * 1024 * 1024)).toMatch(/^5/);
  });
});

describe('formatPercent', () => {
  it('takes a fraction', () => {
    expect(en.formatPercent(0.5)).toBe('50%');
    expect(en.formatPercent(0.034)).toBe('3%');
  });
  it('Arabic percent keeps Western digits', () => {
    expect(ar.formatPercent(0.5)).toMatch(/^50/);
  });
});
