import { describe, expect, it } from 'vitest';
import {
  type PagedDirection,
  keyAction,
  pagedDirection,
  resolveFit,
  resolveMode,
  swipeAction,
  tapAction,
} from './direction';

describe('tapAction (thirds of the width, DESIGN §11)', () => {
  it('RTL work: left third next, right third previous, middle chrome', () => {
    expect(tapAction(0.1, 'rtl')).toBe('next');
    expect(tapAction(0.9, 'rtl')).toBe('prev');
    expect(tapAction(0.5, 'rtl')).toBe('chrome');
  });
  it('LTR work is the mirror', () => {
    expect(tapAction(0.1, 'ltr')).toBe('prev');
    expect(tapAction(0.9, 'ltr')).toBe('next');
    expect(tapAction(0.5, 'ltr')).toBe('chrome');
  });
});

describe('swipeAction', () => {
  it('RTL: finger moving left to right is next', () => {
    expect(swipeAction(80, 5, 'rtl')).toBe('next');
    expect(swipeAction(-80, 5, 'rtl')).toBe('prev');
  });
  it('LTR: finger moving right to left is next', () => {
    expect(swipeAction(-80, 5, 'ltr')).toBe('next');
    expect(swipeAction(80, 5, 'ltr')).toBe('prev');
  });
  it('ignores short and mostly vertical movements', () => {
    expect(swipeAction(20, 0, 'rtl')).toBeNull();
    expect(swipeAction(60, 90, 'rtl')).toBeNull();
  });
});

describe('keyAction', () => {
  const k = (key: string, dir: PagedDirection, shift = false) => keyAction(key, shift, dir, 'paged');
  it('arrows follow the work direction', () => {
    expect(k('ArrowLeft', 'rtl')).toBe('next');
    expect(k('ArrowRight', 'rtl')).toBe('prev');
    expect(k('ArrowRight', 'ltr')).toBe('next');
    expect(k('ArrowLeft', 'ltr')).toBe('prev');
  });
  it('space and page keys never depend on direction', () => {
    for (const dir of ['ltr', 'rtl'] as const) {
      expect(k(' ', dir)).toBe('next');
      expect(k(' ', dir, true)).toBe('prev');
      expect(k('PageDown', dir)).toBe('next');
      expect(k('PageUp', dir)).toBe('prev');
    }
  });
  it('Home and End jump', () => {
    expect(k('Home', 'rtl')).toBe('first');
    expect(k('End', 'rtl')).toBe('last');
  });
  it('long strip scrolls natively: arrows and space are scroll actions', () => {
    expect(keyAction('ArrowDown', false, 'ltr', 'strip')).toBe('scroll-down');
    expect(keyAction('ArrowUp', false, 'ltr', 'strip')).toBe('scroll-up');
    expect(keyAction(' ', false, 'ltr', 'strip')).toBe('screen-down');
    expect(keyAction(' ', true, 'ltr', 'strip')).toBe('screen-up');
    expect(keyAction('ArrowLeft', false, 'ltr', 'strip')).toBeNull();
  });
  it('m and Enter toggle chrome in both modes', () => {
    expect(k('m', 'rtl')).toBe('chrome');
    expect(keyAction('Enter', false, 'ltr', 'strip')).toBe('chrome');
  });
});

describe('pagedDirection', () => {
  it('preference wins over the work, auto uses the work', () => {
    expect(pagedDirection('auto', 'rtl')).toBe('rtl');
    expect(pagedDirection('ltr', 'rtl')).toBe('ltr');
    expect(pagedDirection('auto', 'vertical')).toBe('ltr');
  });
});

describe('resolveMode and resolveFit', () => {
  it('a vertical work opens as a strip, a manga work as pages even with the default preference', () => {
    expect(resolveMode('vertical', 'vertical')).toBe('strip');
    expect(resolveMode('vertical', 'rtl')).toBe('paged');
    expect(resolveMode('paged', 'vertical')).toBe('paged');
  });
  it('whole page by default for PDF and wide screens, width on phones', () => {
    expect(resolveFit('width', { pdf: true, wide: false })).toBe('height');
    expect(resolveFit('width', { pdf: false, wide: true })).toBe('height');
    expect(resolveFit('width', { pdf: false, wide: false })).toBe('width');
    expect(resolveFit('original', { pdf: true, wide: true })).toBe('original');
  });
});
