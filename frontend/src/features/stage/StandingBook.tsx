import type { ReactNode } from 'react';
import { cx } from '../../lib/cx';

/** One book on a phone or tablet stage: its words, and its cover standing on the stage's lower edge. On a phone the cover
 * stands under the words, from a tablet up beside them (`compact`: beside them at every width, and smaller). */
export function StandingBook({
  cover,
  children,
  compact = false,
}: {
  cover: ReactNode;
  children: ReactNode;
  compact?: boolean;
}) {
  return (
    <div
      className={cx(
        'flex pt-4',
        compact
          ? 'flex-row-reverse items-end gap-4 sm:gap-6'
          : 'flex-col gap-5 sm:flex-row-reverse sm:items-end sm:gap-7',
      )}
    >
      <div
        className={cx(
          'flex min-w-0 flex-col items-start gap-3 sm:flex-1',
          compact ? 'flex-1 pb-4' : 'sm:pb-6',
        )}
      >
        {children}
      </div>
      <div
        className={cx(
          'shrink-0',
          compact ? 'w-28 sm:w-40' : 'w-[min(46vw,11rem)] self-center sm:w-56 sm:self-end md:w-64',
        )}
      >
        {cover}
      </div>
    </div>
  );
}
