import { useQueries, useQuery } from '@tanstack/react-query';
import { type ReactNode, useEffect, useState } from 'react';
import { useSearchParams } from 'react-router';
import { keys } from '../../api/keys';
import { fetchLatest } from '../../api/multiSource';
import type { Listing, SourceInfo } from '../../api/types';
import { Button } from '../../components/Button';
import { Chip } from '../../components/Chip';
import { COVER_GRID } from '../../components/coverGrid';
import { EmptyState } from '../../components/EmptyState';
import { ErrorState } from '../../components/ErrorState';
import { RowArrows, useRowArrows } from '../../components/RowArrows';
import { Skeleton } from '../../components/Skeleton';
import { useT } from '../../i18n';
import { DESKTOP, useMediaQuery } from '../../lib/useMediaQuery';
import { latestQuery, toResolveRequest } from '../home/LatestRow';
import { useResolve } from '../search/hooks';
import { Pending } from '../shelf/Pending';
import { WorkTile } from '../shelf/WorkTile';
import { BookStage } from '../stage/BookStage';
import { mergePicks } from '../stage/picks';
import { ChooseSitesSheet } from './ChooseSitesSheet';
import { useDiscoverSources } from './hooks';

/** One source's E43 list, page after page. Pages share cache keys with the Home row (page 1). */
function Feed({ source }: { source: SourceInfo }) {
  const { t } = useT();
  const resolve = useResolve();
  const [pages, setPages] = useState(1);
  const results = useQueries({
    queries: Array.from({ length: pages }, (_, i) => ({
      queryKey: keys.sources.latest(source.id, i + 1),
      queryFn: ({ signal }: { signal: AbortSignal }) => fetchLatest(source.id, i + 1, signal),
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
        <div aria-hidden="true" className={COVER_GRID}>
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
      <ul className={COVER_GRID}>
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

/** The open site's newest works on the stage, under the page's title and sites (the grid's first page, same request). */
function SiteStage({ source, top }: { source: SourceInfo; top: ReactNode }) {
  const { t } = useT();
  const latest = useQuery(latestQuery(source.id));
  return (
    <BookStage
      heading={t('stage.discover', { source: source.name })}
      items={mergePicks([], [latest.data?.items], true)}
      pending={latest.isPending}
      sourceName={() => source.name}
      top={top}
    />
  );
}

export default function DiscoverScreen() {
  const { t } = useT();
  const [params, setParams] = useSearchParams();
  const [choosing, setChoosing] = useState(false);
  const { sources, settings, available, chosen, chosenIds, settled } = useDiscoverSources();

  const wanted = params.get('source');
  const active = chosen.find((s) => s.id === wanted) ?? chosen[0];

  // the row runs sideways on a phone: the open site is in view, also when a "See all" link opened it
  const desktop = useMediaQuery(DESKTOP);
  const { ref: chips, arrows } = useRowArrows<HTMLDivElement>(active !== undefined);
  const activeId = active?.id;
  useEffect(() => {
    if (activeId)
      chips.current
        ?.querySelector('[aria-pressed="true"]')
        ?.scrollIntoView?.({ block: 'nearest', inline: 'nearest' });
  }, [activeId, chips]);

  const sites = (
    <fieldset className="m-0 min-w-0 flex-1 border-0 p-0">
      <legend className="sr-only">{t('discover.sites.label')}</legend>
      <div
        ref={chips}
        className="-mx-4 flex scroll-px-4 gap-2 overflow-x-auto px-4 py-1 sm:mx-0 sm:flex-wrap sm:overflow-visible sm:px-0 lg:flex-nowrap lg:overflow-x-auto lg:[scrollbar-width:none]"
      >
        {chosen.map((source) => (
          <Chip
            key={source.id}
            label={source.name}
            selected={source.id === active?.id}
            className="shrink-0 whitespace-nowrap"
            onToggle={() => setParams({ source: source.id }, { replace: true })}
          />
        ))}
      </div>
    </fieldset>
  );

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
        {desktop ? null : sites}
        <Feed key={active.id} source={active} />
      </>
    );
  };

  const head = (
    <div className="flex flex-wrap items-center justify-between gap-3">
      <h1 className="text-title-2 font-semibold">{t('discover.title')}</h1>
      {settled && available.length > 0 ? (
        <Button variant="secondary" onClick={() => setChoosing(true)}>
          {t('discover.choose')}
        </Button>
      ) : null}
    </div>
  );
  const staged = desktop && settled && active;

  const page = (
    <div className="mx-auto flex w-full max-w-(--page-max) flex-col gap-5 px-4 py-6 md:px-5 lg:px-8 lg:py-7">
      {staged ? null : head}
      {body()}
      <ChooseSitesSheet
        open={choosing}
        onClose={() => setChoosing(false)}
        available={available}
        chosenIds={chosenIds}
      />
    </div>
  );
  return staged ? (
    <>
      <SiteStage
        key={active.id}
        source={active}
        top={
          <div className="flex flex-col gap-3">
            {head}
            <div className="flex items-center gap-4">
              {sites}
              <RowArrows {...arrows} name={t('discover.sites.label')} />
            </div>
          </div>
        }
      />
      {page}
    </>
  ) : (
    page
  );
}
