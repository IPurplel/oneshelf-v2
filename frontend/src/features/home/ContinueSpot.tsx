import type { ReactNode } from 'react';
import { Link } from 'react-router';
import { Cover } from '../../components/Cover';
import { PlaceLine } from '../../components/PlaceLine';
import { useT } from '../../i18n';
import { NewBadge } from '../follows/NewBadge';
import { useOpeningCover } from './continueItem';

/** A Continue item on a desktop: a small cover on its reading line, and beside it the title and where the reader is. */
export function ContinueSpot({
  to,
  title,
  coverId,
  caption,
  fraction,
  progressLabel,
  newUnits,
}: {
  to: string;
  title: string;
  coverId: string | null;
  caption: ReactNode;
  fraction: number | null;
  progressLabel: string;
  newUnits: number;
}) {
  const { tn } = useT();
  const opening = useOpeningCover();
  return (
    <Link
      to={to}
      viewTransition
      onClick={opening.onClick}
      className="group/spot flex h-full items-start gap-4 text-text no-underline"
    >
      <span className="flex w-28 shrink-0 flex-col gap-1">
        <span aria-hidden="true" className="block">
          {/* "md": a title standing in for a picture stays small enough for this box */}
          <Cover coverId={coverId} title={title} size="md" lift {...opening.cover} />
        </span>
        <PlaceLine value={fraction} label={progressLabel} />
      </span>
      <span className="flex min-w-0 flex-1 flex-col items-start gap-1 self-center">
        <span
          dir="auto"
          className="os-title line-clamp-3 w-full text-body font-medium underline-offset-3 group-hover/spot:underline"
        >
          {title}
        </span>
        <span className="w-full text-small text-text-muted">{caption}</span>
        {newUnits ? (
          <>
            <span className="sr-only">{tn('follows.badge.new', newUnits)}</span>
            <NewBadge count={newUnits} />
          </>
        ) : null}
      </span>
    </Link>
  );
}
