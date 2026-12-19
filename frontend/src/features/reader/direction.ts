import type { Direction } from '../../api/types';

/** Reading direction of a paged view. Always the work's (or the reader's override), never the UI language (DESIGN §11). */
export type PagedDirection = 'ltr' | 'rtl';
export type ViewMode = 'paged' | 'strip';
export type FitMode = 'width' | 'height' | 'original';
export type KeyResult =
  | 'next'
  | 'prev'
  | 'first'
  | 'last'
  | 'chrome'
  | 'scroll-down'
  | 'scroll-up'
  | 'screen-down'
  | 'screen-up'
  | null;

/** Thirds of the width: RTL puts "next" on the left third, LTR on the right; the middle toggles the chrome. */
export function tapAction(xFraction: number, dir: PagedDirection): 'next' | 'prev' | 'chrome' {
  if (xFraction >= 1 / 3 && xFraction <= 2 / 3) return 'chrome';
  const left = xFraction < 1 / 3;
  if (dir === 'rtl') return left ? 'next' : 'prev';
  return left ? 'prev' : 'next';
}

const SWIPE_MIN = 48;

/** dx > 0 is a finger moving left to right. A printed RTL manga turns that way. */
export function swipeAction(dx: number, dy: number, dir: PagedDirection): 'next' | 'prev' | null {
  if (Math.abs(dx) < SWIPE_MIN || Math.abs(dx) < Math.abs(dy) * 1.5) return null;
  const rightward = dx > 0;
  if (dir === 'rtl') return rightward ? 'next' : 'prev';
  return rightward ? 'prev' : 'next';
}

export function keyAction(key: string, shift: boolean, dir: PagedDirection, mode: ViewMode): KeyResult {
  if (key === 'm' || key === 'Enter') return 'chrome';
  if (key === 'Home') return 'first';
  if (key === 'End') return 'last';
  if (mode === 'strip') {
    if (key === 'ArrowDown') return 'scroll-down';
    if (key === 'ArrowUp') return 'scroll-up';
    if (key === ' ') return shift ? 'screen-up' : 'screen-down';
    if (key === 'PageDown') return 'screen-down';
    if (key === 'PageUp') return 'screen-up';
    return null;
  }
  if (key === ' ') return shift ? 'prev' : 'next';
  if (key === 'PageDown') return 'next';
  if (key === 'PageUp') return 'prev';
  if (key === 'ArrowLeft') return dir === 'rtl' ? 'next' : 'prev';
  if (key === 'ArrowRight') return dir === 'rtl' ? 'prev' : 'next';
  return null;
}

export function pagedDirection(pref: 'auto' | 'ltr' | 'rtl', work: Direction): PagedDirection {
  if (pref !== 'auto') return pref;
  return work === 'rtl' ? 'rtl' : 'ltr';
}

/** `auto` (the stored default) opens vertical works as a strip and everything else as pages; explicit wins. */
export function resolveMode(pref: 'auto' | 'vertical' | 'paged', work: Direction): ViewMode {
  if (pref === 'auto') return work === 'vertical' ? 'strip' : 'paged';
  return pref === 'vertical' ? 'strip' : 'paged';
}

/** `auto` is the stored default: PDFs and wide screens read better as whole pages (DESIGN §11). */
export function resolveFit(pref: FitMode | 'auto', ctx: { pdf: boolean; wide: boolean }): FitMode {
  if (pref === 'auto') return ctx.pdf || ctx.wide ? 'height' : 'width';
  return pref;
}
