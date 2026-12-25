import { useEffect, useRef, useState } from 'react';
import { coverUrl } from '../../api/client';
import { isPaddedCover } from '../../lib/coverTint';

/** How a cover holds up at stage size: `small` has too few pixels, `strip` is a wide picture on a plain card, `none` did
 * not come in time. */
export type CoverQuality = 'good' | 'small' | 'strip' | 'none';

const MIN_WIDTH = 260;
/** The server answers "not yet" as an error (see Cover); ask again after these waits (ms), then go on without it. */
const RETRY_AFTER = [500, 1000, 2000];
/** ms a cover may take in all before the stage stops waiting for it */
const PATIENCE = 5000;

export function judgeCover(img: HTMLImageElement): CoverQuality {
  if (isPaddedCover(img)) return 'strip';
  return img.naturalWidth < MIN_WIDTH ? 'small' : 'good';
}

/** Loads the covers (the rows below show the same files) and says how each holds up; an id is missing until it is known. */
export function useCoverQuality(ids: string[]): Record<string, CoverQuality> {
  const [known, setKnown] = useState<Record<string, CoverQuality>>({});
  const asked = useRef(new Map<string, () => void>());
  useEffect(() => {
    for (const id of ids) {
      if (asked.current.has(id)) continue;
      const img = new Image();
      const timers = new Set<ReturnType<typeof setTimeout>>();
      const stop = () => {
        for (const timer of timers) clearTimeout(timer);
        img.onload = null;
        img.onerror = null;
      };
      const done = (quality: CoverQuality) => {
        stop();
        setKnown((old) => ({ ...old, [id]: quality }));
      };
      let attempt = 0;
      img.onload = () => done(judgeCover(img));
      img.onerror = () => {
        const wait = RETRY_AFTER[attempt];
        attempt += 1;
        if (wait === undefined) return done('none');
        timers.add(
          setTimeout(() => {
            img.src = coverUrl(id);
          }, wait),
        );
      };
      timers.add(setTimeout(() => done('none'), PATIENCE));
      img.src = coverUrl(id);
      asked.current.set(id, stop);
    }
  }, [ids]);
  useEffect(() => {
    const all = asked.current;
    return () => {
      for (const stop of all.values()) stop();
      all.clear(); // a second mount (StrictMode) asks again
    };
  }, []);
  return known;
}
