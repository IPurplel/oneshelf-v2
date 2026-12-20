import type { LucideIcon } from 'lucide-react';
import type { AnchorHTMLAttributes, ButtonHTMLAttributes, ReactNode, Ref } from 'react';
import { Link, type LinkProps } from 'react-router';
import { cx } from '../../lib/cx';

const ICON_BUTTON =
  'inline-flex size-11 pointer-coarse:size-12 pointer-coarse:sm:size-14 shrink-0 items-center justify-center rounded-control text-reader-chrome-text ' +
  'transition-colors duration-(--dur-fast) ease-standard hover:bg-reader-chrome-muted/25 ' +
  'active:bg-reader-chrome-muted/40 disabled:cursor-not-allowed disabled:opacity-40';

interface IconProps {
  label: string;
  icon: LucideIcon;
  /** flip in RTL layouts: chevrons for "back" follow the UI direction (DESIGN §8.2) */
  mirrorInRtl?: boolean;
}

/** Chrome icon button: reader tokens only, 24 px glyph in a 44 px target, accessible name required. */
export function ChromeIconButton({
  label,
  icon: Icon,
  mirrorInRtl,
  className,
  ...rest
}: IconProps & Omit<ButtonHTMLAttributes<HTMLButtonElement>, 'aria-label' | 'children'>) {
  return (
    <button type="button" aria-label={label} title={label} className={cx(ICON_BUTTON, className)} {...rest}>
      <Icon
        aria-hidden="true"
        size={24}
        strokeWidth={1.75}
        className={cx(mirrorInRtl && 'rtl:-scale-x-100')}
      />
    </button>
  );
}

export function ChromeIconLink({
  label,
  icon: Icon,
  mirrorInRtl,
  className,
  ...rest
}: IconProps & Omit<LinkProps, 'aria-label' | 'children'>) {
  return (
    <Link aria-label={label} title={label} className={cx(ICON_BUTTON, className)} {...rest}>
      <Icon
        aria-hidden="true"
        size={24}
        strokeWidth={1.75}
        className={cx(mirrorInRtl && 'rtl:-scale-x-100')}
      />
    </Link>
  );
}

const TEXT_BUTTON =
  'inline-flex min-h-11 pointer-coarse:min-h-12 pointer-coarse:sm:min-h-14 items-center justify-center gap-2 rounded-control px-4 text-body font-medium ' +
  'transition-colors duration-(--dur-fast) ease-standard disabled:cursor-not-allowed disabled:opacity-60';
const VARIANT = {
  primary: 'bg-reader-chrome-accent text-reader-chrome-bg hover:opacity-90',
  secondary:
    'border border-reader-chrome-muted bg-transparent text-reader-chrome-text hover:bg-reader-chrome-muted/25',
} as const;

export function ChromeButton({
  variant = 'secondary',
  className,
  children,
  ref,
  ...rest
}: {
  variant?: keyof typeof VARIANT;
  children: ReactNode;
  ref?: Ref<HTMLButtonElement>;
} & ButtonHTMLAttributes<HTMLButtonElement>) {
  return (
    <button ref={ref} type="button" className={cx(TEXT_BUTTON, VARIANT[variant], className)} {...rest}>
      {children}
    </button>
  );
}

export function ChromeLink({
  variant = 'secondary',
  className,
  children,
  ref,
  ...rest
}: { variant?: keyof typeof VARIANT; ref?: Ref<HTMLAnchorElement> } & LinkProps) {
  return (
    <Link ref={ref} className={cx(TEXT_BUTTON, VARIANT[variant], className)} {...rest}>
      {children}
    </Link>
  );
}

/** A link that leaves the app (publisher's site): new tab, no referrer. */
export function ChromeAnchor({
  variant = 'secondary',
  className,
  children,
  ...rest
}: { variant?: keyof typeof VARIANT; children: ReactNode } & AnchorHTMLAttributes<HTMLAnchorElement>) {
  return (
    <a
      target="_blank"
      rel="noopener noreferrer"
      className={cx(TEXT_BUTTON, VARIANT[variant], className)}
      {...rest}
    >
      {children}
    </a>
  );
}
