import { useT } from '../../i18n';
import { cx } from '../../lib/cx';
import { useFollowSummary } from './useFollowSummary';

/** "{n} new chapters": the accent token only, flat, no glow (DESIGN §2). Renders nothing at 0. */
export function NewBadge({ count, className }: { count: number; className?: string }) {
  const { tn } = useT();
  if (count <= 0) return null;
  return (
    <span
      className={cx(
        'block max-w-full truncate rounded-control bg-accent px-2 py-1 text-caption font-medium text-on-accent',
        className,
      )}
    >
      {tn('follows.badge.new', count)}
    </span>
  );
}

/** One shared E67 query for a whole screen: look a work's new-chapter count up without a hook per tile. */
export function useNewUnitsLookup(): (workId: string) => number {
  const summary = useFollowSummary();
  const works = summary.data?.works ?? [];
  return (workId) => works.find((w) => w.work_id === workId)?.new_units ?? 0;
}
