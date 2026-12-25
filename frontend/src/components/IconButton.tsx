import type { LucideIcon } from 'lucide-react';
import type { ButtonHTMLAttributes, Ref } from 'react';
import { cx } from '../lib/cx';

export interface IconButtonProps
  extends Omit<ButtonHTMLAttributes<HTMLButtonElement>, 'children' | 'aria-label'> {
  /** required: the accessible name, also shown as a tooltip on hover and focus (DESIGN §8.1) */
  label: string;
  icon: LucideIcon;
  /** 20 for UI, 24 for reader chrome */
  iconSize?: 20 | 24;
  /** flip the glyph in RTL (back/forward chevrons, next/previous); never search, clock, check, lock... (DESIGN §8.2) */
  mirrorInRtl?: boolean;
  /** the tooltip ends where the button ends: for a button at the page's edge, where a centred one would widen the page */
  tipAtEnd?: boolean;
  ref?: Ref<HTMLButtonElement>;
}

export function IconButton({
  label,
  icon: Icon,
  iconSize = 20,
  mirrorInRtl = false,
  tipAtEnd = false,
  className,
  type = 'button',
  ref,
  ...rest
}: IconButtonProps) {
  return (
    <button
      ref={ref}
      type={type}
      aria-label={label}
      className={cx(
        'os-press group relative inline-flex size-11 pointer-coarse:min-h-11 pointer-coarse:min-w-11 items-center justify-center rounded-control text-text',
        'transition-colors duration-(--dur-fast) ease-standard',
        'hover:bg-surface-sunk active:bg-border disabled:cursor-not-allowed disabled:opacity-50',
        className,
      )}
      {...rest}
    >
      <Icon
        aria-hidden="true"
        size={iconSize}
        strokeWidth={1.75}
        className={cx(mirrorInRtl && 'rtl:-scale-x-100')}
      />
      <span
        aria-hidden="true"
        className={cx(
          'pointer-events-none absolute top-full z-(--layer-toast) mt-1 w-max max-w-48 rounded-control',
          tipAtEnd ? 'end-0' : 'inset-x-0 mx-auto',
          // display:none while idle: an invisible (opacity/visibility) absolute box still widens the scroll area
          'hidden bg-text px-2 py-1 text-caption text-bg group-hover:block group-focus-visible:block',
          'group-aria-expanded:hidden!', // its menu is open: the label would lie over the first item
        )}
      >
        {label}
      </span>
    </button>
  );
}
