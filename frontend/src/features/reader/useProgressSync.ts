import { useQueryClient } from '@tanstack/react-query';
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { api } from '../../api/client';
import { keys } from '../../api/keys';
import type { Locator, Progress, ProgressWrite } from '../../api/types';
import { getClientId, getClientLabel } from '../../lib/clientId';
import { ProgressSyncCore } from './progressSync';

export const PROGRESS_DEBOUNCE_MS = 1500;

/**
 * Loads E35 in parallel with the first page (never blocks it), saves with a 1.5 s debounce, flushes on chapter
 * end / unmount / hide (beacon), refetches on focus, and exposes a conflict instead of overwriting (plan P5).
 */
export function useProgressSync(unitId: string, workId: string) {
  const queryClient = useQueryClient();
  const [initial, setInitial] = useState<Progress | null | undefined>(undefined);
  const [conflict, setConflict] = useState<Progress | null>(null);
  const path = `/api/progress/units/${unitId}`;

  const core = useMemo(
    () =>
      new ProgressSyncCore({
        debounceMs: PROGRESS_DEBOUNCE_MS,
        clientId: getClientId(),
        clientLabel: getClientLabel(),
        get: () => api.get<Progress>(path),
        put: (body: ProgressWrite) => api.put<Progress>(path, body),
        beacon: (body) => api.beacon(path, 'PUT', body),
        onSaved: (progress) => {
          queryClient.setQueryData(keys.progressUnit(unitId), progress);
          void queryClient.invalidateQueries({ queryKey: keys.progressWork(workId) });
          void queryClient.invalidateQueries({ queryKey: keys.continue });
          void queryClient.invalidateQueries({ queryKey: keys.shelfAll });
        },
        onConflict: setConflict,
      }),
    [path, queryClient, unitId, workId],
  );

  useEffect(() => {
    let alive = true;
    core
      .load()
      .then((progress) => alive && setInitial(progress))
      .catch(() => alive && setInitial(null));
    const refetch = () => void core.refetch().catch(() => {});
    const retry = () => void core.flush();
    const onVisibility = () => {
      if (document.visibilityState === 'hidden') core.flushBeacon();
      else {
        retry();
        refetch();
      }
    };
    window.addEventListener('online', retry);
    document.addEventListener('visibilitychange', onVisibility);
    window.addEventListener('focus', refetch);
    return () => {
      alive = false;
      document.removeEventListener('visibilitychange', onVisibility);
      window.removeEventListener('focus', refetch);
      window.removeEventListener('online', retry);
      void core.flush();
      core.dispose();
    };
  }, [core]);

  const save = useCallback(
    (locator: Locator, fraction: number, state?: 'partial' | 'read') => core.save(locator, fraction, state),
    [core],
  );
  const flush = useCallback(() => core.flush(), [core]);
  const adopt = useCallback((progress: Progress) => core.adopt(progress), [core]);
  const goThere = useCallback(() => core.goThere(), [core]);
  const stayHere = useCallback(() => core.stayHere(), [core]);
  return useMemo(
    () => ({ initial, conflict, save, flush, adopt, goThere, stayHere }),
    [initial, conflict, save, flush, adopt, goThere, stayHere],
  );
}

/** Stable ref to the latest value without re-running effects. */
export function useLatest<T>(value: T) {
  const ref = useRef(value);
  ref.current = value;
  return ref;
}
