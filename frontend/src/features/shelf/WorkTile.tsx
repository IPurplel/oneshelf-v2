import { type MouseEvent, type ReactNode, useEffect, useState } from 'react';
import { Link } from 'react-router';
import { Cover } from '../../components/Cover';
import { ProgressLine } from '../../components/ProgressLine';
import { useT } from '../../i18n';
import { cx } from '../../lib/cx';
import { coverTransitionStyle } from '../../lib/viewTransition';
import { NewBadge } from '../follows/NewBadge';

interface WorkTileProps {
  /** a link target; omit it and pass `onOpen` for a tile that runs an action (resolve, then open) */
  to?: string;
  onOpen?: () => void;
  title: string;
  coverId: string | null;
  /** muted caption under the title ("Ch. 12", "3 of 40 read") */
  caption?: ReactNode;
  /** 0..1: draws the 2 px progress line */
  fraction?: number | null;
  progressLabel?: string;
  /** the bookmark ribbon: a work in progress (DESIGN §7 Home) */
  ribbon?: boolean;
  /** followed work with unread new chapters: a badge on the cover's end-bottom corner */
  newUnits?: number;
  className?: string;
  /** sits beside the title (the ⋯ menu button) */
  action?: ReactNode;
}

/** A cover on the page with its title under it, as in a printed index: 2 px radius, hairline, no shadow (S-4). */
export function WorkTile({
  to,
  onOpen,
  title,
  coverId,
  caption,
  fraction,
  progressLabel,
  ribbon,
  newUnits,
  className,
  action,
}: WorkTileProps) {
  const { tn } = useT();
  // The shared cover (DESIGN §6.1): named only while this tile is being opened, so the grid never has two.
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
  const tileClass = 'flex min-w-0 flex-col gap-2 text-text no-underline';
  const body = (
    <>
      <span className="flex flex-col">
        <span className="relative block">
          <span aria-hidden="true" className="block" style={coverTransitionStyle(opening)}>
            {coverId ? (
              <Cover coverId={coverId} title={title} size="lg" className="os-lift os-press" />
            ) : (
              <TitleCover title={title} />
            )}
            {ribbon ? (
              <span className={cx('absolute top-0 h-4 w-1.5 bg-accent', action ? 'start-2' : 'end-2')} />
            ) : null}
          </span>
          {newUnits ? (
            <span className="absolute end-1 bottom-1 start-1 flex justify-end">
              <NewBadge count={newUnits} />
            </span>
          ) : null}
        </span>
        {fraction !== null && fraction !== undefined ? (
          <ProgressLine value={fraction} label={progressLabel ?? title} className="mt-1" />
        ) : null}
      </span>
      <span className="line-clamp-2 font-read text-body font-medium">
        <bdi>{title}</bdi>
      </span>
      {newUnits ? <span className="sr-only">{tn('follows.badge.new', newUnits)}</span> : null}
      {caption ? <span className="text-caption text-text-muted">{caption}</span> : null}
    </>
  );
  return (
    <div className={cx('group/tile relative flex min-w-0 flex-col gap-2', className)}>
      {to ? (
        <Link to={to} viewTransition onClick={nameCover} className={tileClass}>
          {body}
        </Link>
      ) : (
        <button type="button" onClick={onOpen} className={cx(tileClass, 'text-start')}>
          {body}
        </button>
      )}
      {action ? (
        // on its own small surface inside the full-size target, so it reads on any cover; with a mouse it waits for the pointer or the keyboard
        <div className="absolute end-0 top-0 before:absolute before:inset-2 before:rounded-control before:bg-surface pointer-fine:not-group-hover/tile:not-focus-within:not-has-aria-expanded:opacity-0">
          {action}
        </div>
      ) : null}
    </div>
  );
}

/** A work with no cover image: a printed title page, not an icon. The title in the reading face at the top, a rule
 * under it, on the sunk surface with a strong hairline so the block holds its own against the page in both themes. */
function TitleCover({ title }: { title: string }) {
  return (
    <div
      role="img"
      aria-label={title}
      className="os-lift os-press flex aspect-[2/3] w-full flex-col gap-3 overflow-hidden rounded-cover border border-border-strong bg-surface-sunk p-3 text-start"
    >
      <span aria-hidden="true" className="line-clamp-5 font-read text-lead font-semibold text-text">
        <bdi>{title}</bdi>
      </span>
      <span aria-hidden="true" className="h-px w-8 bg-border-strong" />
    </div>
  );
}
