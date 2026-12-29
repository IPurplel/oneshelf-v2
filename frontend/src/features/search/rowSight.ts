import { startTransition, useEffect, useState } from 'react';
import { DESKTOP } from '../../lib/useMediaQuery';

/** Books of a row this window shows, whole or cut at its edge: from the row's start to the end of the page, by the width of
 * a book with its gap (`search`: COVER_ROW_ITEM in COVER_ROW; `home`: HOME_ROW_ITEM in HOME_ROW, features/home/rows.ts). */
export function booksInSight(row: 'search' | 'home'): number {
  const width = window.innerWidth;
  const page = Math.min(width, 1760); // --page-max
  if (window.matchMedia(DESKTOP).matches) {
    // on Home a book is a share of the row, so a whole number of them fills it to the edge
    if (row === 'home') return width >= 1536 ? 8 : width >= 1280 ? 7 : 5;
    return Math.ceil((page - 32) / (width >= 1280 ? 200 : 176));
  }
  // a tablet has the rail; from 768 px the gap of Home's rows is wider
  if (width >= 640) return Math.ceil((page - 100) / (row === 'home' && width >= 768 ? 148 : 140));
  return row === 'home' ? 4 : Math.ceil((page - 16) / 124); // Home: 3.35 books to a row
}

/**
 * How many covers a row of `count` books may draw: those in sight as soon as the source answers, the rest when the page is
 * idle, so a phone's processor and the server's cover lanes work on what is on screen first. Only the pictures wait: every
 * book has its place and its label from the start, or the page would move under the reader. A row that comes back with its
 * books (Back) is whole at once.
 */
export function useCoversReady(count: number, inSight: number): number {
  const [ready, setReady] = useState(count);
  useEffect(() => {
    const go = () => startTransition(() => setReady(count));
    if (!('requestIdleCallback' in window)) {
      const id = setTimeout(go, 200); // Safari
      return () => clearTimeout(id);
    }
    const id = requestIdleCallback(go, { timeout: 1000 });
    return () => cancelIdleCallback(id);
  }, [count]);
  return Math.max(inSight, ready);
}
