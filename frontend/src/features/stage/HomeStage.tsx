import { useQueries } from '@tanstack/react-query';
import { useMemo, useState } from 'react';
import type { Listing, SourceInfo } from '../../api/types';
import { useT } from '../../i18n';
import { latestQuery } from '../home/LatestRow';
import { BookStage } from './BookStage';
import { type CoverQuality, useCoverQuality } from './coverQuality';
import { mergePicks, STAGE_LIMIT, suitsHome } from './picks';

/** The stage on Home: new works from the sites of the profile's Discover, the same lists the rows below show (one request
 * each). A cover that holds up at this size goes first. `ready` = the sites are known. */
export function HomeStage({ sources, ready }: { sources: SourceInfo[]; ready: boolean }) {
  const { t } = useT();
  const [picks, setPicks] = useState<Listing[]>([]);
  const results = useQueries({ queries: sources.map((s) => latestQuery(s.id)) });
  const lists = results.map((r) => r.data?.items.filter(suitsHome));
  // only as many covers per site as the stage could need, one to spare
  const each = Math.max(2, Math.ceil(STAGE_LIMIT / Math.max(1, sources.length)) + 1);
  const covered = lists.map((list) => list?.filter((item) => item.cover_id).slice(0, each));
  const key = covered.flatMap((list) => (list ?? []).map((item) => item.cover_id)).join(' ');
  const ids = useMemo(() => (key ? key.split(' ') : []), [key]);
  const quality = useCoverQuality(ids);
  const settled = ready && results.every((r) => !r.isPending) && ids.every((id) => quality[id]);
  const of = (...wanted: CoverQuality[]) =>
    covered.map((list) =>
      list?.filter((item) => wanted.includes(quality[item.cover_id as string] as CoverQuality)),
    );

  let next = mergePicks(picks, of('good'), false);
  if (settled) next = mergePicks(next, of('good', 'small'), true);
  if (settled && next.length === 0) next = mergePicks(next, lists, true);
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
