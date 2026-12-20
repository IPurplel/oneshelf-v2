import { Badge } from '../../components/Badge';
import { useT } from '../../i18n';
import { useFollowSummary } from './useFollowSummary';

/** The short "{n} new" tile badge (the full phrase is the caller's accessible text). Renders nothing at 0. */
export function NewBadge({ count, className }: { count: number; className?: string }) {
  const { tn } = useT();
  return (
    <Badge tone="new" count={count} className={className}>
      {tn('follows.badge.short', count)}
    </Badge>
  );
}

/** One shared E67 query for a whole screen: look a work's new-chapter count up without a hook per tile. */
export function useNewUnitsLookup(): (workId: string) => number {
  const summary = useFollowSummary();
  const works = summary.data?.works ?? [];
  return (workId) => works.find((w) => w.work_id === workId)?.new_units ?? 0;
}
