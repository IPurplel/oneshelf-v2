import { useQuery, useQueryClient } from '@tanstack/react-query';
import { useEffect, useState } from 'react';
import { Link, useNavigate } from 'react-router';
import { api } from '../../api/client';
import { keys } from '../../api/keys';
import { useSession } from '../../api/session';
import type { ContinueItem, ContinueList, ShelfList } from '../../api/types';
import { BookTile } from '../../components/BookTile';
import { Button } from '../../components/Button';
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
import { Creator } from '../shelf/Creator';
import { Pending } from '../shelf/Pending';
import { HomeStage } from '../stage/HomeStage';
import { PicksStage } from '../stage/PicksStage';
import { StandingBook } from '../stage/StandingBook';
import { warmUnit } from '../work/prefetch';
import { ContinueSpot } from './ContinueSpot';
import { ContinueStage } from './ContinueStage';
import { chapterLabel, continueTarget, nextLabel } from './continueItem';
import { LatestFailures, LatestRow } from './LatestRow';
import { HOME_ROW, HOME_ROW_ITEM, SPOT_ITEM } from './rows';

/** How many of the shelf's most recent works the row shows. */
const RECENT_ROW = 12;
/** A desktop starts with this many sites' rows; the others open on a button, so the page has an end in sight. */
const SITE_ROWS = 5;

export default function HomeScreen() {
  const { t, formatNumber, formatPercent } = useT();
  const newUnits = useNewUnitsLookup();
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const profile = useSession().data?.profile;
  const cont = useQuery({
    queryKey: keys.continue,
    queryFn: ({ signal }) => api.get<ContinueList>('/api/progress/continue', { signal }),
  });
  const recent = useQuery({
    queryKey: keys.shelfRow(RECENT_ROW),
    queryFn: ({ signal }) =>
      api.get<ShelfList>('/api/shelf', { query: { sort: 'recent', limit: RECENT_ROW }, signal }),
  });

  const desktop = useMediaQuery(DESKTOP);
  const discover = useDiscoverSources();
  const [allSites, setAllSites] = useState(false);
  // one site over is not worth a button
  const rows =
    desktop && !allSites && discover.chosen.length > SITE_ROWS + 1
      ? discover.chosen.slice(0, SITE_ROWS)
      : discover.chosen;
  const items = cont.data?.items ?? [];
  const first = items[0];
  const firstTarget = first ? continueTarget(first) : null;
  useEffect(() => {
    if (firstTarget?.startsWith('/read/')) warmUnit(queryClient, firstTarget.replace('/read/', ''));
  }, [firstTarget, queryClient]);

  const shelf = recent.data?.items ?? [];
  const recentRow = useRowArrows<HTMLUListElement>();
  const continueRow = useRowArrows<HTMLUListElement>();
  const ready = discover.settled || discover.sources.isError;
  const sitesKey = discover.chosen.map((source) => source.id).join();

  /** where the reader is in a work: its chapter and how far, or the chapter that comes next */
  const place = (item: ContinueItem) => {
    // the next chapter's number is what the reader acts on: on a narrow tile it takes a second line
    if (item.state === 'read') return <span className="flex flex-wrap">{nextLabel(item, t)}</span>;
    const chapter = chapterLabel(item, t);
    // two facts, two elements: a long chapter name is cut and the percent goes to the next line, never cut with it
    return (
      <span className="flex flex-wrap gap-x-3">
        {chapter ? (
          <>
            <bdi className="max-w-full truncate">{chapter}</bdi>{' '}
          </>
        ) : null}
        {item.fraction !== null ? <bdi className="tabular-nums">{formatPercent(item.fraction)}</bdi> : null}
      </span>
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
        <div aria-hidden="true">
          <StandingBook
            cover={<Skeleton className="aspect-[2/3] w-full" />}
            action={<Skeleton className="h-11 w-full sm:w-40" />}
          >
            <Skeleton className="h-8 w-full max-w-64" />
            <Skeleton className="h-5 w-24" />
          </StandingBook>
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
      <div className="mx-auto flex w-full max-w-(--page-max) flex-col gap-7 px-4 py-5 md:px-5 lg:gap-12 lg:px-8 lg:py-8">
        {desktop ? (
          <h1 className="sr-only">
            <bdi>{profile?.name}</bdi>
          </h1>
        ) : null}

        {continued || rest.length > 0 || (desktop && cont.isPending) ? (
          <section aria-labelledby="home-continue" className="flex flex-col gap-2 lg:gap-4">
            <SectionHeader
              id="home-continue"
              title={t('home.continue.title')}
              arrows={<RowArrows {...continueRow.arrows} name={t('home.continue.title')} />}
            />
            {continued ??
              (cont.isPending ? (
                <Pending>
                  <div aria-hidden="true" className="flex gap-3 lg:gap-8">
                    {[0, 1, 2].map((i) => (
                      <Skeleton key={i} className={desktop ? 'h-44 w-72' : 'aspect-[2/3] w-28'} />
                    ))}
                  </div>
                </Pending>
              ) : (
                // on a desktop the reading line is the item's last thing: the scroller needs room for the ribbon under it
                <ul ref={continueRow.ref} className={`os-stagger ${HOME_ROW} ${desktop ? 'pb-3' : ''}`}>
                  {rest.map((item, index) => (
                    <li
                      key={item.work.id}
                      style={{ '--i': index } as React.CSSProperties}
                      className={desktop ? SPOT_ITEM : HOME_ROW_ITEM}
                    >
                      {desktop ? <ContinueSpot {...tileProps(item)} /> : <BookTile {...tileProps(item)} />}
                    </li>
                  ))}
                </ul>
              ))}
          </section>
        ) : null}

        {shelf.length > 0 ? (
          <section aria-labelledby="home-recent" className="flex flex-col gap-2 lg:gap-4">
            <SectionHeader
              id="home-recent"
              quiet
              title={t('home.recent.title')}
              arrows={<RowArrows {...recentRow.arrows} name={t('home.recent.title')} />}
              action={
                <Link to="/shelf" className="relative after:absolute after:inset-x-0 after:-inset-y-3">
                  {t('home.recent.open')}
                </Link>
              }
            />
            <ul ref={recentRow.ref} className={`os-stagger ${HOME_ROW}`}>
              {shelf.map((item, index) => (
                <li
                  key={item.work.id}
                  style={{ '--i': index } as React.CSSProperties}
                  className={HOME_ROW_ITEM}
                >
                  <BookTile
                    to={`/works/${item.work.id}`}
                    title={item.work.title}
                    coverId={item.work.cover_id}
                    newUnits={newUnits(item.work.id)}
                    caption={item.work.creator ? <Creator name={item.work.creator} /> : undefined}
                  />
                </li>
              ))}
            </ul>
          </section>
        ) : recent.isError ? (
          <ErrorState error={recent.error} onRetry={() => recent.refetch()} />
        ) : null}

        {rows.length > 0 ? (
          <div className="flex flex-wrap gap-7 empty:hidden lg:gap-12">
            {rows.map((source) => (
              <LatestRow key={source.id} source={source} />
            ))}
          </div>
        ) : null}
        {rows.length < discover.chosen.length ? (
          <Button className="self-start" onClick={() => setAllSites(true)}>
            {t('home.latest.more', { n: formatNumber(discover.chosen.length - rows.length) })}
          </Button>
        ) : null}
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
