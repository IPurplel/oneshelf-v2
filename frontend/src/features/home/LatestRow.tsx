import { useQueries, useQuery } from '@tanstack/react-query';
import { CircleAlert } from 'lucide-react';
import { Link } from 'react-router';
import { keys } from '../../api/keys';
import { fetchLatest } from '../../api/multiSource';
import type { Listing, ResolveRequest, SourceInfo } from '../../api/types';
import { Button } from '../../components/Button';
import { ErrorState } from '../../components/ErrorState';
import { RowArrows, useRowArrows } from '../../components/RowArrows';
import { Skeleton } from '../../components/Skeleton';
import { useT } from '../../i18n';
import { useResolve } from '../search/hooks';
import { Pending } from '../shelf/Pending';
import { HomeTile } from './HomeTile';
import { SectionHeader } from './SectionHeader';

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

/** A row that scrolls sideways at every width. On a desktop it runs past the page's padding to the edge, so a cover is cut
 * there and says there is more; the arrows in its header move it, and it has no scrollbar of its own. */
export const ROW_CLASS =
  'os-stagger m-0 flex list-none snap-x snap-mandatory gap-3 overflow-x-auto p-0 pb-2 lg:-mx-8 lg:scroll-px-8 lg:gap-5 lg:px-8 lg:pt-1 lg:[scrollbar-width:none]';
/** One cover in such a row. */
export const ROW_TILE = 'w-30 shrink-0 snap-start lg:w-38 xl:w-44';

/** E43 page 1 as cover tiles. A listing opens through E22 (resolve) and then the work page. The row is a
 * shortcut, never the only way to reach anything (UX-MEDIA-003): search finds the same works. */
export function LatestRow({ source }: { source: SourceInfo }) {
  const { t } = useT();
  const resolve = useResolve();
  const latest = useQuery(latestQuery(source.id));
  const headingId = `home-latest-${source.id}`;
  const { ref: rowRef, arrows } = useRowArrows<HTMLUListElement>(latest.isSuccess);

  const open = (listing: Listing) => resolve.mutate(toResolveRequest(listing));

  const items = (latest.data?.items ?? []).slice(0, LATEST_ROW_LIMIT);
  if (latest.isError || (latest.isSuccess && items.length === 0)) return null; // a failure: LatestFailures

  const frame = (children: React.ReactNode) => (
    <section aria-labelledby={headingId} className="flex flex-col gap-3">
      <SectionHeader
        id={headingId}
        title={t('home.latest.title', { source: source.name })}
        {...(latest.isSuccess ? { count: items.length } : {})}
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
          <div aria-hidden="true" className="flex gap-3">
            {[0, 1, 2].map((i) => (
              <Skeleton key={i} className="aspect-[2/3] w-30" />
            ))}
          </div>,
        )}
      </Pending>
    );
  }
  return frame(
    <>
      <ul ref={rowRef} className={ROW_CLASS}>
        {items.map((item, index) => (
          <li key={item.source_key} style={{ '--i': index } as React.CSSProperties} className={ROW_TILE}>
            <HomeTile onOpen={() => open(item)} title={item.title} coverId={item.cover_id} />
          </li>
        ))}
      </ul>
      {resolve.isError ? <ErrorState error={resolve.error} vars={{ source: source.name }} /> : null}
    </>,
  );
}
