import { useEffect, useRef, useState } from 'react';
import type { Listing, SourceInfo } from '../../api/types';
import { Cover } from '../../components/Cover';
import { RowArrows, useRowArrows } from '../../components/RowArrows';
import { SectionHeader } from '../../components/SectionHeader';
import { Skeleton } from '../../components/Skeleton';
import { useT } from '../../i18n';
import { cx } from '../../lib/cx';
import { matchScore } from './match';

export interface Hit {
  listing: Listing;
  source: SourceInfo;
}

/** After this the matches that are in are shown, without waiting for slow sites (ms). */
const DECIDE_MS = 2500;
/** After this, with no match at all, the place is given up (ms). */
const GIVE_UP_MS = 6000;
const MOST = 8;

/**
 * The close title matches, decided so that nothing the reader is about to tap moves: the place is held while the first
 * answers come in, matches are only ever added at the end, and a place given up stays given up.
 */
export function useClosest(q: string, candidates: Hit[], done: boolean) {
  const [clock, setClock] = useState<{ q: string; ms: number }>({ q, ms: 0 });
  useEffect(() => {
    const ids = [DECIDE_MS, GIVE_UP_MS].map((ms) => setTimeout(() => setClock({ q, ms }), ms));
    return () => ids.forEach(clearTimeout);
  }, [q]);
  const waited = clock.q === q ? clock.ms : 0;

  const held = useRef({ q, hits: [] as Hit[], gone: false });
  if (held.current.q !== q) held.current = { q, hits: [], gone: false };
  const state = held.current;
  const id = (hit: Hit) => `${hit.source.id}:${hit.listing.source_key}`;
  const shown = new Set(state.hits.map(id));
  const fresh = candidates
    .map((hit) => ({ hit, score: matchScore(hit.listing, q) }))
    .filter((c) => c.score > 0 && !shown.has(id(c.hit)))
    .sort((a, b) => b.score - a.score); // stable: the sources' order within one score
  const open =
    state.hits.length > 0 || fresh[0]?.score === 3 || (fresh.length > 0 && (done || waited >= DECIDE_MS));
  if (!state.gone && open) {
    for (const { hit, score } of fresh)
      if (state.hits.length < MOST || score === 3) state.hits = [...state.hits, hit];
  } else if (done || waited >= GIVE_UP_MS) state.gone = true;

  return { hits: state.hits, waiting: state.hits.length === 0 && !state.gone };
}

/** The lead book stands tall, the other matches shorter beside it, all on one board; each label beside its cover. */
export function Closest({
  hits,
  waiting,
  onOpen,
}: {
  hits: Hit[];
  waiting: boolean;
  onOpen: (listing: Listing) => void;
}) {
  const { t } = useT();
  const { ref, arrows } = useRowArrows<HTMLUListElement>();
  const row =
    'm-0 -mx-4 flex h-44 list-none items-end gap-6 overflow-x-auto border-b-(length:--plank-h) border-plank p-0 px-4 [scrollbar-width:none] md:-mx-5 md:px-5 lg:-mx-8 lg:h-56 lg:gap-8 lg:px-8';
  if (waiting)
    return (
      <div aria-hidden="true" className="flex flex-col gap-3">
        <div className="flex min-h-11 items-center">
          <Skeleton className="h-6 w-40" />
        </div>
        <div className={row}>
          <Skeleton className="aspect-[2/3] w-28 shrink-0 rounded-b-none lg:w-36" />
          <div className="flex w-40 flex-col gap-2 pb-3">
            <Skeleton className="h-6 w-full" />
            <Skeleton className="h-4 w-2/3" />
          </div>
        </div>
      </div>
    );
  if (hits.length === 0) return null;
  return (
    <section aria-labelledby="search-closest" className="flex flex-col gap-3">
      <SectionHeader
        id="search-closest"
        title={t('search.closest.title')}
        arrows={<RowArrows {...arrows} name={t('search.closest.title')} />}
      />
      <ul ref={ref} className={row}>
        {hits.map(({ listing, source }, i) => (
          <li key={`${source.id}:${listing.source_key}`} className="shrink-0">
            <button type="button" onClick={() => onOpen(listing)} className="flex items-end gap-3 text-start">
              <span aria-hidden="true" className={cx('block', i === 0 ? 'w-28 lg:w-36' : 'w-20 lg:w-24')}>
                <Cover
                  coverId={listing.cover_id}
                  title={listing.title}
                  size="lg"
                  lift
                  first={i < 3}
                  className="rounded-b-none border-b-0"
                />
              </span>
              <span
                className={cx(
                  'flex flex-col gap-1 pb-3',
                  i === 0 ? 'w-max max-w-44 lg:max-w-64' : 'w-max max-w-32 lg:max-w-44',
                )}
              >
                <span
                  dir="auto"
                  className={cx(
                    'os-title line-clamp-3 font-read font-semibold',
                    i === 0 ? 'text-title-3' : 'text-body',
                  )}
                >
                  {listing.title}
                </span>
                {listing.creator ? (
                  <span dir="auto" className="os-title truncate text-small text-text-muted">
                    {listing.creator}
                  </span>
                ) : null}
                <span dir="auto" className="os-title line-clamp-1 text-caption text-text-muted">
                  {source.name}
                </span>
              </span>
            </button>
          </li>
        ))}
      </ul>
    </section>
  );
}
