import type { HTMLAttributes } from 'react';
import { cx } from '../lib/cx';

/** A static block of the real layout (DESIGN §9, S-13): same size as the content, no shimmer; it breathes slowly (DESIGN §6.1). */
export function Skeleton({ className, ...rest }: HTMLAttributes<HTMLDivElement>) {
  return (
    <div
      aria-hidden="true"
      className={cx('os-breathe rounded-control bg-surface-sunk', className)}
      {...rest}
    />
  );
}
