import { startTransition, useEffect, useState } from 'react';

/** Books of a row this window can show, whole or in part (COVER_ROW_ITEM and its gap at their narrowest; the page has a
 * largest width). They are drawn as soon as the source answers, the rest when the page is idle: a phone's processor and
 * the server's cover lanes then work on what is on screen first. */
const inSight = () => Math.min(9, Math.ceil(window.innerWidth / 124));

/** A row of `count` books: `sight` are on screen from the start; draw up to `ready`, which reaches `count` when idle. */
export function useRowSight(count: number): { sight: number; ready: number } {
  const [sight] = useState(inSight);
  const [ready, setReady] = useState(0);
  useEffect(() => {
    const go = () => startTransition(() => setReady(count));
    if (!('requestIdleCallback' in window)) {
      const id = setTimeout(go, 200); // Safari
      return () => clearTimeout(id);
    }
    const id = requestIdleCallback(go, { timeout: 1000 });
    return () => cancelIdleCallback(id);
  }, [count]);
  return { sight, ready: Math.max(sight, ready) };
}
