import type { SourceInfo } from '../../api/types';
import { latestSources } from '../home/LatestRow';
import { useMeSettings, useSources } from '../search/hooks';

/** The sources a profile's Discover draws from: `discover_sources` (null = all) over the sources that can
 * show new releases, in the chosen order. Ids that are gone, off or broken are skipped. */
export function chosenSources(available: SourceInfo[], chosen: string[] | null | undefined): SourceInfo[] {
  if (!chosen) return available;
  return chosen.flatMap((id) => available.filter((s) => s.id === id));
}

/** Shares the sources and `me/settings` queries with the rest of the app (one cache entry each). */
export function useDiscoverSources() {
  const sources = useSources();
  const settings = useMeSettings();
  const available = latestSources(sources.data?.items ?? []);
  // A failed settings call falls back to "all sites", as before Discover existed; only loading waits.
  const settled = sources.isSuccess && !settings.isPending;
  return {
    sources,
    settings,
    available,
    chosen: settled ? chosenSources(available, settings.data?.discover_sources) : [],
    /** null = every site (the profile never chose) */
    chosenIds: settings.data?.discover_sources ?? null,
    settled,
  };
}
