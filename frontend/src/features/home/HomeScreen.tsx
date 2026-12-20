import { useQuery, useQueryClient } from '@tanstack/react-query';
import { useEffect } from 'react';
import { Link, useNavigate } from 'react-router';
import { api } from '../../api/client';
import { keys } from '../../api/keys';
import { useSession } from '../../api/session';
import type { ContinueItem, ContinueList, ShelfList } from '../../api/types';
import { Button } from '../../components/Button';
import { EmptyState } from '../../components/EmptyState';
import { ErrorState } from '../../components/ErrorState';
import { Skeleton } from '../../components/Skeleton';
import { useT } from '../../i18n';
import { useDiscoverSources } from '../discover/hooks';
import { useNewUnitsLookup } from '../follows/NewBadge';
import { Pending } from '../shelf/Pending';
import { WorkTile } from '../shelf/WorkTile';
import { warmUnit } from '../work/prefetch';
import { LatestRow } from './LatestRow';

/** The unit a Continue card opens: the saved one, or the next one once it is read. */
const target = (item: ContinueItem): string | null =>
  item.state === 'read' ? (item.next_unit_id ? `/read/${item.next_unit_id}` : null) : `/read/${item.unit.id}`;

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

  const discover = useDiscoverSources();
  const first = cont.data?.items[0];
  const firstTarget = first ? target(first) : null;
  useEffect(() => {
    if (firstTarget) warmUnit(queryClient, firstTarget.replace('/read/', ''));
  }, [firstTarget, queryClient]);

  const items = cont.data?.items ?? [];
  const shelf = (recent.data?.items ?? []).slice(0, 12);

  return (
    <div className="mx-auto flex w-full max-w-300 flex-col gap-7 px-4 py-6 md:px-5 lg:gap-8 lg:px-6 lg:py-7">
      <h1 className="text-title-2 font-semibold">
        <bdi>{profile?.name}</bdi>
      </h1>

      <section aria-labelledby="home-continue" className="flex flex-col gap-3">
        <h2 id="home-continue" className="text-title-3 font-semibold">
          {t('home.continue.title')}
        </h2>
        {cont.isPending ? (
          <Pending>
            <div aria-hidden="true" className="flex gap-3">
              {[0, 1, 2].map((i) => (
                <Skeleton key={i} className="aspect-[2/3] w-30" />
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
        ) : (
          <ul className="m-0 flex list-none snap-x snap-mandatory gap-3 overflow-x-auto p-0 pb-2 lg:grid lg:grid-cols-[repeat(auto-fill,minmax(152px,1fr))] lg:gap-4 lg:overflow-visible">
            {items.map((item) => {
              const to = target(item) ?? `/works/${item.work.id}`;
              const chapter = item.unit.number
                ? t('home.continue.chapter', { chapter: item.unit.number })
                : (item.unit.title ?? '');
              return (
                <li key={item.work.id} className="w-30 shrink-0 snap-start lg:w-auto">
                  <WorkTile
                    to={to}
                    title={item.work.title}
                    coverId={item.work.cover_id}
                    ribbon={item.state === 'partial'}
                    newUnits={newUnits(item.work.id)}
                    fraction={item.state === 'read' ? null : item.fraction}
                    progressLabel={t('home.continue.percent', { percent: formatPercent(item.fraction ?? 0) })}
                    caption={
                      item.state === 'read' ? (
                        t('home.continue.next')
                      ) : (
                        <>
                          <bdi>{chapter}</bdi>
                          {item.fraction !== null ? (
                            <>
                              {' · '}
                              <bdi>{formatPercent(item.fraction)}</bdi>
                            </>
                          ) : null}
                        </>
                      )
                    }
                  />
                </li>
              );
            })}
          </ul>
        )}
      </section>

      {shelf.length > 0 ? (
        <section aria-labelledby="home-recent" className="flex flex-col gap-3">
          <h2 id="home-recent" className="text-title-3 font-semibold">
            {t('home.recent.title')}
          </h2>
          <ul className="m-0 flex list-none snap-x snap-mandatory gap-3 overflow-x-auto p-0 pb-2 lg:grid lg:grid-cols-[repeat(auto-fill,minmax(152px,1fr))] lg:gap-4 lg:overflow-visible">
            {shelf.map((item) => (
              <li key={item.work.id} className="w-30 shrink-0 snap-start lg:w-auto">
                <WorkTile
                  to={`/works/${item.work.id}`}
                  title={item.work.title}
                  coverId={item.work.cover_id}
                  newUnits={newUnits(item.work.id)}
                  caption={item.work.creator ? <bdi>{item.work.creator}</bdi> : undefined}
                />
              </li>
            ))}
          </ul>
          <Link to="/shelf" className="w-fit text-small">
            {t('home.recent.open')}
          </Link>
        </section>
      ) : recent.isError ? (
        <ErrorState error={recent.error} onRetry={() => recent.refetch()} />
      ) : null}

      {discover.chosen.map((source) => (
        <LatestRow key={source.id} source={source} />
      ))}

      <Link to="/discover" className="w-fit text-small">
        {t('discover.more')}
      </Link>
    </div>
  );
}
