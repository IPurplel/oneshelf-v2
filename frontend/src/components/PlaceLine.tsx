import type { CSSProperties } from 'react';
import { useT } from '../i18n';
import { cx } from '../lib/cx';

interface PlaceLineProps {
  /** 0..1 of the book or chapter that is read; null when there is nothing to say (a book not begun, a listing) */
  value: number | null | undefined;
  /** the accessible name; required to announce the progress */
  label?: string;
  /** false in a list of chapters, where the ribbon comes in from the side, once */
  ribbon?: boolean;
  className?: string;
}

/**
 * The reading line (DESIGN §1): how far a book is read, along the foot of its cover, with the ribbon at the page reached.
 * It keeps its height when empty, so the titles of a row stay level. A finished book has the whole line and no ribbon.
 * For work in progress on the server (a download, a check) use ProgressLine.
 */
export function PlaceLine({ value, label, ribbon = true, className }: PlaceLineProps) {
  const { formatPercent } = useT();
  if (value === null || value === undefined)
    return <span aria-hidden="true" className={cx('os-place', className)} />;
  const at = Math.min(1, Math.max(0, value));
  return (
    <span
      role="progressbar"
      aria-label={label}
      aria-valuemin={0}
      aria-valuemax={100}
      aria-valuenow={Math.round(at * 100)}
      aria-valuetext={formatPercent(at)}
      data-begun={at > 0 ? '' : undefined}
      style={{ '--at': at } as CSSProperties}
      className={cx('os-place', className)}
    >
      {at > 0 ? <span className="os-place-read" /> : null}
      {ribbon && at > 0 && at < 1 ? <span data-ribbon="" className="os-ribbon" /> : null}
    </span>
  );
}
