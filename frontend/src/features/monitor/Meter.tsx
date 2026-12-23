import { cx } from '../../lib/cx';

/** A thin neutral line for how much of a limit is used, like the disks in Settings. The words beside it say the same;
 * at the limit it takes the danger colour, and the row says so in words too. */
export function Meter({ value, limit }: { value: number; limit: number }) {
  const used = limit <= 0 ? 1 : Math.min(1, Math.max(0, value / limit));
  return (
    <div aria-hidden="true" className="h-1 w-full overflow-hidden rounded-round bg-progress-track">
      <div
        className={cx('os-fill h-full w-full', used >= 1 ? 'bg-danger' : 'bg-text-muted')}
        style={{ transform: `scaleX(${used})` }}
      />
    </div>
  );
}
