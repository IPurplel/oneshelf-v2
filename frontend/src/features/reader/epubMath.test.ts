import { describe, expect, it } from 'vitest';
import { clampIndex, fractionOf, parseInternalHref, progressionOf, scrollTopFor } from './epubMath';

describe('epub progress math', () => {
  it('progression is scrollTop over the scrollable range, clamped', () => {
    expect(progressionOf(0, 2000, 800)).toBe(0);
    expect(progressionOf(600, 2000, 800)).toBe(0.5);
    expect(progressionOf(5000, 2000, 800)).toBe(1);
    expect(progressionOf(10, 500, 800)).toBe(0);
  });
  it('fraction spreads the progression across the spine', () => {
    expect(fractionOf(0, 0, 10)).toBe(0);
    expect(fractionOf(3, 0.5, 10)).toBeCloseTo(0.35);
    expect(fractionOf(9, 1, 10)).toBe(1);
  });
  it('restores scrollTop from a progression', () => {
    expect(scrollTopFor(0.5, 2000, 800)).toBe(600);
    expect(scrollTopFor(0.5, 500, 800)).toBe(0);
  });
  it('clamps spine indices', () => {
    expect(clampIndex(-1, 5)).toBe(0);
    expect(clampIndex(9, 5)).toBe(4);
  });
});

describe('parseInternalHref', () => {
  it('reads #os:{i}:{frag}', () => {
    expect(parseInternalHref('#os:3:note-1')).toEqual({ spineIndex: 3, fragment: 'note-1' });
    expect(parseInternalHref('#os:3:')).toEqual({ spineIndex: 3, fragment: null });
    expect(parseInternalHref('#os:12')).toEqual({ spineIndex: 12, fragment: null });
  });
  it('returns null for anything else', () => {
    expect(parseInternalHref('#top')).toBeNull();
    expect(parseInternalHref('https://x.test')).toBeNull();
  });
});
