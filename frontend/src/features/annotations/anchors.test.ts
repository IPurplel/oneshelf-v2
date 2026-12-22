import { describe, expect, it } from 'vitest';
import type { EpubTextAnchor } from '../../api/types';
import { anchorFromRange, applyHighlights, atParam, locateAnchor, parseAt, regionFromDrag } from './anchors';

function docWith(html: string): Document {
  const doc = document.implementation.createHTMLDocument('x');
  doc.body.innerHTML = html;
  return doc;
}

const anchor = (over: Partial<EpubTextAnchor> = {}): EpubTextAnchor => ({
  type: 'epub_text',
  spine_index: 1,
  spine_count: 4,
  start: 6,
  end: 11,
  exact: 'world',
  prefix: 'hello ',
  suffix: ' again',
  sanitizer_version: 1,
  ...over,
});

describe('epub anchors', () => {
  it('builds offsets, quote and 32-char context from a selection', () => {
    const doc = docWith('<p>hello world again</p>');
    const text = doc.querySelector('p')?.firstChild as Text;
    const range = doc.createRange();
    range.setStart(text, 6);
    range.setEnd(text, 11);
    const built = anchorFromRange(doc, range, 1, 4, 1);
    expect(built).toMatchObject({
      type: 'epub_text',
      spine_index: 1,
      spine_count: 4,
      start: 6,
      end: 11,
      exact: 'world',
      prefix: 'hello ',
      suffix: ' again',
      sanitizer_version: 1,
    });
  });

  it('ignores the reader-injected copy buttons when counting offsets', () => {
    const doc = docWith('<p>a</p><button class="os-copy">Copy link</button><p>hello world</p>');
    const text = doc.querySelectorAll('p')[1]?.firstChild as Text;
    const range = doc.createRange();
    range.setStart(text, 6);
    range.setEnd(text, 11);
    const built = anchorFromRange(doc, range, 0, 1, 1);
    expect(built?.start).toBe(7);
    expect(built?.exact).toBe('world');
  });

  it('locates by offsets when they still match', () => {
    const doc = docWith('<p>hello world again</p>');
    expect(locateAnchor(doc, anchor(), 1)).toEqual({ start: 6, end: 11 });
  });

  it('reanchors by quote when offsets no longer match', () => {
    const doc = docWith('<p>NEW INTRO. hello world again</p>');
    expect(locateAnchor(doc, anchor(), 1)).toEqual({ start: 17, end: 22 });
  });

  it('reanchors by quote when the sanitizer version changed, preferring matching context', () => {
    const doc = docWith('<p>x world y. hello world again</p>');
    expect(locateAnchor(doc, anchor({ start: 0, end: 5 }), 2)).toEqual({ start: 17, end: 22 });
  });

  it('keeps unchanged offsets across a sanitizer version bump, even where the quote repeats', () => {
    const line = 'the same words again and again. ';
    const doc = docWith(`<p>${line.repeat(4)}</p>`);
    const at = line.length * 2 + 4;
    const text = line.repeat(4);
    const stored = anchor({
      start: at,
      end: at + 4,
      exact: 'same',
      prefix: text.slice(at - 32, at),
      suffix: text.slice(at + 4, at + 36),
    });
    expect(locateAnchor(doc, stored, 2)).toEqual({ start: at, end: at + 4 });
  });

  it('returns null for text that is gone', () => {
    const doc = docWith('<p>nothing here</p>');
    expect(locateAnchor(doc, anchor(), 1)).toBeNull();
  });

  it('wraps a range across elements in marks and removes them again', () => {
    const doc = docWith('<p>hello <em>big</em> world again</p>');
    const result = applyHighlights(
      doc,
      [{ id: 'h1', anchor: anchor({ start: 6, end: 17, exact: 'big world' }) }],
      1,
    );
    expect(result.get('h1')).toBe('placed');
    const marks = Array.from(doc.querySelectorAll('mark[data-os-highlight="h1"]'));
    expect(marks.map((m) => m.textContent).join('')).toBe('big world');
    expect(doc.body.textContent).toBe('hello big world again');
    applyHighlights(doc, [], 1);
    expect(doc.querySelectorAll('mark').length).toBe(0);
    expect(doc.body.textContent).toBe('hello big world again');
  });

  it('marks an unplaceable highlight as unplaced and wraps nothing', () => {
    const doc = docWith('<p>nothing</p>');
    const result = applyHighlights(doc, [{ id: 'h2', anchor: anchor() }], 1);
    expect(result.get('h2')).toBe('unplaced');
    expect(doc.querySelectorAll('mark').length).toBe(0);
  });
});

describe('page regions and locators', () => {
  it('turns a drag inside the image into fractions, clamped', () => {
    const image = { x: 100, y: 50, width: 200, height: 400 };
    expect(regionFromDrag(image, { x: 150, y: 100 }, { x: 250, y: 300 })).toEqual({
      x: 0.25,
      y: 0.125,
      w: 0.5,
      h: 0.5,
    });
    expect(regionFromDrag(image, { x: 0, y: 0 }, { x: 1000, y: 1000 })).toEqual({ x: 0, y: 0, w: 1, h: 1 });
  });

  it('ignores a tiny drag', () => {
    const image = { x: 0, y: 0, width: 200, height: 400 };
    expect(regionFromDrag(image, { x: 10, y: 10 }, { x: 12, y: 12 })).toBeNull();
  });

  it('round-trips the ?at= locator and rejects junk', () => {
    const loc = { type: 'epub' as const, spine_index: 2, progression: 0.4, spine_count: 5 };
    expect(parseAt(atParam(loc))).toEqual(loc);
    expect(parseAt('nonsense')).toBeNull();
    expect(parseAt(null)).toBeNull();
    expect(
      parseAt(encodeURIComponent(JSON.stringify({ type: 'pages', page_index: -1, page_count: 3 }))),
    ).toBeNull();
  });
});
