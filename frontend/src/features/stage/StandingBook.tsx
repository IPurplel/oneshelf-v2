import type { ReactNode } from 'react';
import { cx } from '../../lib/cx';

/** Beside a cover the column is narrow: a title longer than this (in characters) takes the next size down on a phone
 * instead of losing its last words. */
const LONG_TITLE = 30;

export const standingTitle = (title: string) =>
  cx(title.length > LONG_TITLE ? 'text-title-3' : 'text-title-2', 'sm:text-title-1');

/** One book on a phone or tablet stage: its words and what to do at the start, its cover at the end, standing on the
 * stage's lower edge. `compact` (under Discover's sites) is the smaller one. */
export function StandingBook({
  cover,
  children,
  action,
  footer,
  compact = false,
}: {
  cover: ReactNode;
  children: ReactNode;
  action: ReactNode;
  /** a line across the whole stage under the book */
  footer?: ReactNode;
  compact?: boolean;
}) {
  return (
    <div
      className={cx(
        'grid grid-cols-[minmax(0,1fr)_auto] grid-rows-[1fr_auto] gap-x-4 sm:gap-x-7',
        // very large text: the cover first, the words under it
        'large-text:flex large-text:flex-col large-text:gap-y-3',
        compact ? 'pt-3' : 'pt-4',
      )}
    >
      <div
        className={cx(
          'flex min-w-0 flex-col items-start',
          compact ? 'justify-center gap-1 sm:gap-2' : 'justify-end gap-2 sm:gap-3',
        )}
      >
        {children}
      </div>
      <div
        className={cx(
          'col-start-2 row-span-2 row-start-1 self-end large-text:order-first large-text:self-start',
          compact ? 'w-24 sm:w-40' : 'w-28 sm:w-44 md:w-52',
        )}
      >
        {cover}
      </div>
      <div
        className={cx(
          'flex min-w-0 flex-wrap items-center gap-3',
          compact ? 'pt-2 pb-3' : 'pt-3 pb-4 sm:pb-6',
        )}
      >
        {action}
      </div>
      {footer ? <div className="col-span-2 flex min-w-0 pb-3">{footer}</div> : null}
    </div>
  );
}
