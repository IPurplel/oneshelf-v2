import { useCallback, useState } from 'react';

const MAX = 8;
const key = (profileId: string) => `oneshelf.search.recent.${profileId}`;

export const addRecent = (list: string[], q: string): string[] =>
  [q, ...list.filter((x) => x !== q)].slice(0, MAX);

/** Storage may be blocked, full or hold anything: then there are simply no recent searches. */
export function readRecent(profileId: string): string[] {
  try {
    const value: unknown = JSON.parse(localStorage.getItem(key(profileId)) ?? '[]');
    return Array.isArray(value) ? value.filter((x) => typeof x === 'string').slice(0, MAX) : [];
  } catch {
    return [];
  }
}

export function writeRecent(profileId: string, list: string[]): void {
  try {
    localStorage.setItem(key(profileId), JSON.stringify(list));
  } catch {
    // not kept: the search itself is unaffected
  }
}

export function useRecentSearches(profileId: string | undefined) {
  const [state, setState] = useState<{ id?: string; list: string[] }>({ list: [] });
  if (profileId !== state.id) setState({ id: profileId, list: profileId ? readRecent(profileId) : [] });
  const update = useCallback(
    (change: (list: string[]) => string[]) => {
      if (!profileId) return;
      // read again: another tab may have searched meanwhile
      const list = change(readRecent(profileId));
      writeRecent(profileId, list);
      setState({ id: profileId, list });
    },
    [profileId],
  );
  return {
    recent: state.list,
    add: useCallback((q: string) => update((list) => addRecent(list, q)), [update]),
    remove: useCallback((q: string) => update((list) => list.filter((x) => x !== q)), [update]),
    clear: useCallback(() => update(() => []), [update]),
  };
}
