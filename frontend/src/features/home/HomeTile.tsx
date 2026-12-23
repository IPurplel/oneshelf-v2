import type { ReactNode } from 'react';
import { Link } from 'react-router';
import { Cover } from '../../components/Cover';
import { ProgressLine } from '../../components/ProgressLine';
import { cx } from '../../lib/cx';
import { NewBadge } from '../follows/NewBadge';

interface HomeTileProps {
  to?: string;
  onOpen?: () => void;
  /** set on pointerdown/click: this cover carries the shared `os-cover` transition name into the next screen */
  onArm?: () => void;
  armed?: boolean;
  title: string;
  coverId: string | null;
  caption?: ReactNode;
  fraction?: number | null;
  progressLabel?: string;
  ribbon?: boolean;
  newUnits?: number;
  newLabel?: string;
}

/** The Home row tile: a lifting cover with its title under it (WorkTile's look, plus `lift` and the shared name). */
export function HomeTile({
  to,
  onOpen,
  onArm,
  armed,
  title,
  coverId,
  caption,
  fraction,
  progressLabel,
  ribbon,
  newUnits,
  newLabel,
}: HomeTileProps) {
  const body = (
    <>
      <span className="flex flex-col">
        <span className="relative block">
          <span aria-hidden="true" className="block">
            <Cover
              coverId={coverId}
              title={title}
              size="lg"
              lift
              {...(armed ? { transitionName: 'os-cover' } : {})}
            />
            {ribbon ? <span className="absolute end-2 top-0 h-4 w-1.5 bg-accent" /> : null}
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
      <span dir="auto" className="os-title line-clamp-2 font-read text-body font-medium">
        {title}
      </span>
      {newUnits && newLabel ? <span className="sr-only">{newLabel}</span> : null}
      {caption ? <span className="text-caption text-text-muted">{caption}</span> : null}
    </>
  );
  const tileClass = 'flex min-w-0 flex-col gap-2 text-text no-underline';
  return to ? (
    <Link to={to} viewTransition onPointerDown={onArm} onClick={onArm} className={tileClass}>
      {body}
    </Link>
  ) : (
    <button
      type="button"
      onPointerDown={onArm}
      onClick={onOpen}
      className={cx(tileClass, 'w-full text-start')}
    >
      {body}
    </button>
  );
}
