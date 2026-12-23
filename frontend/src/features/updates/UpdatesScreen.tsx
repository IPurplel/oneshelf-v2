import { type InfiniteData, useInfiniteQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import type { CSSProperties } from 'react';
import { Link } from 'react-router';
import { api } from '../../api/client';
import { keys } from '../../api/keys';
import type { Notification, NotificationPage, NotificationsReadResult } from '../../api/types';
import { Button } from '../../components/Button';
import { Cover } from '../../components/Cover';
import { EmptyState } from '../../components/EmptyState';
import { ErrorState } from '../../components/ErrorState';
import { Skeleton } from '../../components/Skeleton';
import { useT } from '../../i18n';
import { cx } from '../../lib/cx';
import { Pending } from '../shelf/Pending';

/** How many chapter numbers a row names before it cuts the list with an ellipsis. */
const SHOWN_NUMBERS = 3;

const dayKey = (iso: string): string => {
  const d = new Date(iso);
  return `${d.getFullYear()}-${d.getMonth()}-${d.getDate()}`;
};

interface Group {
  key: string;
  iso: string;
  items: Notification[];
}

/** The notifications are newest first, so same-day rows are already adjacent. */
function groupByDay(items: Notification[]): Group[] {
  const groups: Group[] = [];
  for (const item of items) {
    const key = dayKey(item.created_at);
    const last = groups[groups.length - 1];
    if (last && last.key === key) last.items.push(item);
    else groups.push({ key, iso: item.created_at, items: [item] });
  }
  return groups;
}

export default function UpdatesScreen() {
  const { t } = useT();
  const queryClient = useQueryClient();

  const list = useInfiniteQuery({
    queryKey: [...keys.notifications.list, 'pages'],
    initialPageParam: null as string | null,
    queryFn: ({ pageParam, signal }) =>
      api.get<NotificationPage>('/api/notifications', {
        query: { before: pageParam ?? undefined },
        signal,
      }),
    getNextPageParam: (last) => last.next_before,
  });

  const markAll = useMutation({
    mutationFn: () => api.post<NotificationsReadResult>('/api/notifications/read', { all: true }),
    onSuccess: () => {
      queryClient.setQueriesData<InfiniteData<NotificationPage, string | null>>(
        { queryKey: keys.notifications.list },
        (data) =>
          data && {
            ...data,
            pages: data.pages.map((p) => ({
              ...p,
              unread: 0,
              items: p.items.map((n) => ({ ...n, read: true })),
            })),
          },
      );
      void queryClient.invalidateQueries({ queryKey: keys.notifications.all });
      void queryClient.invalidateQueries({ queryKey: keys.follows.summary });
    },
  });

  const pages = list.data?.pages ?? [];
  const items = pages.flatMap((p) => p.items);
  // --i restarts at 0 for every fetched page, so appended pages do not re-stagger the old rows
  const stagger = new Map<string, number>();
  for (const p of pages) {
    for (const [i, n] of p.items.entries()) stagger.set(n.id, i);
  }
  const unread = pages[0]?.unread ?? 0;
  const groups = groupByDay(items);

  return (
    <div className="mx-auto flex w-full max-w-(--page-max) flex-col gap-5 px-4 py-6 md:px-5 lg:px-8 lg:py-7">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h1 className="text-title-2 font-semibold">{t('updates.title')}</h1>
        <Link to="/following" className="inline-flex min-h-11 items-center text-body">
          {t('updates.following')}
        </Link>
      </div>

      {list.isPending ? (
        <Pending>
          <div aria-hidden="true" className="flex flex-col gap-4">
            {Array.from({ length: 4 }, (_, i) => (
              // biome-ignore lint/suspicious/noArrayIndexKey: static placeholders
              <Skeleton key={i} className="h-20" />
            ))}
          </div>
        </Pending>
      ) : list.isError && items.length === 0 ? (
        <ErrorState error={list.error} onRetry={() => list.refetch()} />
      ) : items.length === 0 ? (
        <EmptyState
          title={t('updates.empty')}
          action={
            <Link to="/following" className="inline-flex min-h-11 items-center text-body">
              {t('updates.empty.action')}
            </Link>
          }
        />
      ) : (
        <>
          {unread > 0 ? (
            <div>
              <Button loading={markAll.isPending} onClick={() => markAll.mutate()}>
                {t('updates.markAll')}
              </Button>
            </div>
          ) : null}
          {markAll.isError ? <ErrorState error={markAll.error} onRetry={() => markAll.mutate()} /> : null}

          {groups.map((group) => (
            <section key={group.key} aria-labelledby={`day-${group.key}`} className="flex flex-col">
              <h2 id={`day-${group.key}`} className="pb-2 text-title-3 font-semibold">
                <DayLabel iso={group.iso} />
              </h2>
              <ul className="os-stagger m-0 flex list-none flex-col p-0 xl:grid xl:grid-cols-2 xl:gap-x-8">
                {group.items.map((n) => (
                  <UpdateRow key={n.id} item={n} index={stagger.get(n.id) ?? 0} />
                ))}
              </ul>
            </section>
          ))}

          {list.isError ? <ErrorState error={list.error} onRetry={() => list.fetchNextPage()} /> : null}
          {list.hasNextPage ? (
            <div>
              <Button loading={list.isFetchingNextPage} onClick={() => list.fetchNextPage()}>
                {t('updates.more')}
              </Button>
            </div>
          ) : null}
        </>
      )}
    </div>
  );
}

function DayLabel({ iso }: { iso: string }) {
  const { t, formatDate } = useT();
  const now = new Date();
  const yesterday = new Date(now);
  yesterday.setDate(now.getDate() - 1);
  const key = dayKey(iso);
  if (key === dayKey(now.toISOString())) return <>{t('updates.today')}</>;
  if (key === dayKey(yesterday.toISOString())) return <>{t('updates.yesterday')}</>;
  return <>{formatDate(iso, 'short')}</>;
}

function UpdateRow({ item, index }: { item: Notification; index: number }) {
  const { t, tn } = useT();
  const numbers = item.units
    .map((u) => u.number)
    .filter((n): n is string => n !== null)
    .slice(0, SHOWN_NUMBERS);
  const cut = item.unit_count > numbers.length;
  return (
    <li className="border-b border-border" style={{ '--i': index } as CSSProperties}>
      <Link
        to={`/works/${item.work_id}`}
        viewTransition
        className={cx(
          'flex min-h-11 items-start gap-3 py-3 text-text no-underline',
          item.read ? 'font-normal' : 'font-semibold',
        )}
      >
        <Cover coverId={item.cover_id} title={item.work_title} size="sm" className="os-lift os-press" />
        <span className="flex min-w-0 flex-1 flex-col gap-1">
          <span dir="auto" className="os-title line-clamp-2 font-read text-lead">
            {item.work_title}
          </span>
          <span className="text-small">{tn('updates.row.count', item.unit_count)}</span>
          {numbers.length > 0 ? (
            <span className="text-caption font-normal text-text-muted">
              {tn('updates.row.units', numbers.length)}{' '}
              <bdi>
                {numbers.join(t('updates.row.sep'))}
                {cut ? `${t('updates.row.sep')}…` : ''}
              </bdi>
            </span>
          ) : null}
        </span>
        {item.read ? null : (
          <span className="flex shrink-0 items-center gap-2 pt-1 text-caption text-text-muted">
            <span aria-hidden="true" className="size-2 rounded-round bg-accent" />
            <span className="sr-only">{t('updates.unread')}</span>
          </span>
        )}
      </Link>
    </li>
  );
}
