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
  // the first place is the large one: before anything is shown, a match of the same score that has a cover takes it
  if (state.hits.length === 0) {
    const lead = fresh.findIndex((c) => c.score === fresh[0]?.score && c.hit.listing.cover_id);
    if (lead > 0) fresh.unshift(...fresh.splice(lead, 1));
  }
  // an exact match opens at once if it has a cover; one without waits a moment for a site that has the same work with one
  const now = fresh[0]?.score === 3 && fresh[0].hit.listing.cover_id;
  const open = state.hits.length > 0 || now || (fresh.length > 0 && (done || waited >= DECIDE_MS));
  if (!state.gone && open) {
    for (const { hit, score } of fresh)
      if (state.hits.length < MOST || score === 3) state.hits = [...state.hits, hit];
  } else if (done || waited >= GIVE_UP_MS) state.gone = true;

  return { hits: state.hits, waiting: state.hits.length === 0 && !state.gone };
}

/** The lead book stands tall, and the other matches fill its height beside it, two to a column; each label beside its cover. A match with no picture
 * is its words alone (the lead's set large), never an empty box of a cover's size. */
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
  // a fixed height, so matches that arrive later move nothing under the row; one line of them when the lead has no picture
  const bare = !waiting && hits.length > 0 && !hits[0]?.listing.cover_id;
  const row = cx(
    'm-0 -mx-4 grid list-none auto-cols-max grid-flow-col justify-start gap-x-6 gap-y-5 overflow-x-auto overflow-y-hidden p-0 px-4 pt-1 [scrollbar-width:none] md:-mx-5 md:px-5 lg:-mx-8 lg:gap-x-8 lg:px-8',
    // the lead's own height (its cover is 2:3), and room for the lift
    bare ? 'h-28 grid-rows-1 lg:h-36' : 'h-56 grid-rows-2 lg:h-74',
  );
  if (waiting)
    return (
      <div aria-hidden="true" className="flex flex-col gap-3">
        <div className="flex min-h-11 items-center">
          <Skeleton className="h-6 w-40" />
        </div>
        <div className={row}>
          <Skeleton className="row-span-2 aspect-[2/3] w-36 lg:w-48" />
          <div className="flex w-40 flex-col justify-center gap-2">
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
        {hits.map(({ listing, source }, i) => {
          const lead = i === 0;
          return (
            <li key={`${source.id}:${listing.source_key}`} className={cx(lead && !bare && 'row-span-2')}>
              <button
                type="button"
                onClick={() => onOpen(listing)}
                className={cx('flex h-full gap-3 text-start', lead ? 'items-end' : 'items-center')}
              >
                {/* no picture, no box: the title is already beside it */}
                {listing.cover_id ? (
                  <span aria-hidden="true" className={cx('block', lead ? 'w-36 lg:w-48' : 'w-16 lg:w-21')}>
                    <Cover coverId={listing.cover_id} title={listing.title} size="lg" lift first={i < 3} />
                  </span>
                ) : null}
                <span
                  className={cx(
                    'flex w-max flex-col gap-1',
                    lead ? 'max-w-32 lg:max-w-72' : 'max-w-36 lg:max-w-56',
                  )}
                >
                  <span
                    dir="auto"
                    className={cx(
                      'os-title font-semibold',
                      lead
                        ? 'line-clamp-4 font-title text-title-3 lg:text-title-2'
                        : 'line-clamp-2 text-small lg:text-body',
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
          );
        })}
      </ul>
    </section>
  );
}
