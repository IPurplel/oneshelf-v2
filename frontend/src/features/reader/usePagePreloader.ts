import { useCallback, useEffect, useMemo, useReducer } from 'react';
import {
  READER_CLIENT_MAX_INFLIGHT,
  READER_CLIENT_PRELOAD_AHEAD,
  READER_CLIENT_PRELOAD_BEHIND,
} from '../../lib/readerDefaults';
import { type PreloadHandle, PreloadScheduler } from './preloadScheduler';

/** One image request that can be cancelled by blanking its source (plan P5). */
function loadImage(url: string, onSettle: () => void): PreloadHandle {
  const img = new Image();
  img.decoding = 'async';
  img.onload = onSettle;
  img.onerror = onSettle;
  img.src = url;
  return {
    cancel() {
      img.onload = null;
      img.onerror = null;
      img.src = '';
    },
  };
}

/** Thin hook over PreloadScheduler: `index` is the page on screen (the first visible page in a strip). */
export function usePagePreloader(pageUrls: string[], index: number) {
  const [, rerender] = useReducer((n: number) => n + 1, 0);
  const scheduler = useMemo(
    () =>
      new PreloadScheduler({
        ahead: READER_CLIENT_PRELOAD_AHEAD,
        behind: READER_CLIENT_PRELOAD_BEHIND,
        maxInflight: READER_CLIENT_MAX_INFLIGHT,
        load: loadImage,
      }),
    [],
  );
  useMemo(() => scheduler.setPages(pageUrls), [scheduler, pageUrls]);
  useEffect(() => scheduler.subscribe(rerender), [scheduler]);
  useEffect(() => () => scheduler.dispose(), [scheduler]);
  useEffect(() => {
    if (index >= 0 && index < pageUrls.length) scheduler.setCurrent(index);
  }, [scheduler, index, pageUrls]);

  const urlFor = useCallback((i: number) => scheduler.urlFor(i), [scheduler]);
  const settled = useCallback((i: number) => scheduler.currentSettled(i), [scheduler]);
  const retry = useCallback((i: number) => scheduler.retry(i), [scheduler]);
  const isLoaded = useCallback((i: number) => scheduler.isLoaded(i), [scheduler]);
  return { urlFor, settled, retry, isLoaded };
}
