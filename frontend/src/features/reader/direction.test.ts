import { describe, expect, it } from 'vitest';
import {
  dragIntent,
  dragOffset,
  keyAction,
  latinKey,
  type PagedDirection,
  pagedDirection,
  releaseAction,
  resolveFit,
  resolveMode,
  swipeAction,
  tapAction,
  turnForDx,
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
  it("'auto' opens a vertical work as a strip and anything else as pages", () => {
    expect(resolveMode('auto', 'vertical')).toBe('strip');
    expect(resolveMode('auto', 'rtl')).toBe('paged');
    expect(resolveMode('auto', 'ltr')).toBe('paged');
  });
  it("'auto' scrolls a work whose pages are tall strips even when the source does not say webtoon", () => {
    // 3asq UnOrdinary: no type on the site, so it is read as manga (rtl); its pages are 1080x62576
    expect(resolveMode('auto', 'rtl', 1080 / 62576)).toBe('strip');
    expect(resolveMode('auto', 'ltr', 0.2)).toBe('strip');
    expect(resolveMode('auto', 'rtl', 2 / 3)).toBe('paged'); // an ordinary manga page
    expect(resolveMode('auto', 'rtl', 1.4)).toBe('paged'); // a double spread
    expect(resolveMode('auto', 'rtl', null)).toBe('paged'); // not measured yet
  });
  it('an explicit paged choice still wins over a tall page', () => {
    expect(resolveMode('paged', 'rtl', 0.02)).toBe('paged');
  });
  it('an explicit mode is respected whatever the work is', () => {
    expect(resolveMode('vertical', 'rtl')).toBe('strip');
    expect(resolveMode('vertical', 'ltr')).toBe('strip');
    expect(resolveMode('paged', 'vertical')).toBe('paged');
  });
  it("'auto' fit is the whole page for PDF and wide screens, width on phones", () => {
    expect(resolveFit('auto', { pdf: true, wide: false })).toBe('height');
    expect(resolveFit('auto', { pdf: false, wide: true })).toBe('height');
    expect(resolveFit('auto', { pdf: false, wide: false })).toBe('width');
  });
  it('an explicit fit is respected, including width on a PDF or a wide screen', () => {
    expect(resolveFit('width', { pdf: true, wide: true })).toBe('width');
    expect(resolveFit('height', { pdf: false, wide: false })).toBe('height');
    expect(resolveFit('original', { pdf: true, wide: true })).toBe('original');
  });
});

describe('touch drag (DESIGN §7.1)', () => {
  it('dragIntent waits for ~10 px, then picks the dominant axis', () => {
    expect(dragIntent(4, 3)).toBe('pending');
    expect(dragIntent(14, 3)).toBe('horizontal');
    expect(dragIntent(3, 14)).toBe('vertical');
    expect(dragIntent(-12, 12)).toBe('vertical');
  });
  it('turnForDx follows the work direction', () => {
    expect(turnForDx(30, 'rtl')).toBe('next');
    expect(turnForDx(-30, 'rtl')).toBe('prev');
    expect(turnForDx(30, 'ltr')).toBe('prev');
    expect(turnForDx(-30, 'ltr')).toBe('next');
    expect(turnForDx(0, 'ltr')).toBeNull();
  });
  it('dragOffset follows the finger, clamps to the width, and resists without a page to turn to', () => {
    expect(dragOffset(120, 400, true)).toBe(120);
    expect(dragOffset(-900, 400, true)).toBe(-400);
    expect(dragOffset(100, 400, false)).toBeCloseTo(35);
    expect(dragOffset(-100, 400, false)).toBeCloseTo(-35);
  });
  it('releaseAction commits past 25 % of the width', () => {
    expect(releaseAction(-110, 0.1, 400, 'ltr')).toBe('next');
    expect(releaseAction(110, 0.1, 400, 'rtl')).toBe('next');
    expect(releaseAction(110, 0.1, 400, 'ltr')).toBe('prev');
  });
  it('releaseAction commits a fast flick (> 0.5 px/ms) even when short', () => {
    expect(releaseAction(-60, -0.75, 400, 'ltr')).toBe('next');
    expect(releaseAction(60, 0.75, 400, 'rtl')).toBe('next');
  });
  it('releaseAction ignores a fast flick back against the drag (velocity sign must match dx)', () => {
    expect(releaseAction(-30, 0.9, 400, 'ltr')).toBeNull();
    expect(releaseAction(30, -0.9, 400, 'rtl')).toBeNull();
  });
  it('releaseAction springs back when short and slow, or a near-motionless flick', () => {
    expect(releaseAction(-60, 0.15, 400, 'ltr')).toBeNull();
    expect(releaseAction(-8, 2, 400, 'ltr')).toBeNull();
  });
});

describe('latinKey', () => {
  it('reads a letter by its place on an Arabic keyboard, and leaves everything else alone', () => {
    expect(latinKey({ key: 'ب', code: 'KeyF' })).toBe('f');
    expect(latinKey({ key: 'ة', code: 'KeyM' })).toBe('m');
    expect(latinKey({ key: 'f', code: 'KeyU' })).toBe('f');
    expect(latinKey({ key: 'ArrowLeft', code: 'ArrowLeft' })).toBe('ArrowLeft');
  });
});
