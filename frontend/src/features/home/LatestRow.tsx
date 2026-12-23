import { useQueries, useQuery } from '@tanstack/react-query';
import { CircleAlert } from 'lucide-react';
import { useEffect, useRef, useState } from 'react';
import { Link } from 'react-router';
import { keys } from '../../api/keys';
import { fetchLatest } from '../../api/multiSource';
import type { Listing, ResolveRequest, SourceInfo } from '../../api/types';
import { Button } from '../../components/Button';
import { COVER_COLUMN } from '../../components/coverGrid';
import { ErrorState } from '../../components/ErrorState';
import { Skeleton } from '../../components/Skeleton';
import { useT } from '../../i18n';
import { DESKTOP, WIDE } from '../../lib/useMediaQuery';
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

const latestQuery = (sourceId: string) => ({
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

/** The width of one column of the Home grids at lg, for a container of the same width: the grid fits as many minimum-width
 * columns as it can and stretches them to fill, so a fixed tile width could never match. null below lg (the row keeps
 * the Continue row's `w-30`, which is already the same there). */
function useShelfTileWidth(row: React.RefObject<HTMLElement | null>, active: boolean): number | null {
  const [width, setWidth] = useState<number | null>(null);
  useEffect(() => {
    const el = row.current;
    if (!active || !el) return;
    const measure = () => {
      if (!window.matchMedia(DESKTOP).matches) return setWidth(null);
      const min = window.matchMedia(WIDE).matches ? COVER_COLUMN.xl : COVER_COLUMN.lg;
      const total = el.clientWidth;
      if (!total) return setWidth(null);
      const columns = Math.max(1, Math.floor((total + COVER_COLUMN.gap) / (min + COVER_COLUMN.gap)));
      setWidth((total - (columns - 1) * COVER_COLUMN.gap) / columns);
    };
    measure();
    const observer = new ResizeObserver(measure);
    observer.observe(el);
    return () => observer.disconnect();
  }, [row, active]);
  return width;
}

// One scrolling row at every width: up to LATEST_ROW_LIMIT tiles would make a wall as a desktop grid. Search finds
// the same works, so the row is never the only way in (UX-MEDIA-003).
const ROW_CLASS =
  'os-stagger m-0 flex list-none snap-x snap-mandatory gap-3 overflow-x-auto p-0 pb-2 lg:gap-4';

/** E43 page 1 as cover tiles. A listing opens through E22 (resolve) and then the work page. The row is a
 * shortcut, never the only way to reach anything (UX-MEDIA-003): search finds the same works. */
export function LatestRow({ source }: { source: SourceInfo }) {
  const { t } = useT();
  const resolve = useResolve();
  const latest = useQuery(latestQuery(source.id));
  const headingId = `home-latest-${source.id}`;
  const rowRef = useRef<HTMLUListElement>(null);
  const tileWidth = useShelfTileWidth(rowRef, latest.isSuccess);

  const open = (listing: Listing) => resolve.mutate(toResolveRequest(listing));

  const items = (latest.data?.items ?? []).slice(0, LATEST_ROW_LIMIT);
  if (latest.isError || (latest.isSuccess && items.length === 0)) return null; // a failure: LatestFailures

  const frame = (children: React.ReactNode) => (
    <section aria-labelledby={headingId} className="flex flex-col gap-3">
      <SectionHeader
        id={headingId}
        title={t('home.latest.title', { source: source.name })}
        {...(latest.isSuccess ? { count: items.length } : {})}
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
          <li
            key={item.source_key}
            style={{ '--i': index, ...(tileWidth ? { width: `${tileWidth}px` } : {}) } as React.CSSProperties}
            className="w-30 shrink-0 snap-start lg:w-38"
          >
            <HomeTile onOpen={() => open(item)} title={item.title} coverId={item.cover_id} />
          </li>
        ))}
      </ul>
      {resolve.isError ? <ErrorState error={resolve.error} vars={{ source: source.name }} /> : null}
    </>,
  );
}
