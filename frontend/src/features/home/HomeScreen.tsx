import { useQuery, useQueryClient } from '@tanstack/react-query';
import { useEffect, useRef, useState } from 'react';
import { Link, useNavigate } from 'react-router';
import { api } from '../../api/client';
import { keys } from '../../api/keys';
import { useSession } from '../../api/session';
import type { ContinueItem, ContinueList, ShelfList } from '../../api/types';
import { Button } from '../../components/Button';
import { COVER_GRID_COLUMNS } from '../../components/coverGrid';
import { EmptyState } from '../../components/EmptyState';
import { ErrorState } from '../../components/ErrorState';
import { RowArrows, useRowArrows } from '../../components/RowArrows';
import { Skeleton } from '../../components/Skeleton';
import { useT } from '../../i18n';
import { useFullRows } from '../../lib/useFullRows';
import { DESKTOP, useMediaQuery } from '../../lib/useMediaQuery';
import { useDiscoverSources } from '../discover/hooks';
import { useNewUnitsLookup } from '../follows/NewBadge';
import { Pending } from '../shelf/Pending';
import { HomeStage } from '../stage/HomeStage';
import { warmUnit } from '../work/prefetch';
import { ContinueCard } from './ContinueCard';
import { HomeTile } from './HomeTile';
import { LatestFailures, LatestRow, ROW_CLASS, ROW_TILE } from './LatestRow';
import { LeadItem, nextLabel } from './LeadItem';
import { SectionHeader } from './SectionHeader';

const GRID = `sm:grid sm:gap-4 ${COVER_GRID_COLUMNS}`;
/** A preview of the shelf: two whole rows on a tablet's grid, this many in the sideways row of a phone or a desktop. */
const RECENT_ROWS = 2;
const RECENT_ROW = 12;
const ROW = `os-stagger m-0 flex list-none snap-x snap-mandatory gap-3 overflow-x-auto p-0 pb-2 sm:overflow-visible ${GRID}`;
/** In the Continue grid the list's items are the grid's own cells, beside the lead. */
const CONTINUE_ROW =
  'os-stagger m-0 flex list-none snap-x snap-mandatory gap-3 overflow-x-auto p-0 pb-2 sm:contents';

/** The unit a Continue card opens: the saved one, or the next one once it is read. */
const target = (item: ContinueItem): string | null =>
  item.state === 'read' ? (item.next_unit_id ? `/read/${item.next_unit_id}` : null) : `/read/${item.unit.id}`;

export default function HomeScreen() {
  const { t, tn, formatPercent } = useT();
  const [opening, setOpening] = useState<string | null>(null);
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
  const first = cont.data?.items[0];
  const firstTarget = first ? target(first) : null;
  useEffect(() => {
    if (firstTarget) warmUnit(queryClient, firstTarget.replace('/read/', ''));
  }, [firstTarget, queryClient]);

  const items = cont.data?.items ?? [];
  const recentRef = useRef<HTMLUListElement>(null);
  const fullRows = useFullRows(recentRef, RECENT_ROWS, recent.isSuccess && !desktop);
  const shelf = (recent.data?.items ?? []).slice(0, (desktop ? null : fullRows) ?? RECENT_ROW);
  const recentRow = useRowArrows<HTMLUListElement>(desktop && shelf.length > 0);
  const continueRow = useRowArrows<HTMLUListElement>(desktop && items.length > 0);

  /** where the reader is in a work: its chapter and how far, or the chapter that comes next */
  const place = (item: ContinueItem) => {
    if (item.state === 'read') return nextLabel(item, t);
    const chapter = item.unit.number
      ? t('home.continue.chapter', { chapter: item.unit.number })
      : item.unit.title && item.unit.title !== item.work.title
        ? item.unit.title
        : '';
    return (
      <>
        <bdi>{chapter}</bdi>
        {chapter && item.fraction !== null ? ' · ' : null}
        {item.fraction !== null ? <bdi>{formatPercent(item.fraction)}</bdi> : null}
      </>
    );
  };

  const page = (
    <div className="mx-auto flex w-full max-w-(--page-max) flex-col gap-7 px-4 py-6 md:px-5 lg:gap-8 lg:px-8 lg:py-7">
      <h1 className="text-title-2 font-semibold lg:sr-only">
        <bdi>{profile?.name}</bdi>
      </h1>

      <section aria-labelledby="home-continue" className="flex flex-col gap-3">
        <SectionHeader
          id="home-continue"
          title={t('home.continue.title')}
          {...(cont.isSuccess && items.length > 0 ? { count: items.length } : {})}
          arrows={<RowArrows {...continueRow.arrows} name={t('home.continue.title')} />}
        />
        {cont.isPending ? (
          <Pending>
            <div aria-hidden="true" className="flex gap-3">
              {[0, 1, 2].map((i) => (
                <Skeleton key={i} className="aspect-[2/3] w-30 sm:w-auto" />
              ))}
            </div>
          </Pending>
        ) : cont.isError ? (
          <ErrorState error={cont.error} onRetry={() => cont.refetch()} />
        ) : items.length === 0 ? (
          <EmptyState
            title={t('home.continue.empty')}
            action={<Button onClick={() => navigate('/search')}>{t('home.continue.empty.action')}</Button>}
          />
        ) : desktop ? (
          <ul ref={continueRow.ref} className={ROW_CLASS}>
            {items.map((item, index) => (
              <li
                key={item.work.id}
                style={{ '--i': index } as React.CSSProperties}
                className="w-88 shrink-0 snap-start"
              >
                <ContinueCard
                  to={target(item) ?? `/works/${item.work.id}`}
                  armed={opening === `cont:${item.work.id}`}
                  onArm={() => setOpening(`cont:${item.work.id}`)}
                  title={item.work.title}
                  coverId={item.work.cover_id}
                  caption={place(item)}
                  fraction={item.state === 'read' ? null : item.fraction}
                  progressLabel={t('home.continue.percent', { percent: formatPercent(item.fraction ?? 0) })}
                  newUnits={newUnits(item.work.id)}
                  newLabel={tn('follows.badge.new', newUnits(item.work.id))}
                />
              </li>
            ))}
          </ul>
        ) : (
          <div className={`flex flex-col gap-3 ${GRID}`}>
            {first ? (
              <LeadItem
                item={first}
                to={target(first) ?? `/works/${first.work.id}`}
                armed={opening === `lead:${first.work.id}`}
                onArm={() => setOpening(`lead:${first.work.id}`)}
              />
            ) : null}
            {items.length > 1 ? (
              <ul className={CONTINUE_ROW}>
                {items.slice(1).map((item, index) => {
                  const to = target(item) ?? `/works/${item.work.id}`;
                  return (
                    <li
                      key={item.work.id}
                      style={{ '--i': index } as React.CSSProperties}
                      className="w-30 shrink-0 snap-start sm:w-auto"
                    >
                      <HomeTile
                        to={to}
                        armed={opening === `cont:${item.work.id}`}
                        onArm={() => setOpening(`cont:${item.work.id}`)}
                        title={item.work.title}
                        coverId={item.work.cover_id}
                        ribbon={item.state === 'partial'}
                        newUnits={newUnits(item.work.id)}
                        newLabel={tn('follows.badge.new', newUnits(item.work.id))}
                        fraction={item.state === 'read' ? null : item.fraction}
                        progressLabel={t('home.continue.percent', {
                          percent: formatPercent(item.fraction ?? 0),
                        })}
                        caption={place(item)}
                      />
                    </li>
                  );
                })}
              </ul>
            ) : null}
          </div>
        )}
      </section>

      {shelf.length > 0 ? (
        <section aria-labelledby="home-recent" className="flex flex-col gap-3">
          <SectionHeader
            id="home-recent"
            title={t('home.recent.title')}
            count={shelf.length}
            arrows={<RowArrows {...recentRow.arrows} name={t('home.recent.title')} />}
            action={
              <Link to="/shelf" className="relative after:absolute after:inset-x-0 after:-inset-y-3">
                {t('home.recent.open')}
              </Link>
            }
          />
          <ul ref={desktop ? recentRow.ref : recentRef} className={desktop ? ROW_CLASS : ROW}>
            {shelf.map((item, index) => (
              <li
                key={item.work.id}
                style={{ '--i': index } as React.CSSProperties}
                className={desktop ? ROW_TILE : 'w-30 shrink-0 snap-start sm:w-auto'}
              >
                <HomeTile
                  to={`/works/${item.work.id}`}
                  armed={opening === `recent:${item.work.id}`}
                  onArm={() => setOpening(`recent:${item.work.id}`)}
                  title={item.work.title}
                  coverId={item.work.cover_id}
                  newUnits={newUnits(item.work.id)}
                  newLabel={tn('follows.badge.new', newUnits(item.work.id))}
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
        className="relative after:absolute after:inset-x-0 after:-inset-y-3 w-fit text-small"
      >
        {t('discover.more')}
      </Link>
    </div>
  );
  return desktop ? (
    <>
      <HomeStage
        key={discover.chosen.map((source) => source.id).join()}
        sources={discover.chosen}
        ready={discover.settled || discover.sources.isError}
      />
      {page}
    </>
  ) : (
    page
  );
}
