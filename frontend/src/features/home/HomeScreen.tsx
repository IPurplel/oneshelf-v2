import { useQuery, useQueryClient } from '@tanstack/react-query';
import { useEffect } from 'react';
import { Link, useNavigate } from 'react-router';
import { api } from '../../api/client';
import { keys } from '../../api/keys';
import { useSession } from '../../api/session';
import type { ContinueItem, ContinueList, ShelfList } from '../../api/types';
import { BookTile } from '../../components/BookTile';
import { Button } from '../../components/Button';
import { COVER_ROW, COVER_ROW_ITEM } from '../../components/coverGrid';
import { EmptyState } from '../../components/EmptyState';
import { ErrorState } from '../../components/ErrorState';
import { PageHeader } from '../../components/PageHeader';
import { RowArrows, useRowArrows } from '../../components/RowArrows';
import { SectionHeader } from '../../components/SectionHeader';
import { Skeleton } from '../../components/Skeleton';
import { Stage } from '../../components/Stage';
import { useT } from '../../i18n';
import { DESKTOP, useMediaQuery } from '../../lib/useMediaQuery';
import { useDiscoverSources } from '../discover/hooks';
import { useNewUnitsLookup } from '../follows/NewBadge';
import { Pending } from '../shelf/Pending';
import { HomeStage } from '../stage/HomeStage';
import { PicksStage } from '../stage/PicksStage';
import { warmUnit } from '../work/prefetch';
import { ContinueSpot } from './ContinueSpot';
import { ContinueStage } from './ContinueStage';
import { chapterLabel, continueTarget, nextLabel } from './continueItem';
import { LatestFailures, LatestRow } from './LatestRow';

/** How many of the shelf's most recent works the row shows. */
const RECENT_ROW = 12;

export default function HomeScreen() {
  const { t, formatPercent } = useT();
  const newUnits = useNewUnitsLookup();
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const profile = useSession().data?.profile;
  const cont = useQuery({
    queryKey: keys.continue,
    queryFn: ({ signal }) => api.get<ContinueList>('/api/progress/continue', { signal }),
  });
  const recent = useQuery({
    queryKey: keys.shelf('all', '', 'recent'),
    queryFn: ({ signal }) =>
      api.get<ShelfList>('/api/shelf', { query: { view: 'all', sort: 'recent' }, signal }),
  });

  const desktop = useMediaQuery(DESKTOP);
  const discover = useDiscoverSources();
  const items = cont.data?.items ?? [];
  const first = items[0];
  const firstTarget = first ? continueTarget(first) : null;
  useEffect(() => {
    if (firstTarget?.startsWith('/read/')) warmUnit(queryClient, firstTarget.replace('/read/', ''));
  }, [firstTarget, queryClient]);

  const shelf = (recent.data?.items ?? []).slice(0, RECENT_ROW);
  const recentRow = useRowArrows<HTMLUListElement>();
  const continueRow = useRowArrows<HTMLUListElement>();
  const ready = discover.settled || discover.sources.isError;
  const sitesKey = discover.chosen.map((source) => source.id).join();

  /** where the reader is in a work: its chapter and how far, or the chapter that comes next */
  const place = (item: ContinueItem) => {
    if (item.state === 'read') return nextLabel(item, t);
    const chapter = chapterLabel(item, t);
    return (
      <>
        <bdi>{chapter}</bdi>
        {chapter && item.fraction !== null ? ' · ' : null}
        {item.fraction !== null ? <bdi>{formatPercent(item.fraction)}</bdi> : null}
      </>
    );
  };
  const tileProps = (item: ContinueItem) => ({
    to: continueTarget(item),
    title: item.work.title,
    coverId: item.work.cover_id,
    newUnits: newUnits(item.work.id),
    fraction: item.state === 'read' ? null : item.fraction,
    progressLabel: t('home.continue.percent', { percent: formatPercent(item.fraction ?? 0) }),
    caption: place(item),
  });

  // on a phone or tablet the name is the first line of the stage, and of the page when there is no stage
  const name = <PageHeader title={<bdi>{profile?.name}</bdi>} account />;
  const plainName = <div className="mx-auto w-full max-w-(--page-max) px-4 pt-4 md:px-5">{name}</div>;
  const stage = desktop ? (
    <HomeStage key={sitesKey} sources={discover.chosen} ready={ready} />
  ) : cont.isPending ? (
    <Stage tint={null} className="pt-4">
      {name}
      <Pending>
        <div aria-hidden="true" className="flex justify-center pt-4 sm:justify-start">
          <Skeleton className="aspect-[2/3] w-44 rounded-b-none sm:w-56" />
        </div>
      </Pending>
    </Stage>
  ) : first ? (
    <ContinueStage key={first.work.id} item={first} top={name} newUnits={newUnits(first.work.id)} />
  ) : cont.isError ? (
    plainName
  ) : (
    <PicksStage key={sitesKey} sources={discover.chosen} ready={ready} top={name} fallback={plainName} />
  );

  /** on a phone or tablet the first item is on the stage; the row holds the others */
  const rest = desktop ? items : items.slice(1);
  const continued = cont.isError ? (
    <ErrorState error={cont.error} onRetry={() => cont.refetch()} />
  ) : cont.isSuccess && items.length === 0 ? (
    <EmptyState
      title={t('home.continue.empty')}
      action={<Button onClick={() => navigate('/search')}>{t('home.continue.empty.action')}</Button>}
    />
  ) : null;

  return (
    <>
      {stage}
      <div className="mx-auto flex w-full max-w-(--page-max) flex-col gap-7 px-4 py-5 md:px-5 lg:gap-7 lg:px-8 lg:py-5">
        {desktop ? (
          <h1 className="sr-only">
            <bdi>{profile?.name}</bdi>
          </h1>
        ) : null}

        {continued || rest.length > 0 || (desktop && cont.isPending) ? (
          <section aria-labelledby="home-continue" className="flex flex-col gap-2">
            <SectionHeader
              id="home-continue"
              title={t('home.continue.title')}
              arrows={<RowArrows {...continueRow.arrows} name={t('home.continue.title')} />}
            />
            {continued ??
              (cont.isPending ? (
                <Pending>
                  <div aria-hidden="true" className="flex gap-5">
                    {[0, 1, 2].map((i) => (
                      <Skeleton key={i} className="h-33 w-72" />
                    ))}
                  </div>
                </Pending>
              ) : (
                <ul ref={continueRow.ref} className={`os-stagger ${COVER_ROW}`}>
                  {rest.map((item, index) => (
                    <li
                      key={item.work.id}
                      style={{ '--i': index } as React.CSSProperties}
                      className={desktop ? 'w-72 shrink-0 snap-start' : COVER_ROW_ITEM}
                    >
                      {desktop ? <ContinueSpot {...tileProps(item)} /> : <BookTile {...tileProps(item)} />}
                    </li>
                  ))}
                </ul>
              ))}
          </section>
        ) : null}

        {shelf.length > 0 ? (
          <section aria-labelledby="home-recent" className="flex flex-col gap-2">
            <SectionHeader
              id="home-recent"
              title={t('home.recent.title')}
              arrows={<RowArrows {...recentRow.arrows} name={t('home.recent.title')} />}
              action={
                <Link to="/shelf" className="relative after:absolute after:inset-x-0 after:-inset-y-3">
                  {t('home.recent.open')}
                </Link>
              }
            />
            <ul ref={recentRow.ref} className={`os-stagger ${COVER_ROW}`}>
              {shelf.map((item, index) => (
                <li
                  key={item.work.id}
                  style={{ '--i': index } as React.CSSProperties}
                  className={COVER_ROW_ITEM}
                >
                  <BookTile
                    to={`/works/${item.work.id}`}
                    title={item.work.title}
                    coverId={item.work.cover_id}
                    newUnits={newUnits(item.work.id)}
                    caption={item.work.creator ? <bdi>{item.work.creator}</bdi> : undefined}
                  />
                </li>
              ))}
            </ul>
          </section>
        ) : recent.isError ? (
          <ErrorState error={recent.error} onRetry={() => recent.refetch()} />
        ) : null}

        {discover.chosen.map((source) => (
          <LatestRow key={source.id} source={source} />
        ))}
        <LatestFailures sources={discover.chosen} />

        <Link
          to="/discover"
          className="relative w-fit text-small after:absolute after:inset-x-0 after:-inset-y-3"
        >
          {t('discover.more')}
        </Link>
      </div>
    </>
  );
}
