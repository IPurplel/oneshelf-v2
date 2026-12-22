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
  return turnForDx(dx, dir);
}

/** Which way a horizontal movement of `dx` px turns the page; null when it does not move. */
export function turnForDx(dx: number, dir: PagedDirection): 'next' | 'prev' | null {
  if (dx === 0) return null;
  const rightward = dx > 0;
  if (dir === 'rtl') return rightward ? 'next' : 'prev';
  return rightward ? 'prev' : 'next';
}

const DRAG_SLOP = 10;
const RUBBER_BAND = 0.35;
const COMMIT_FRACTION = 0.25;
const COMMIT_VELOCITY = 0.5; // px per ms
const COMMIT_FLICK_MIN = 24; // a flick still has to travel this far

/** Follow-the-finger drag (DESIGN §7.1): after ~10 px the dominant axis decides; vertical never drags. */
export function dragIntent(dx: number, dy: number): 'pending' | 'horizontal' | 'vertical' {
  if (Math.max(Math.abs(dx), Math.abs(dy)) < DRAG_SLOP) return 'pending';
  return Math.abs(dx) > Math.abs(dy) ? 'horizontal' : 'vertical';
}

/** Page offset while dragging: up to one screen width, with rubber-band resistance when there is nothing to turn to. */
export function dragOffset(dx: number, width: number, canTurn: boolean): number {
  const clamped = Math.max(-width, Math.min(width, dx));
  return canTurn ? clamped : clamped * RUBBER_BAND;
}

/** On release: commit past 25 % of the width, or a fast flick; otherwise the page springs back (null). */
export function releaseAction(
  dx: number,
  velocity: number, // px per ms, recent movement
  width: number,
  dir: PagedDirection,
): 'next' | 'prev' | null {
  const distance = Math.abs(dx);
  const far = distance > width * COMMIT_FRACTION;
  // the flick must move the way the finger travelled overall, or a flick back would turn the page
  const fast =
    distance >= COMMIT_FLICK_MIN &&
    Math.abs(velocity) > COMMIT_VELOCITY &&
    Math.sign(velocity) === Math.sign(dx);
  return far || fast ? turnForDx(dx, dir) : null;
}

/** The letter on the key: with an Arabic layout `key` is an Arabic letter, so its place on the keyboard decides. */
export function latinKey(event: Pick<KeyboardEvent, 'key' | 'code'>): string {
  const { key, code } = event;
  if (key.length === 1 && key > '\u007f' && /^Key[A-Z]$/.test(code)) return code.slice(3).toLowerCase();
  return key;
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

/** A page at least this many times taller than wide is a long webtoon strip, not a printed page (about 0.7). */
export const STRIP_MAX_ASPECT = 1 / 3;

/**
 * `auto` (the stored default) opens vertical works as a strip and everything else as pages; explicit wins.
 * `pageAspect` (width / height of a loaded page) catches webtoons a source did not label: a strip
 * 1080 px wide and 60 000 px tall would show as a thin line in paged mode.
 */
export function resolveMode(
  pref: 'auto' | 'vertical' | 'paged',
  work: Direction,
  pageAspect: number | null = null,
): ViewMode {
  if (pref === 'auto') {
    const tall = pageAspect !== null && pageAspect > 0 && pageAspect < STRIP_MAX_ASPECT;
    return work === 'vertical' || tall ? 'strip' : 'paged';
  }
  return pref === 'vertical' ? 'strip' : 'paged';
}

/** `auto` is the stored default: PDFs and wide screens read better as whole pages (DESIGN §11). */
export function resolveFit(pref: FitMode | 'auto', ctx: { pdf: boolean; wide: boolean }): FitMode {
  if (pref === 'auto') return ctx.pdf || ctx.wide ? 'height' : 'width';
  return pref;
}
