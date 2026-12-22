import { useEffect, useState } from 'react';
import { coverUrl } from '../api/client';
import { cx } from '../lib/cx';

export type CoverSize = 'sm' | 'md' | 'lg';
interface CoverProps {
  coverId: string | null;
  title: string;
  /** sm 56 px (lists), md 112 px (work header), lg fills its parent (grids, the desktop work column) */
  size: CoverSize;
  className?: string;
  /** hover/press life (life.css): the cover rises a little under a pointer */
  lift?: boolean;
  /** CSS view-transition-name, set only on the cover being opened so it can travel to the next screen */
  transitionName?: string;
}

const WIDTH: Record<CoverSize, string> = { sm: 'w-14', md: 'w-28', lg: 'w-full' };
const TEXT: Record<CoverSize, string> = { sm: 'text-caption', md: 'text-small', lg: 'text-body' };

/**
 * The server answers a cover it does not have yet with an empty 202 after a moment instead of holding one of the
 * browser's six connections (ARCHITECTURE §8.4a), so an <img> error may only mean "not yet". Ask again after these
 * waits (ms); meanwhile, and for good after the last one, the title stands in.
 */
const RETRY_AFTER = [400, 700, 1000, 1500, 2500, 4000, 6000, 10_000];

/** Always a 2:3 box so nothing jumps. A missing image draws the title in the reading face (DESIGN §13), not an icon. */
export function Cover({ coverId, title, size, className, lift, transitionName }: CoverProps) {
  const [attempt, setAttempt] = useState(0);
  const [waiting, setWaiting] = useState(false);
  const [loaded, setLoaded] = useState(false);
  // biome-ignore lint/correctness/useExhaustiveDependencies: another cover starts from scratch
  useEffect(() => {
    setAttempt(0);
    setWaiting(false);
    setLoaded(false);
  }, [coverId]);
  useEffect(() => {
    if (!waiting) return;
    const wait = RETRY_AFTER[attempt];
    if (wait === undefined) return;
    const id = setTimeout(() => {
      setAttempt(attempt + 1);
      setWaiting(false);
    }, wait);
    return () => clearTimeout(id);
  }, [waiting, attempt]);
  const box = cx(
    'aspect-[2/3] shrink-0 overflow-hidden rounded-cover border border-border',
    WIDTH[size],
    lift && 'os-lift os-press',
    className,
  );
  const style = transitionName ? { viewTransitionName: transitionName } : undefined;
  const standIn = (
    <span aria-hidden="true" className="line-clamp-5">
      <bdi>{title}</bdi>
    </span>
  );
  if (!coverId || waiting) {
    return (
      <div
        role="img"
        aria-label={title}
        style={style}
        className={cx(
          box,
          'flex items-center justify-center bg-surface-sunk p-2 text-center font-read font-medium text-text',
          TEXT[size],
        )}
      >
        {standIn}
      </div>
    );
  }
  const covering = attempt > 0 && !loaded; // asked again: the title stays until the picture is really there
  return (
    <div style={style} className={cx(box, 'relative bg-surface-sunk')}>
      {covering ? (
        <div
          className={cx(
            'absolute inset-0 flex items-center justify-center p-2 text-center font-read font-medium text-text',
            TEXT[size],
          )}
        >
          {standIn}
        </div>
      ) : null}
      <img
        src={coverUrl(coverId)}
        alt={title}
        loading="lazy"
        decoding="async"
        draggable={false}
        onLoad={() => setLoaded(true)}
        onError={() => setWaiting(true)}
        className={cx('size-full object-cover', covering && 'opacity-0')}
      />
    </div>
  );
}
