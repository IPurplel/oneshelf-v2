/** The pages shown together, first and last (the same number for a page shown alone). */
export type Spread = readonly [first: number, last: number];

/**
 * Two facing pages, as in a printed volume: the first page (the cover) stands alone, a page that is itself a drawn
 * spread (wider than tall) stands alone, and the others pair up in reading order.
 */
export function buildSpreads(count: number, isWide: (index: number) => boolean): Spread[] {
  const out: Spread[] = [];
  let i = 0;
  while (i < count) {
    const pair = i > 0 && i + 1 < count && !isWide(i) && !isWide(i + 1);
    out.push(pair ? [i, i + 1] : [i, i]);
    i += pair ? 2 : 1;
  }
  return out;
}

/** The spread that holds a page; past the last page (the end card) it is that index alone. */
export function spreadAt(spreads: readonly Spread[], index: number): Spread {
  return spreads.find(([first, last]) => index >= first && index <= last) ?? [index, index];
}
