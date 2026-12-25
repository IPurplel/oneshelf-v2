import type { ReactNode } from 'react';
import { useT } from '../../i18n';

/** Title, muted count and an optional "all" link on one line at inline-end, a hairline under; on a desktop bigger, with
 * the row's arrows after the link and no hairline (DESIGN §7 Home). */
export function SectionHeader({
  id,
  title,
  count,
  action,
  arrows,
}: {
  id: string;
  title: string;
  count?: number;
  action?: ReactNode;
  /** RowArrows of a row that scrolls sideways (desktop) */
  arrows?: ReactNode;
}) {
  const { formatNumber } = useT();
  return (
    <div className="flex items-baseline gap-2 border-b border-border pb-2 lg:min-h-11 lg:items-center lg:gap-3 lg:border-0 lg:pb-0">
      <h2 id={id} className="min-w-0 text-title-3 font-semibold lg:text-title-2">
        {title}
      </h2>
      {count !== undefined ? (
        <span className="text-small text-text-muted">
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
