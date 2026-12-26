import type { ReactNode } from 'react';
import { Link } from 'react-router';
import { Cover } from '../../components/Cover';

export interface RunCover {
  id: string | null;
  title: string;
}

/** How many shelves sit side by side: the list of collections and of smart shelves. */
export const RUN_GRID =
  'm-0 grid list-none grid-cols-1 gap-x-8 gap-y-6 p-0 md:grid-cols-2 xl:grid-cols-3 min-[110rem]:grid-cols-4';

/** A shelf seen as a whole: up to four of its covers standing on a board, its name and count under it, and its menu at the
 * end of the name. Four places always, so shelves of one row line up and an empty one is an empty board. */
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
    <div className="relative flex min-w-0 flex-col has-aria-expanded:z-(--layer-overlay)">
      <span aria-hidden="true" className="grid grid-cols-4 items-end gap-2 px-2">
        {[0, 1, 2, 3].map((place) => {
          const cover = covers[place];
          return cover ? (
            <Cover key={place} coverId={cover.id} title={cover.title} size="lg" className="border-b-0" />
          ) : (
            <span key={place} className="aspect-[2/3]" />
          );
        })}
      </span>
      <span aria-hidden="true" className="os-plank" />
      <div className="mt-2 flex items-start gap-2">
        {/* one link, stretched over the whole shelf; the menu stays above it */}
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
