import { type MouseEvent, type ReactNode, useEffect, useState } from 'react';
import { Link } from 'react-router';
import { NewBadge } from '../features/follows/NewBadge';
import { useT } from '../i18n';
import { cx } from '../lib/cx';
import { Cover } from './Cover';

interface BookTileProps {
  /** a link target; omit it and pass `onOpen` for a tile that runs an action (resolve, then open) */
  to?: string;
  onOpen?: () => void;
  title: string;
  coverId: string | null;
  /** muted line under the title ("Ch. 12", the author) */
  caption?: ReactNode;
  /** 0..1: how far it is read, drawn on the board under the cover */
  fraction?: number | null;
  progressLabel?: string;
  /** followed work with unread new chapters: a badge on the cover's end-bottom corner */
  newUnits?: number;
  /** on screen as soon as it is drawn (Cover) */
  first?: boolean;
  /** its picture is not asked for yet (Cover) */
  later?: boolean;
  className?: string;
  /** the ⋯ menu button: with a mouse on the cover's end-top corner; on touch at the end of the label line, under the board,
   * so it hides no cover. The title then keeps two lines there, so the buttons of one row line up. */
  action?: ReactNode;
}

/** A cover standing on the shelf's board with its label under it, as on a library shelf (DESIGN §7 "The shelf"). */
export function BookTile({
  to,
  onOpen,
  title,
  coverId,
  caption,
  fraction,
  progressLabel,
  newUnits,
  first = false,
  later = false,
  className,
  action,
}: BookTileProps) {
  const { tn, formatPercent } = useT();
  // The shared cover (DESIGN §6.1): named only while this tile is being opened, so a page never has two.
  // A modified or non-primary click opens a new tab (no transition) and must not leave the name behind.
  const [opening, setOpening] = useState(false);
  useEffect(() => {
    if (!opening) return;
    const id = setTimeout(() => setOpening(false), 600);
    return () => clearTimeout(id);
  }, [opening]);
  const nameCover = (event: MouseEvent) => {
    if (event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
    setOpening(true);
  };
  const read = fraction === null || fraction === undefined ? null : Math.min(1, Math.max(0, fraction));
  const body = (
    <>
      <span className="relative block">
        <span aria-hidden="true" className="block">
          <Cover
            coverId={coverId}
            title={title}
            size="lg"
            lift
            first={first}
            later={later}
            className="rounded-b-none border-b-0"
            {...(opening ? { transitionName: 'os-cover' } : {})}
          />
        </span>
        {newUnits ? (
          <span className="absolute end-1 bottom-1 start-1 flex justify-end">
            <NewBadge count={newUnits} />
          </span>
        ) : null}
      </span>
      {read === null ? (
        <span aria-hidden="true" className="os-plank" />
      ) : (
        <span
          role="progressbar"
          aria-label={progressLabel ?? title}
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
      <span className="mt-2 flex min-w-0 flex-col gap-0.5">
        <span
          dir="auto"
          className={cx(
            'os-title line-clamp-2 font-read text-body font-medium',
            Boolean(action) && 'not-pointer-fine:min-h-[2lh]',
          )}
        >
          {title}
        </span>
        {newUnits ? <span className="sr-only">{tn('follows.badge.new', newUnits)}</span> : null}
        {caption || action ? (
          // with a button, the line is there even when empty, and on touch ends before it
          <span
            className={cx(
              'line-clamp-1 text-caption text-text-muted lg:text-small',
              Boolean(action) && 'min-h-[1lh] not-pointer-fine:pe-9',
            )}
          >
            {caption}
          </span>
        ) : null}
      </span>
    </>
  );
  const tile = 'flex w-full min-w-0 flex-col text-start text-text no-underline';
  return (
    <div className={cx('group/tile relative min-w-0', className)}>
      {to ? (
        <Link to={to} viewTransition onClick={nameCover} className={tile}>
          {body}
        </Link>
      ) : (
        <button
          type="button"
          onClick={(event) => {
            nameCover(event);
            onOpen?.();
          }}
          className={tile}
        >
          {body}
        </button>
      )}
      {action ? (
        // touch, or no pointer at all: centred on the label's last line. A mouse: on its own small surface in the cover's corner, shown for the
        // pointer or the keyboard, so it reads on any cover
        <div className="absolute -end-2 -bottom-3 not-pointer-fine:[&_button[aria-haspopup]]:text-text-muted pointer-fine:end-0 pointer-fine:top-0 pointer-fine:bottom-auto pointer-fine:before:absolute pointer-fine:before:inset-2 pointer-fine:before:rounded-control pointer-fine:before:bg-surface pointer-fine:not-group-hover/tile:not-focus-within:not-has-aria-expanded:opacity-0">
          {action}
        </div>
      ) : null}
    </div>
  );
}
