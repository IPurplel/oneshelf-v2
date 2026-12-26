import { useQueries, useQuery } from '@tanstack/react-query';
import { useEffect, useState } from 'react';
import { useSearchParams } from 'react-router';
import { keys } from '../../api/keys';
import { fetchLatest } from '../../api/multiSource';
import type { Listing, SourceInfo } from '../../api/types';
import { BookTile } from '../../components/BookTile';
import { Button } from '../../components/Button';
import { Chip } from '../../components/Chip';
import { COVER_GRID } from '../../components/coverGrid';
import { EmptyState } from '../../components/EmptyState';
import { ErrorState } from '../../components/ErrorState';
import { PageHeader } from '../../components/PageHeader';
import { RowArrows, useRowArrows } from '../../components/RowArrows';
import { Skeleton } from '../../components/Skeleton';
import { useT } from '../../i18n';
import { DESKTOP, useMediaQuery, WIDE } from '../../lib/useMediaQuery';
import { latestQuery, toResolveRequest } from '../home/LatestRow';
import { useResolve } from '../search/hooks';
import { Pending } from '../shelf/Pending';
import { BookStage } from '../stage/BookStage';
import { ListingStage } from '../stage/ListingStage';
import { mergePicks } from '../stage/picks';
import { ChooseSitesSheet } from './ChooseSitesSheet';
import { useDiscoverSources } from './hooks';

/** One source's E43 list, page after page. Pages share cache keys with the Home row (page 1). */
function Feed({ source, staged }: { source: SourceInfo; staged: Set<string> }) {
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
  const below = items.filter((item) => !staged.has(item.source_key));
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
      {below.length > 0 ? (
        <ul className={COVER_GRID}>
          {below.map((item) => (
            <li key={item.source_key} className="min-w-0">
              <BookTile
                onOpen={() => resolve.mutate(toResolveRequest(item))}
                title={item.title}
                coverId={item.cover_id}
              />
            </li>
          ))}
        </ul>
      ) : null}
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

/** How many of the open site's newest the stage holds; the grid below goes on from there. A desktop shows them all at
 * once (one large, the rest beside it), a phone or tablet one. */
const ON_STAGE = { wide: 6, desktop: 4, touch: 1 };

export default function DiscoverScreen() {
  const { t } = useT();
  const [params, setParams] = useSearchParams();
  const [choosing, setChoosing] = useState(false);
  const { sources, settings, available, chosen, chosenIds, settled } = useDiscoverSources();

  const wanted = params.get('source');
  const active = chosen.find((s) => s.id === wanted) ?? chosen[0];

  // the row runs sideways on a phone: the open site is in view, also when a "See all" link opened it
  const desktop = useMediaQuery(DESKTOP);
  const wide = useMediaQuery(WIDE);
  // the grid's first page: the same request
  const latest = useQuery({ ...latestQuery(active?.id ?? ''), enabled: settled && active !== undefined });
  const onStage = mergePicks(
    [],
    [latest.data?.items],
    true,
    desktop ? (wide ? ON_STAGE.wide : ON_STAGE.desktop) : ON_STAGE.touch,
  );
  const staged = new Set(onStage.map((item) => item.source_key));
  const { ref: chips, arrows } = useRowArrows<HTMLDivElement>();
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
        className="-mx-4 flex snap-x scroll-px-4 gap-2 overflow-x-auto px-4 py-1 [scrollbar-width:none] [&>*]:snap-start sm:mx-0 sm:flex-wrap sm:overflow-visible sm:px-0 lg:flex-nowrap lg:overflow-x-auto lg:[scrollbar-width:none]"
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
    return <Feed key={active.id} source={active} staged={staged} />;
  };

  const head = (
    <PageHeader
      title={t('discover.title')}
      account
      actions={
        settled && available.length > 0 ? (
          <Button variant="quiet" size="sm" onClick={() => setChoosing(true)}>
            {t('discover.choose')}
          </Button>
        ) : null
      }
    />
  );
  const open = settled && active ? active : null;
  const top = (
    <div className="flex flex-col gap-3">
      {head}
      <div className="flex items-center gap-4">
        {sites}
        {desktop ? <RowArrows {...arrows} name={t('discover.sites.label')} /> : null}
      </div>
    </div>
  );
  const heading = open ? t('stage.discover', { source: open.name }) : '';

  return (
    <>
      {open ? (
        desktop ? (
          <BookStage
            heading={heading}
            items={onStage}
            pending={latest.isPending}
            sourceName={() => open.name}
            top={top}
          />
        ) : (
          <ListingStage
            top={top}
            heading={heading}
            item={onStage[0]}
            pending={latest.isPending}
            sourceName={() => open.name}
            compact
          />
        )
      ) : null}
      <div className="mx-auto flex w-full max-w-(--page-max) flex-col gap-5 px-4 py-5 md:px-5 lg:gap-8 lg:px-8 lg:py-8">
        {open ? null : head}
        {body()}
        <ChooseSitesSheet
          open={choosing}
          onClose={() => setChoosing(false)}
          available={available}
          chosenIds={chosenIds}
        />
      </div>
    </>
  );
}
