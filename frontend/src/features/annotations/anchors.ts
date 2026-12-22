import type { EpubTextAnchor, Locator } from '../../api/types';
import { ANCHOR_CONTEXT_CHARS, HIGHLIGHT_QUOTE_MAX_CHARS, MIN_REGION_FRACTION } from './constants';

/*
 * EPUB text anchors (W3C TextPosition + TextQuote, LIB-RESEARCH-016 / Hypothesis as the reference design).
 * Offsets count characters of the sanitized spine document's text. The reader injects its own "Copy link"
 * buttons (`.os-copy`) into the frame; their text is never part of the book, so it is skipped everywhere.
 */

const MARK_ATTR = 'data-os-highlight';

function textNodes(doc: Document): Text[] {
  const body = doc.body;
  if (!body) return [];
  const out: Text[] = [];
  const walker = doc.createTreeWalker(body, NodeFilter.SHOW_TEXT);
  for (let node = walker.nextNode(); node; node = walker.nextNode()) {
    if ((node.parentElement as Element | null)?.closest('.os-copy')) continue;
    out.push(node as Text);
  }
  return out;
}

export function bodyText(doc: Document): string {
  return textNodes(doc)
    .map((n) => n.data)
    .join('');
}

/** Character offset of a DOM boundary point in the book text. */
function offsetOf(doc: Document, node: Node, offset: number): number {
  const boundary = doc.createRange();
  boundary.setStart(doc.body, 0);
  boundary.setEnd(node, offset);
  let total = 0;
  for (const t of textNodes(doc)) {
    if (t === node) return total + offset;
    if (boundary.comparePoint(t, t.length) === 0) total += t.length;
    else break;
  }
  return total;
}

export function anchorFromRange(
  doc: Document,
  range: Range,
  spineIndex: number,
  spineCount: number,
  sanitizerVersion: number,
): EpubTextAnchor | null {
  const text = bodyText(doc);
  const start = offsetOf(doc, range.startContainer, range.startOffset);
  const end = offsetOf(doc, range.endContainer, range.endOffset);
  const exact = text.slice(start, end);
  if (end <= start || exact.trim() === '' || exact.length > HIGHLIGHT_QUOTE_MAX_CHARS) return null;
  return {
    type: 'epub_text',
    spine_index: spineIndex,
    spine_count: spineCount,
    start,
    end,
    exact,
    prefix: text.slice(Math.max(0, start - ANCHOR_CONTEXT_CHARS), start),
    suffix: text.slice(end, end + ANCHOR_CONTEXT_CHARS),
    sanitizer_version: sanitizerVersion,
  };
}

const commonSuffix = (a: string, b: string): number => {
  let n = 0;
  while (n < a.length && n < b.length && a[a.length - 1 - n] === b[b.length - 1 - n]) n++;
  return n;
};
const commonPrefix = (a: string, b: string): number => {
  let n = 0;
  while (n < a.length && n < b.length && a[n] === b[n]) n++;
  return n;
};

/**
 * Where the highlight sits in this document: the stored offsets while they still quote the same text (same
 * sanitizer version, or the same text around it), otherwise the occurrence of the quote whose surroundings match best. null = unplaceable,
 * never a guess on the wrong text.
 */
export function locateAnchor(
  doc: Document,
  anchor: EpubTextAnchor,
  sanitizerVersion: number,
): { start: number; end: number } | null {
  const text = bodyText(doc);
  const sameContext = () =>
    text.slice(Math.max(0, anchor.start - anchor.prefix.length), anchor.start) === anchor.prefix &&
    text.slice(anchor.end, anchor.end + anchor.suffix.length) === anchor.suffix;
  if (
    text.slice(anchor.start, anchor.end) === anchor.exact &&
    (anchor.sanitizer_version === sanitizerVersion || sameContext())
  )
    return { start: anchor.start, end: anchor.end };
  if (!anchor.exact) return null;
  let best = -1;
  let bestScore = -1;
  let tie = false;
  let count = 0;
  for (let at = text.indexOf(anchor.exact); at !== -1; at = text.indexOf(anchor.exact, at + 1)) {
    count++;
    const before = text.slice(Math.max(0, at - anchor.prefix.length), at);
    const after = text.slice(at + anchor.exact.length, at + anchor.exact.length + anchor.suffix.length);
    const score = commonSuffix(before, anchor.prefix) + commonPrefix(after, anchor.suffix);
    if (score > bestScore) {
      best = at;
      bestScore = score;
      tie = false;
    } else if (score === bestScore) tie = true;
  }
  if (best < 0) return null;
  if (count > 1 && (tie || bestScore === 0)) return null;
  return { start: best, end: best + anchor.exact.length };
}

function unwrapMarks(doc: Document): void {
  for (const mark of Array.from(doc.querySelectorAll(`mark[${MARK_ATTR}]`))) {
    const parent = mark.parentNode;
    if (!parent) continue;
    while (mark.firstChild) parent.insertBefore(mark.firstChild, mark);
    parent.removeChild(mark);
    parent.normalize();
  }
}

function wrap(doc: Document, start: number, end: number, id: string): void {
  const pieces: { node: Text; from: number; to: number }[] = [];
  let at = 0;
  for (const node of textNodes(doc)) {
    const nodeStart = at;
    at += node.length;
    if (at <= start || nodeStart >= end) continue;
    pieces.push({ node, from: Math.max(start, nodeStart) - nodeStart, to: Math.min(end, at) - nodeStart });
  }
  for (const { node, from, to } of pieces) {
    let target = node;
    if (from > 0) target = node.splitText(from);
    if (to - from < target.length) target.splitText(to - from);
    const mark = doc.createElement('mark');
    mark.setAttribute(MARK_ATTR, id);
    target.parentNode?.insertBefore(mark, target);
    mark.appendChild(target);
  }
}

/** Redraws all highlights of this spine item. Returns where each one ended up. */
export function applyHighlights(
  doc: Document,
  items: { id: string; anchor: EpubTextAnchor }[],
  sanitizerVersion: number,
): Map<string, 'placed' | 'unplaced'> {
  unwrapMarks(doc);
  const result = new Map<string, 'placed' | 'unplaced'>();
  for (const item of items) {
    const where = locateAnchor(doc, item.anchor, sanitizerVersion);
    if (!where) {
      result.set(item.id, 'unplaced');
      continue;
    }
    wrap(doc, where.start, where.end, item.id);
    result.set(item.id, 'placed');
  }
  return result;
}

export interface Box {
  x: number;
  y: number;
  width: number;
  height: number;
}
export interface Point {
  x: number;
  y: number;
}
export interface Region {
  x: number;
  y: number;
  w: number;
  h: number;
}

const round4 = (n: number): number => Math.round(n * 10000) / 10000;
const clamp01 = (n: number): number => Math.min(1, Math.max(0, n));

/** A pointer drag over the displayed page image as fractions of the page; null when it is only a click. */
export function regionFromDrag(image: Box, a: Point, b: Point): Region | null {
  if (image.width <= 0 || image.height <= 0) return null;
  const x1 = clamp01((Math.min(a.x, b.x) - image.x) / image.width);
  const x2 = clamp01((Math.max(a.x, b.x) - image.x) / image.width);
  const y1 = clamp01((Math.min(a.y, b.y) - image.y) / image.height);
  const y2 = clamp01((Math.max(a.y, b.y) - image.y) / image.height);
  if (x2 - x1 < MIN_REGION_FRACTION || y2 - y1 < MIN_REGION_FRACTION) return null;
  return { x: round4(x1), y: round4(y1), w: round4(x2 - x1), h: round4(y2 - y1) };
}

/** `?at=` value: the progress locator as JSON, URL-encoded. */
export function atParam(locator: Locator): string {
  return encodeURIComponent(JSON.stringify(locator));
}

const finite = (v: unknown): v is number => typeof v === 'number' && Number.isFinite(v);

export function parseAt(value: string | null): Locator | null {
  if (!value) return null;
  let data: unknown;
  try {
    data = JSON.parse(value.startsWith('%') ? decodeURIComponent(value) : value);
  } catch {
    return null;
  }
  if (typeof data !== 'object' || data === null) return null;
  const o = data as Record<string, unknown>;
  if (o.type === 'pages' && finite(o.page_index) && finite(o.page_count)) {
    if (o.page_index < 0 || o.page_count < 1 || o.page_index >= o.page_count) return null;
    return { type: 'pages', page_index: o.page_index, page_count: o.page_count };
  }
  if (o.type === 'epub' && finite(o.spine_index) && finite(o.progression) && finite(o.spine_count)) {
    if (o.spine_index < 0 || o.spine_count < 1 || o.spine_index >= o.spine_count) return null;
    return {
      type: 'epub',
      spine_index: o.spine_index,
      progression: clamp01(o.progression),
      spine_count: o.spine_count,
    };
  }
  return null;
}
