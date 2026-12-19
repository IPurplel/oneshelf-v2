import { useState } from 'react';
import { coverUrl } from '../api/client';
import { cx } from '../lib/cx';

export type CoverSize = 'sm' | 'md' | 'lg';
interface CoverProps {
  coverId: string | null;
  title: string;
  /** sm 56 px (lists), md 112 px (work header), lg fills its parent (grids, the desktop work column) */
  size: CoverSize;
  className?: string;
}

const WIDTH: Record<CoverSize, string> = { sm: 'w-14', md: 'w-28', lg: 'w-full' };
const TEXT: Record<CoverSize, string> = { sm: 'text-caption', md: 'text-small', lg: 'text-body' };

/** Always a 2:3 box so nothing jumps. A missing image draws the title in the reading face (DESIGN §13), not an icon. */
export function Cover({ coverId, title, size, className }: CoverProps) {
  const [failed, setFailed] = useState(false);
  const box = cx(
    'aspect-[2/3] shrink-0 overflow-hidden rounded-cover border border-border',
    WIDTH[size],
    className,
  );
  if (!coverId || failed) {
    return (
      <div
        role="img"
        aria-label={title}
        className={cx(
          box,
          'flex items-center justify-center bg-surface-sunk p-2 text-center font-read font-medium text-text',
          TEXT[size],
        )}
      >
        <span aria-hidden="true" className="line-clamp-5">
          <bdi>{title}</bdi>
        </span>
      </div>
    );
  }
  return (
    <div className={cx(box, 'bg-surface-sunk')}>
      <img
        src={coverUrl(coverId)}
        alt={title}
        loading="lazy"
        decoding="async"
        draggable={false}
        onError={() => setFailed(true)}
        className="size-full object-cover"
      />
    </div>
  );
}
