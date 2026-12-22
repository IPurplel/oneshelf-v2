import { useQueries } from '@tanstack/react-query';
import { useState } from 'react';
import { useSearchParams } from 'react-router';
import { api } from '../../api/client';
import { keys } from '../../api/keys';
import type { Listing, SearchPage, SourceInfo } from '../../api/types';
import { Button } from '../../components/Button';
import { Chip } from '../../components/Chip';
import { EmptyState } from '../../components/EmptyState';
import { ErrorState } from '../../components/ErrorState';
import { Skeleton } from '../../components/Skeleton';
import { useT } from '../../i18n';
import { toResolveRequest } from '../home/LatestRow';
import { useResolve } from '../search/hooks';
import { Pending } from '../shelf/Pending';
import { WorkTile } from '../shelf/WorkTile';
import { ChooseSitesSheet } from './ChooseSitesSheet';
import { useDiscoverSources } from './hooks';

const GRID =
  'm-0 grid list-none grid-cols-[repeat(auto-fill,minmax(104px,1fr))] gap-3 p-0 lg:grid-cols-[repeat(auto-fill,minmax(152px,1fr))] lg:gap-4';

/** One source's E43 list, page after page. Pages share cache keys with the Home row (page 1). */
function Feed({ source }: { source: SourceInfo }) {
  const { t } = useT();
  const resolve = useResolve();
  const [pages, setPages] = useState(1);
  const results = useQueries({
    queries: Array.from({ length: pages }, (_, i) => ({
      queryKey: keys.sources.latest(source.id, i + 1),
      queryFn: ({ signal }: { signal: AbortSignal }) =>
        api.get<SearchPage>(`/api/sources/${source.id}/latest`, { query: { page: i + 1 }, signal }),
    })),
  });

  const seen = new Set<string>();
  const items: Listing[] = [];
  for (const r of results) {
    for (const item of r.data?.items ?? []) {
      if (!seen.has(item.source_key)) {
        seen.add(item.source_key);
        items.push(item);
      }
    }
  }
  const last = results[results.length - 1];
  const failed = results.find((r) => r.isError);

  if (results[0]?.isPending) {
    return (
      <Pending>
        <div aria-hidden="true" className={GRID}>
          {Array.from({ length: 12 }, (_, i) => (
            // biome-ignore lint/suspicious/noArrayIndexKey: static skeleton blocks
            <Skeleton key={i} className="aspect-[2/3] w-full" />
          ))}
        </div>
      </Pending>
    );
  }
  if (failed && items.length === 0) {
    return (
      <ErrorState error={failed.error} vars={{ source: source.name }} onRetry={() => failed.refetch()} />
    );
  }
  if (items.length === 0 && last?.isSuccess) return <EmptyState title={t('discover.empty')} />;

  return (
    <>
      <ul className={GRID}>
        {items.map((item) => (
          <li key={item.source_key} className="min-w-0">
            <WorkTile
              onOpen={() => resolve.mutate(toResolveRequest(item))}
              title={item.title}
              coverId={item.cover_id}
            />
          </li>
        ))}
      </ul>
      {resolve.isError ? <ErrorState error={resolve.error} vars={{ source: source.name }} /> : null}
      {failed ? (
        <ErrorState error={failed.error} vars={{ source: source.name }} onRetry={() => failed.refetch()} />
      ) : last?.isSuccess && last.data.next_page !== null ? (
        <Button className="self-start" onClick={() => setPages((n) => n + 1)}>
          {t('discover.loadMore')}
        </Button>
      ) : last?.isFetching ? (
        <Button className="self-start" loading>
          {t('discover.loadMore')}
        </Button>
      ) : null}
    </>
  );
}

export default function DiscoverScreen() {
  const { t } = useT();
  const [params, setParams] = useSearchParams();
  const [choosing, setChoosing] = useState(false);
  const { sources, settings, available, chosen, chosenIds, settled } = useDiscoverSources();

  const wanted = params.get('source');
  const active = chosen.find((s) => s.id === wanted) ?? chosen[0];

  const body = () => {
    if (sources.isError) return <ErrorState error={sources.error} onRetry={() => sources.refetch()} />;
    if (settings.isError && !sources.isPending && !settled) {
      return <ErrorState error={settings.error} onRetry={() => settings.refetch()} />;
    }
    if (!settled) return null;
    if (available.length === 0) return <EmptyState title={t('discover.noSites')} />;
    if (!active) {
      return (
        <EmptyState
          title={t('discover.noneChosen')}
          action={<Button onClick={() => setChoosing(true)}>{t('discover.choose')}</Button>}
        />
      );
    }
    return (
      <>
        <fieldset className="m-0 flex flex-wrap gap-2 border-0 p-0">
          <legend className="sr-only">{t('discover.sites.label')}</legend>
          {chosen.map((source) => (
            <Chip
              key={source.id}
              label={source.name}
              selected={source.id === active.id}
              onToggle={() => setParams({ source: source.id }, { replace: true })}
            />
          ))}
        </fieldset>
        <Feed key={active.id} source={active} />
      </>
    );
  };

  return (
    <div className="mx-auto flex w-full max-w-(--page-max) flex-col gap-5 px-4 py-6 md:px-5 lg:px-8 lg:py-7">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h1 className="text-title-2 font-semibold">{t('discover.title')}</h1>
        {settled && available.length > 0 ? (
          <Button variant="secondary" onClick={() => setChoosing(true)}>
            {t('discover.choose')}
          </Button>
        ) : null}
      </div>
      {body()}
      <ChooseSitesSheet
        open={choosing}
        onClose={() => setChoosing(false)}
        available={available}
        chosenIds={chosenIds}
      />
    </div>
  );
}
