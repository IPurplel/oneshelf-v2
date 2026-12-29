import type { ReactNode } from 'react';
import { useT } from '../i18n';
import { cx } from '../lib/cx';

/** The name of a section: title, muted count, and at the end its link or button and the row's arrows. */
export function SectionHeader({
  id,
  title,
  count,
  action,
  arrows,
  quiet,
  className,
}: {
  id: string;
  title: ReactNode;
  count?: number;
  action?: ReactNode;
  /** RowArrows of a row that scrolls sideways (desktop) */
  arrows?: ReactNode;
  /** a section that comes after the screen's main one: its name is one size down */
  quiet?: boolean;
  className?: string;
}) {
  const { formatNumber } = useT();
  return (
    <div className={cx('flex min-h-11 flex-wrap items-center gap-x-2 lg:gap-x-3', className)}>
      <h2
        id={id}
        className={cx(
          'min-w-0 font-semibold',
          quiet ? 'text-lead lg:text-title-3' : 'text-title-3 lg:text-title-2',
        )}
      >
        {title}
      </h2>
      {count !== undefined ? (
        <span className="text-small text-text-muted tabular-nums">
          <bdi>{formatNumber(count)}</bdi>
        </span>
      ) : null}
      <span className="ms-auto flex shrink-0 items-center gap-4 whitespace-nowrap text-small">
        {action}
        {arrows}
      </span>
    </div>
  );
}
