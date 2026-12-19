import type { LucideIcon } from 'lucide-react';
import type { ButtonHTMLAttributes, MouseEvent, Ref } from 'react';
import { cx } from '../lib/cx';
import { Spinner } from './Spinner';

export type ButtonVariant = 'primary' | 'secondary' | 'quiet' | 'danger';
export type ButtonSize = 'md' | 'sm';

export interface ButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  /** primary: the one accent action of a view. secondary: outline. quiet: text only. danger: destructive. */
  variant?: ButtonVariant;
  /** md 44 px; sm 36 px is for desktop only (DESIGN §13) */
  size?: ButtonSize;
  /** keeps the label, shows the inline spinner, ignores clicks */
  loading?: boolean;
  icon?: LucideIcon;
  ref?: Ref<HTMLButtonElement>;
}

const VARIANT: Record<ButtonVariant, string> = {
  primary: 'bg-accent text-on-accent hover:bg-accent/90 active:bg-accent/80',
  secondary: 'border border-border-strong bg-transparent text-text hover:bg-surface-sunk active:bg-border',
  quiet: 'bg-transparent text-text hover:bg-surface-sunk active:bg-border',
  danger: 'bg-danger text-on-accent hover:bg-danger/90 active:bg-danger/80',
};
const SIZE: Record<ButtonSize, string> = {
  md: 'min-h-11 px-4 text-body',
  sm: 'min-h-9 px-3 text-small',
};

export function Button({
  variant = 'secondary',
  size = 'md',
  loading = false,
  icon: Icon,
  className,
  children,
  disabled,
  type = 'button',
  onClick,
  ref,
  ...rest
}: ButtonProps) {
  const handleClick = (event: MouseEvent<HTMLButtonElement>) => {
    if (loading) {
      event.preventDefault();
      return;
    }
    onClick?.(event);
  };
  return (
    <button
      ref={ref}
      type={type}
      disabled={disabled}
      aria-busy={loading || undefined}
      aria-disabled={loading || undefined}
      onClick={handleClick}
      className={cx(
        'inline-flex items-center justify-center gap-2 rounded-control font-medium',
        'transition-colors duration-(--dur-fast) ease-standard',
        'disabled:cursor-not-allowed disabled:opacity-50',
        VARIANT[variant],
        SIZE[size],
        className,
      )}
      {...rest}
    >
      {loading ? (
        <Spinner decorative />
      ) : Icon ? (
        <Icon aria-hidden="true" size={20} strokeWidth={1.75} />
      ) : null}
      {children}
    </button>
  );
}
