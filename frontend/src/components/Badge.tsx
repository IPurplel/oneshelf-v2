import { type ReactNode, useEffect, useRef, useState } from 'react';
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
  const previous = useRef(count);
  const [popping, setPopping] = useState(false);
  const chip = useRef<HTMLSpanElement>(null);
  // a rising count bumps once (DESIGN §6.1); never on first render, never when it falls
  useEffect(() => {
    if (tone === 'count' && count > previous.current && previous.current > 0) setPopping(true);
    previous.current = count;
  }, [count, tone]);
  // native listener: removes the class once the bump is over so the next rise can play it again
  useEffect(() => {
    const el = chip.current;
    if (!popping || !el) return;
    const done = () => setPopping(false);
    el.addEventListener('animationend', done, { once: true });
    return () => el.removeEventListener('animationend', done);
  }, [popping]);
  if (count <= 0) return null;
  return (
    <span
      aria-hidden="true"
      ref={chip}
      // a count is a number, not text: never let the RTL paragraph move the "+" (DESIGN S-12)
      dir={tone === 'count' ? 'ltr' : undefined}
      className={cx(
        'inline-flex items-center justify-center whitespace-nowrap rounded-control px-1.5 text-caption font-medium',
        TONES[tone],
        popping && 'os-pop',
        className,
      )}
    >
      {tone === 'count' ? (count > 99 ? `${formatNumber(99)}+` : formatNumber(count)) : children}
    </span>
  );
}
