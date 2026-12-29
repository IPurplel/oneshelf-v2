import { cx } from '../lib/cx';

interface ProgressLineProps {
  /** 0..1, or null for indeterminate */
  value: number | null;
  label: string;
  className?: string;
  /** play the fill-once animation on mount; off by default so it never replays in lists or tab switches */
  animate?: boolean;
}

/** Work the server is doing (a download, a check); a reader's own place is PlaceLine. A 2 px line. Determinate fills from the inline-start edge (transform only, DESIGN §6); a value is always
 * also available as text elsewhere, so the fill is not colour-only information. */
export function ProgressLine({ value, label, className, animate = false }: ProgressLineProps) {
  const fraction = value === null ? null : Math.min(1, Math.max(0, value));
  return (
    <div
      role="progressbar"
      aria-label={label}
      aria-valuemin={0}
      aria-valuemax={100}
      aria-valuenow={fraction === null ? undefined : Math.round(fraction * 100)}
      className={cx('h-0.5 w-full overflow-hidden bg-progress-track', className)}
    >
      {fraction === null ? (
        <div className="os-indeterminate h-full bg-accent" />
      ) : (
        <div
          className={cx(
            animate && 'os-fill',
            'h-full w-full bg-accent transition-transform duration-(--dur-moderate) ease-standard',
          )}
          style={{ transform: `scaleX(${fraction})`, transformOrigin: 'calc(50% - 50% * var(--dir-sign))' }}
        />
      )}
    </div>
  );
}
