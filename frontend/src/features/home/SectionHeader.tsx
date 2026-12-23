import type { ReactNode } from 'react';
import { useT } from '../../i18n';

/** Title, muted count and an optional "all" link on one line at inline-end, a hairline under (DESIGN §7 Home). */
export function SectionHeader({
  id,
  title,
  count,
  action,
}: {
  id: string;
  title: string;
  count?: number;
  action?: ReactNode;
}) {
  const { formatNumber } = useT();
  return (
    <div className="flex items-baseline gap-2 border-b border-border pb-2">
      <h2 id={id} className="min-w-0 text-title-3 font-semibold">
        {title}
      </h2>
      {count !== undefined ? (
        <span className="text-small text-text-muted">
          <bdi>{formatNumber(count)}</bdi>
        </span>
      ) : null}
      {action ? <span className="ms-auto shrink-0 whitespace-nowrap text-small">{action}</span> : null}
    </div>
  );
}
