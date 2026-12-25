import type { ReactNode } from 'react';
import { Link } from 'react-router';
import { Cover } from '../../components/Cover';
import { ProgressLine } from '../../components/ProgressLine';
import { NewBadge } from '../follows/NewBadge';

/** One Continue item on a desktop: a small cover beside its title, where the reader is, and the progress line. */
export function ContinueCard({
  to,
  armed,
  onArm,
  title,
  coverId,
  caption,
  fraction,
  progressLabel,
  newUnits,
  newLabel,
}: {
  to: string;
  armed: boolean;
  onArm: () => void;
  title: string;
  coverId: string | null;
  caption: ReactNode;
  fraction: number | null;
  progressLabel: string;
  newUnits: number;
  newLabel: string;
}) {
  return (
    <Link
      to={to}
      viewTransition
      onPointerDown={onArm}
      onClick={onArm}
      className="os-press flex h-full items-center gap-4 rounded-control bg-surface p-3 text-text no-underline hover:bg-surface-sunk"
    >
      <span aria-hidden="true" className="block w-20 shrink-0">
        <Cover coverId={coverId} title={title} size="lg" {...(armed ? { transitionName: 'os-cover' } : {})} />
      </span>
      <span className="flex min-w-0 flex-1 flex-col gap-1">
        <span dir="auto" className="os-title line-clamp-2 font-read text-lead font-semibold">
          {title}
        </span>
        {newUnits ? (
          <>
            <span className="sr-only">{newLabel}</span>
            <span className="flex">
              <NewBadge count={newUnits} />
            </span>
          </>
        ) : null}
        <span className="text-small text-text-muted">{caption}</span>
        {fraction !== null ? (
          <ProgressLine value={fraction} label={progressLabel} className="mt-2 h-1" />
        ) : null}
      </span>
    </Link>
  );
}
