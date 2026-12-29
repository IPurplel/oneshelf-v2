import { useQueries, useQuery } from '@tanstack/react-query';
import { CircleAlert } from 'lucide-react';
import { useState } from 'react';
import { Link } from 'react-router';
import { keys } from '../../api/keys';
import { fetchLatest } from '../../api/multiSource';
import type { Listing, ResolveRequest, SourceInfo } from '../../api/types';
import { BookTile } from '../../components/BookTile';
import { Button } from '../../components/Button';
import { COVER_ROW_ITEM } from '../../components/coverGrid';
import { ErrorState } from '../../components/ErrorState';
import { RowArrows, useRowArrows } from '../../components/RowArrows';
import { SectionHeader } from '../../components/SectionHeader';
import { Skeleton } from '../../components/Skeleton';
import { useT } from '../../i18n';
import { cx } from '../../lib/cx';
import { useResolve } from '../search/hooks';
import { booksInSight, useCoversReady } from '../search/rowSight';
import { Pending } from '../shelf/Pending';
import { HOME_ROW, HOME_ROW_ITEM } from './rows';

/** Mirror of backend `LATEST_ROW_LIMIT` (settings/defaults.py): how many of E43's first page the row shows. */
export const LATEST_ROW_LIMIT = 20;

/** Sources that get a "New on …" row: the capability is declared and the owner left it on. `unavailable` is only how
 * the last request went: leaving such a source out would hide it for good, since nothing here would ask it again. */
export const latestSources = (sources: SourceInfo[]): SourceInfo[] =>
  sources.filter(
    (s) =>
      s.enabled && (s.status === 'ok' || s.status === 'unavailable') && s.capabilities.includes('latest'),
  );

export const latestQuery = (sourceId: string) => ({
  queryKey: keys.sources.latest(sourceId, 1),
  queryFn: ({ signal }: { signal: AbortSignal }) => fetchLatest(sourceId, 1, signal),
});

/** The sites whose row is missing because their list failed: one line and one retry, however many they are. */
export function LatestFailures({ sources }: { sources: SourceInfo[] }) {
  const { t } = useT();
  const results = useQueries({ queries: sources.map((s) => latestQuery(s.id)) });
  const failed = results.filter((r) => r.isError);
  if (failed.length === 0) return null;
  const names = sources.filter((_, i) => results[i]?.isError).map((s) => `\u2068${s.name}\u2069`);
  return (
    <div role="status" className="flex flex-col items-start gap-3">
      <p className="flex max-w-prose items-start gap-2 text-body text-text-muted">
        <CircleAlert aria-hidden="true" size={20} strokeWidth={1.75} className="mt-0.5 shrink-0" />
        <span>{t('home.latest.failed', { sources: names.join(t('settingsNav.sep')) })}</span>
      </p>
      <Button
        loading={failed.some((r) => r.isFetching)}
        onClick={() => {
          for (const r of failed) void r.refetch();
        }}
      >
        {t('common.retry')}
      </Button>
    </div>
  );
}

/** The E22 body that opens a listing (shared with Discover). */
export const toResolveRequest = (listing: Listing): ResolveRequest => ({
  source_id: listing.source_id,
  source_key: listing.source_key,
  ...(listing.languages[0] ? { language: listing.languages[0] } : {}),
});

/** E43 page 1 as cover tiles. A listing opens through E22 (resolve) and then the work page. The row is a
 * shortcut, never the only way to reach anything (UX-MEDIA-003): search finds the same works. */
export function LatestRow({ source }: { source: SourceInfo }) {
  const { t } = useT();
  const resolve = useResolve();
  const latest = useQuery(latestQuery(source.id));
  const headingId = `home-latest-${source.id}`;
  const { ref: rowRef, arrows } = useRowArrows<HTMLUListElement>();

  const open = (listing: Listing) => resolve.mutate(toResolveRequest(listing));

  const items = (latest.data?.items ?? []).slice(0, LATEST_ROW_LIMIT);
  const [sight] = useState(() => booksInSight('home'));
  const ready = useCoversReady(items.length, sight);
  if (latest.isError || (latest.isSuccess && items.length === 0)) return null; // a failure: LatestFailures

  // a short row may share its line, so its covers keep a fixed size instead of a share of the row
  const short = latest.isSuccess && items.length <= 2;
  const itemClass = short ? COVER_ROW_ITEM : HOME_ROW_ITEM;

  const frame = (children: React.ReactNode) => (
    <section
      aria-labelledby={headingId}
      className={cx(
        'flex w-full min-w-0 flex-col gap-2 lg:gap-4',
        // two short rows in turn stand side by side on a wide desktop, not each on a line that is mostly empty; one alone has the whole line
        short && 'xl:w-auto xl:grow xl:basis-[calc(50%-1.5rem)]',
      )}
    >
      <SectionHeader
        id={headingId}
        quiet
        title={t('home.latest.title', { source: source.name })}
        arrows={<RowArrows {...arrows} name={t('home.latest.title', { source: source.name })} />}
        action={
          <Link
            to={`/discover?source=${encodeURIComponent(source.id)}`}
            aria-label={t('discover.seeAll.label', { source: source.name })}
            className="relative after:absolute after:inset-x-0 after:-inset-y-3"
          >
            {t('discover.seeAll')}
          </Link>
        }
      />
      {children}
    </section>
  );

  if (latest.isPending) {
    return (
      <Pending>
        {frame(
          <div aria-hidden="true" className={HOME_ROW}>
            {[0, 1, 2].map((i) => (
              <Skeleton key={i} className={cx('aspect-[2/3]', HOME_ROW_ITEM)} />
            ))}
          </div>,
        )}
      </Pending>
    );
  }
  return frame(
    <>
      <ul ref={rowRef} className={HOME_ROW}>
        {items.map((item, index) => (
          <li key={item.source_key} style={{ '--i': index } as React.CSSProperties} className={itemClass}>
            <BookTile
              onOpen={() => open(item)}
              title={item.title}
              coverId={item.cover_id}
              later={index >= ready}
            />
          </li>
        ))}
      </ul>
      {resolve.isError ? <ErrorState error={resolve.error} vars={{ source: source.name }} /> : null}
    </>,
  );
}
