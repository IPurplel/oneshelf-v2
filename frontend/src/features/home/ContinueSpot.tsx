import type { ReactNode } from 'react';
import { Link } from 'react-router';
import { Cover } from '../../components/Cover';
import { useT } from '../../i18n';
import { NewBadge } from '../follows/NewBadge';
import { useOpeningCover } from './continueItem';

/** A Continue item on a desktop: the book standing on the board with its label beside it, so the row is half as tall as
 * a row of covers with their titles underneath. The board under both is how far it is read. */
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
  const { tn, formatPercent } = useT();
  const opening = useOpeningCover();
  const read = fraction === null ? null : Math.min(1, Math.max(0, fraction));
  return (
    <Link to={to} viewTransition onClick={opening.onClick} className="flex flex-col text-text no-underline">
      <span className="flex items-end gap-3">
        <span aria-hidden="true" className="block w-22 shrink-0">
          <Cover
            coverId={coverId}
            title={title}
            size="lg"
            lift
            className="rounded-b-none border-b-0"
            {...opening.cover}
          />
        </span>
        <span className="flex min-w-0 flex-1 flex-col items-start gap-1 pb-3">
          <span dir="auto" className="os-title line-clamp-2 font-read text-lead font-semibold">
            {title}
          </span>
          <span className="text-small text-text-muted">{caption}</span>
          {newUnits ? (
            <>
              <span className="sr-only">{tn('follows.badge.new', newUnits)}</span>
              <NewBadge count={newUnits} />
            </>
          ) : null}
        </span>
      </span>
      {read === null ? (
        <span aria-hidden="true" className="os-plank" />
      ) : (
        <span
          role="progressbar"
          aria-label={progressLabel}
          aria-valuemin={0}
          aria-valuemax={100}
          aria-valuenow={Math.round(read * 100)}
          aria-valuetext={formatPercent(read)}
          className="os-plank"
        >
          <span
            className="absolute inset-0 bg-accent"
            style={{ transform: `scaleX(${read})`, transformOrigin: 'calc(50% - 50% * var(--dir-sign))' }}
          />
        </span>
      )}
    </Link>
  );
}
