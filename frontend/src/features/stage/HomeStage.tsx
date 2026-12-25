import { useQueries } from '@tanstack/react-query';
import { useState } from 'react';
import type { Listing, SourceInfo } from '../../api/types';
import { useT } from '../../i18n';
import { latestQuery } from '../home/LatestRow';
import { BookStage } from './BookStage';
import { mergePicks } from './picks';

/** The stage on Home: new works from the sites of the profile's Discover, the same lists the rows below show (one request
 * each). `ready` = the sites are known. */
export function HomeStage({ sources, ready }: { sources: SourceInfo[]; ready: boolean }) {
  const { t } = useT();
  const [picks, setPicks] = useState<Listing[]>([]);
  const results = useQueries({ queries: sources.map((s) => latestQuery(s.id)) });
  const settled = ready && results.every((r) => !r.isPending);
  const next = mergePicks(
    picks,
    results.map((r) => r.data?.items),
    settled,
  );
  if (next.length > picks.length) setPicks(next); // adjusting state while rendering: the longer list shows at once
  return (
    <BookStage
      heading={t('stage.home')}
      items={next}
      pending={!settled}
      sourceName={(id) => sources.find((s) => s.id === id)?.name ?? ''}
    />
  );
}
