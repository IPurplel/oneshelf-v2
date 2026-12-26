import { type InfiniteData, useInfiniteQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import { type CSSProperties, useId } from 'react';
import { Link } from 'react-router';
import { api } from '../../api/client';
import { keys } from '../../api/keys';
import type {
  Notification,
  NotificationPage,
  NotificationsRead,
  NotificationsReadResult,
} from '../../api/types';
import { Button } from '../../components/Button';
import { Cover } from '../../components/Cover';
import { EmptyState } from '../../components/EmptyState';
import { ErrorState } from '../../components/ErrorState';
import { PageHeader } from '../../components/PageHeader';
import { SectionHeader } from '../../components/SectionHeader';
import { Skeleton } from '../../components/Skeleton';
import { useT } from '../../i18n';
import { cx } from '../../lib/cx';
import { Pending } from '../shelf/Pending';

/** A link that looks like the quiet buttons beside it. */
const HEADER_LINK =
  'inline-flex min-h-11 items-center rounded-control px-3 text-body text-text no-underline hover:bg-fill';
const FILL_LINK =
  'os-press inline-flex min-h-11 items-center rounded-control bg-fill px-4 text-body font-medium text-text no-underline hover:bg-fill-strong';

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

/** E66. The cache is updated here rather than refetched, so rows do not move under the reader. */
function useMarkRead() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (body: NotificationsRead) =>
      api.post<NotificationsReadResult>('/api/notifications/read', body),
    onSuccess: (result, body) => {
      const ids = 'ids' in body ? new Set(body.ids) : null;
      queryClient.setQueriesData<InfiniteData<NotificationPage, string | null>>(
        { queryKey: keys.notifications.list },
        (data) =>
          data && {
            ...data,
            pages: data.pages.map((p) => ({
              ...p,
              unread: ids ? (result?.unread ?? p.unread) : 0,
              items: p.items.map((n) => (!ids || ids.has(n.id) ? { ...n, read: true } : n)),
            })),
          },
      );
      void queryClient.invalidateQueries({ queryKey: keys.notifications.all });
      void queryClient.invalidateQueries({ queryKey: keys.follows.summary });
    },
  });
}

export default function UpdatesScreen() {
  const { t } = useT();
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

  const markAll = useMarkRead();
  const markOne = useMarkRead();

  const pages = list.data?.pages ?? [];
  const items = pages.flatMap((p) => p.items);
  // --i restarts at 0 for every fetched page, so appended pages do not re-stagger the old rows
  const stagger = new Map<string, number>();
  for (const p of pages) {
    for (const [i, n] of p.items.entries()) stagger.set(n.id, i);
  }
  const unread = pages[0]?.unread ?? 0;
  const groups = groupByDay(items);

  const empty = list.isSuccess && items.length === 0;

  return (
    <div className="mx-auto flex w-full max-w-(--page-max) flex-col gap-5 px-4 py-6 md:px-5 lg:px-8 lg:py-7">
      <PageHeader
        account
        title={t('updates.title')}
        actions={
          // an empty inbox offers the same way under its sentence
          empty ? null : (
            <Link to="/following" className={HEADER_LINK}>
              {t('updates.following')}
            </Link>
          )
        }
      />

      {list.isPending ? (
        <Pending>
          <div aria-hidden="true" className="flex flex-col gap-4">
            {Array.from({ length: 4 }, (_, i) => (
              // biome-ignore lint/suspicious/noArrayIndexKey: static placeholders
              <Skeleton key={i} className="h-24" />
            ))}
          </div>
        </Pending>
      ) : list.isError && items.length === 0 ? (
        <ErrorState error={list.error} onRetry={() => list.refetch()} />
      ) : items.length === 0 ? (
        <EmptyState
          title={t('updates.empty')}
          action={
            <Link to="/following" className={FILL_LINK}>
              {t('updates.empty.action')}
            </Link>
          }
        />
      ) : (
        <>
          {markAll.isError ? (
            <ErrorState error={markAll.error} onRetry={() => markAll.mutate({ all: true })} />
          ) : null}

          {groups.map((group, index) => (
            <section key={group.key} aria-labelledby={`day-${group.key}`} className="flex flex-col gap-1">
              <SectionHeader
                id={`day-${group.key}`}
                title={<DayLabel iso={group.iso} />}
                action={
                  index === 0 && unread > 0 ? (
                    <Button
                      variant="quiet"
                      loading={markAll.isPending}
                      onClick={() => markAll.mutate({ all: true })}
                    >
                      {t('updates.markAll')}
                    </Button>
                  ) : null
                }
              />
              <ul className="os-stagger m-0 grid list-none grid-cols-1 gap-x-8 p-0 xl:grid-cols-2 2xl:grid-cols-3">
                {group.items.map((n) => (
                  <UpdateRow
                    key={n.id}
                    item={n}
                    index={stagger.get(n.id) ?? 0}
                    onRead={() => {
                      if (!n.read) markOne.mutate({ ids: [n.id] });
                    }}
                  />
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

/** The new chapters' numbers in order; a full unbroken run is said as "from to to". */
function useNumbers(item: Notification): string {
  const { t } = useT();
  const numbers = item.units.map((u) => u.number).filter((n): n is string => n !== null);
  const run =
    numbers.length > 1 &&
    numbers.length === item.unit_count &&
    numbers.every((n, i) => Number.isInteger(Number(n)) && Number(n) === Number(numbers[0]) + i);
  if (run) return t('updates.range', { from: numbers[0] ?? '', to: numbers[numbers.length - 1] ?? '' });
  const shown = numbers.slice(0, SHOWN_NUMBERS);
  if (shown.length === 0) return '';
  const cut = item.unit_count > shown.length ? `${t('updates.row.sep')}…` : '';
  return shown.join(t('updates.row.sep')) + cut;
}

function UpdateRow({ item, index, onRead }: { item: Notification; index: number; onRead: () => void }) {
  const { t, tn } = useT();
  const titleId = useId();
  const numbers = useNumbers(item);
  const first = item.units[0];
  return (
    <li
      className="flex flex-col border-b border-border py-3 sm:flex-row sm:items-center sm:gap-3"
      style={{ '--i': index } as CSSProperties}
    >
      <Link
        to={`/works/${item.work_id}`}
        viewTransition
        className="flex min-w-0 flex-1 items-start gap-3 text-text no-underline"
      >
        <Cover coverId={item.cover_id} title={item.work_title} size="sm" className="os-lift os-press" />
        <span className="flex min-w-0 flex-1 flex-col gap-1">
          <span
            id={titleId}
            dir="auto"
            className={cx(
              'os-title line-clamp-2 font-read text-lead',
              item.read ? 'font-normal' : 'font-semibold',
            )}
          >
            {item.work_title}
          </span>
          <span className={cx('text-small', item.read && 'text-text-muted')}>
            <span>{tn('updates.row.count', item.unit_count)}</span>
            {numbers ? (
              <>
                {': '}
                <bdi className="tabular-nums">{numbers}</bdi>
              </>
            ) : null}
          </span>
          {item.read ? null : (
            <span className="flex items-center gap-2 text-caption font-semibold">
              <span aria-hidden="true" className="size-2 rounded-round bg-accent" />
              {t('updates.unread')}
            </span>
          )}
        </span>
      </Link>
      {first ? (
        // on a phone it sits under the words, past the cover; beside them from a tablet up
        <div className="mt-1 ps-17 sm:mt-0 sm:shrink-0 sm:ps-0">
          <Link
            to={`/read/${first.unit_id}`}
            aria-describedby={titleId}
            onClick={onRead}
            className={FILL_LINK}
          >
            {first.number ? t('updates.read', { number: first.number }) : t('updates.read.unnumbered')}
          </Link>
        </div>
      ) : null}
    </li>
  );
}
