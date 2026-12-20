import type { ReactNode } from 'react';
import { useT } from '../i18n';
import { cx } from '../lib/cx';

type Tone = 'count' | 'new';

interface BadgeProps {
  /** `count`: ink chip, a number ("99+" above 99), used on the nav. `new`: accent chip with short text, used on tiles. */
  tone: Tone;
  /** hidden at 0 or below, in both tones */
  count: number;
  /** the `new` tone's visible short text ("12 new"); the `count` tone shows the number */
  children?: ReactNode;
  className?: string;
}

const TONES: Record<Tone, string> = {
  count: 'min-w-5 bg-text text-bg tabular-nums',
  new: 'bg-accent text-on-accent',
};

/** One small chip, two tones (DESIGN §13). Flat, one line, never truncated; decorative: the caller names the count. */
export function Badge({ tone, count, children, className }: BadgeProps) {
  const { formatNumber } = useT();
  if (count <= 0) return null;
  return (
    <span
      aria-hidden="true"
      // a count is a number, not text: never let the RTL paragraph move the "+" (DESIGN S-12)
      dir={tone === 'count' ? 'ltr' : undefined}
      className={cx(
        'inline-flex items-center justify-center whitespace-nowrap rounded-control px-1.5 text-caption font-medium',
        TONES[tone],
        className,
      )}
    >
      {tone === 'count' ? (count > 99 ? `${formatNumber(99)}+` : formatNumber(count)) : children}
    </span>
  );
}
