import { startTransition, useEffect, useState } from 'react';
import { DESKTOP } from '../../lib/useMediaQuery';

/** Books of a row this window shows, whole or cut at its edge: from the row's start to the end of the page, by the width of
 * a book with its gap (COVER_ROW_ITEM, COVER_ROW). `beside`: Search's list of sites takes 14.5rem at the start. */
export function booksInSight(beside: boolean): number {
  const width = window.innerWidth;
  const page = Math.min(width, 1760); // --page-max
  if (window.matchMedia(DESKTOP).matches)
    return Math.ceil((page - 32 - (beside ? 232 : 0)) / (width >= 1280 ? 200 : 176));
  return width >= 640 ? Math.ceil((page - 100) / 140) : Math.ceil((page - 16) / 124); // a tablet has the rail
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
