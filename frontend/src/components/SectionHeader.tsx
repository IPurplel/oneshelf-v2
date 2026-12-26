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
  className,
}: {
  id: string;
  title: ReactNode;
  count?: number;
  action?: ReactNode;
  /** RowArrows of a row that scrolls sideways (desktop) */
  arrows?: ReactNode;
  className?: string;
}) {
  const { formatNumber } = useT();
  return (
    <div className={cx('flex min-h-11 items-center gap-2 lg:gap-3', className)}>
      <h2 id={id} className="min-w-0 text-title-3 font-semibold lg:text-title-2">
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
