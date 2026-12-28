import type { LucideIcon } from 'lucide-react';
import type { AnchorHTMLAttributes, ButtonHTMLAttributes, ReactNode, Ref } from 'react';
import { Link, type LinkProps } from 'react-router';
import { cx } from '../../lib/cx';

/** What every control on the black chrome does under a pointer and under a finger. */
const PRESS = 'os-press hover:bg-reader-chrome-muted/25 active:bg-reader-chrome-muted/40';
const DISABLED = 'disabled:cursor-not-allowed disabled:opacity-40';

const ICON_BUTTON =
  'inline-flex size-11 pointer-coarse:size-12 pointer-coarse:sm:size-14 shrink-0 items-center justify-center rounded-control text-reader-chrome-text';

interface IconProps {
  label: string;
  icon: LucideIcon;
  /** flip in RTL layouts: chevrons for "back" follow the UI direction (DESIGN §8.2) */
  mirrorInRtl?: boolean;
  /** a short word with the glyph (the bottom bar); part of the accessible name, which says it in full */
  caption?: string;
}

/** A bar tool: glyph over its word on a phone, sharing the row's width so one thumb reaches all of them; beside it on a
 * desktop, where the bar should be no taller than it needs. */
const TOOL =
  'flex min-h-14 min-w-0 flex-1 flex-col items-center gap-0.5 rounded-control pt-2 pb-1 text-caption text-reader-chrome-text ' +
  'lg:min-h-11 lg:flex-none lg:flex-row lg:justify-center lg:gap-2 lg:px-4 lg:py-0 lg:text-small';

/** Chrome icon button: reader tokens only, 24 px glyph in a 44 px target, accessible name required. */
export function ChromeIconButton({
  label,
  icon: Icon,
  mirrorInRtl,
  caption,
  className,
  ...rest
}: IconProps & Omit<ButtonHTMLAttributes<HTMLButtonElement>, 'aria-label' | 'children'>) {
  return (
    <button
      type="button"
      aria-label={label}
      title={label}
      className={cx(caption ? TOOL : ICON_BUTTON, PRESS, DISABLED, className)}
      {...rest}
    >
      <Icon
        aria-hidden="true"
        size={24}
        strokeWidth={1.75}
        className={cx('shrink-0', mirrorInRtl && 'rtl:-scale-x-100')}
      />
      {caption ? <span className="line-clamp-2 max-w-full text-center">{caption}</span> : null}
    </button>
  );
}

/** A step to the chapter or section before or after: its words in full, the chevron on the outer side. */
export function ChromeStepButton({
  label,
  icon: Icon,
  iconAtEnd = false,
  className,
  ...rest
}: { label: string; icon: LucideIcon; iconAtEnd?: boolean } & Omit<
  ButtonHTMLAttributes<HTMLButtonElement>,
  'aria-label' | 'children'
>) {
  const icon = <Icon aria-hidden="true" size={20} strokeWidth={1.75} className="shrink-0" />;
  return (
    <button
      type="button"
      aria-label={label}
      title={label}
      className={cx(
        'inline-flex min-h-11 pointer-coarse:min-h-12 items-center gap-1 rounded-control px-1 text-caption text-reader-chrome-text lg:px-3 lg:text-small',
        PRESS,
        DISABLED,
        className,
      )}
      {...rest}
    >
      {iconAtEnd ? null : icon}
      <span className="line-clamp-2">{label}</span>
      {iconAtEnd ? icon : null}
    </button>
  );
}

const TEXT_BUTTON =
  'os-press inline-flex min-h-11 pointer-coarse:min-h-12 pointer-coarse:sm:min-h-14 items-center justify-center gap-2 rounded-control px-4 text-body font-medium no-underline ' +
  'disabled:cursor-not-allowed disabled:opacity-60';
const VARIANT = {
  primary: 'bg-reader-chrome-accent text-reader-chrome-bg hover:opacity-90',
  secondary:
    'border border-reader-chrome-muted bg-transparent text-reader-chrome-text hover:bg-reader-chrome-muted/25',
  quiet: 'bg-transparent text-reader-chrome-text hover:bg-reader-chrome-muted/25',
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
