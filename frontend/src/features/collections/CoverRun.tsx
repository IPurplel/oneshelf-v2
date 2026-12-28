import type { ReactNode } from 'react';
import { Link } from 'react-router';
import { Cover } from '../../components/Cover';

export interface RunCover {
  id: string | null;
  title: string;
}

/** The list of collections and of smart shelves: one to a row on a phone, two to four on a desktop. A lone one or two take
 * the room of the columns they do not fill. */
export const RUN_GRID =
  'm-0 grid list-none grid-cols-1 gap-x-8 gap-y-8 p-0 md:grid-cols-[repeat(auto-fit,minmax(min(100%,24rem),1fr))]';

/** How many covers make a handful. */
const PLACES = [0, 1, 2, 3];

/** A collection seen as a handful of its own books: up to four covers in reading order, the first on top and each next one
 * tucked a little behind it, then its name and count, with its menu at the end of the name. Every cover has the same share
 * of the width, so runs line up; an empty one is an empty place. No line under them: a line under a cover is reading. */
export function CoverRun({
  to,
  name,
  count,
  description,
  covers,
  menu,
}: {
  to: string;
  name: string;
  count: ReactNode;
  description?: string | null;
  covers: RunCover[];
  menu: ReactNode;
}) {
  return (
    <div className="relative flex min-w-0 max-w-[36rem] flex-col has-aria-expanded:z-(--layer-overlay)">
      {/* its own layer, so the link stretched over the run stays above the covers */}
      <span aria-hidden="true" className="relative z-0 flex">
        {PLACES.slice(0, covers.length).map((place) => (
          <span
            key={place}
            className="relative w-[28%] not-first:-ms-[4%]"
            style={{ zIndex: PLACES.length - place }}
          >
            <Cover
              coverId={covers[place]?.id ?? null}
              title={covers[place]?.title ?? ''}
              size="lg"
              className="outline-2 outline-bg"
            />
          </span>
        ))}
        {covers.length === 0 ? <span className="aspect-[2/3] w-[28%] rounded-cover bg-surface-sunk" /> : null}
      </span>
      <div className="mt-3 flex items-start gap-2">
        {/* one link, stretched over the whole run; the menu stays above it */}
        <Link
          to={to}
          className="flex min-w-0 flex-1 flex-col text-text no-underline after:absolute after:inset-0"
        >
          <span dir="auto" className="os-title line-clamp-1 text-lead font-semibold">
            {name}
          </span>
          <span className="min-h-[1lh] text-small text-text-muted tabular-nums">{count}</span>
          {description ? (
            <span dir="auto" className="os-title line-clamp-1 text-small text-text-muted">
              {description}
            </span>
          ) : null}
        </Link>
        <span className="relative z-(--layer-sticky) -me-2 has-aria-expanded:z-(--layer-overlay)">
          {menu}
        </span>
      </div>
    </div>
  );
}
