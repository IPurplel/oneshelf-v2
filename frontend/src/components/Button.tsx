import { Check, type LucideIcon } from 'lucide-react';
import type { ButtonHTMLAttributes, MouseEvent, Ref } from 'react';
import { cx } from '../lib/cx';
import { Spinner } from './Spinner';

export type ButtonVariant = 'primary' | 'secondary' | 'quiet' | 'danger';
export type ButtonSize = 'md' | 'sm';

export interface ButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  /** primary: the one accent action of a view. secondary: a quiet fill, ink when pressed. quiet: text only. danger: destructive. */
  variant?: ButtonVariant;
  /** md 44 px; sm 36 px is for fine pointers only; coarse pointers render it as md (DESIGN §13) */
  size?: ButtonSize;
  /** keeps the label, shows the inline spinner, ignores clicks */
  loading?: boolean;
  icon?: LucideIcon;
  /** inline success state (DESIGN §6.1): a check and `successLabel` replace the children, width unchanged */
  success?: boolean;
  successLabel?: string;
  ref?: Ref<HTMLButtonElement>;
}

const VARIANT: Record<ButtonVariant, string> = {
  primary: 'bg-accent text-on-accent hover:bg-accent/90 active:bg-accent/80',
  secondary:
    'bg-fill text-text hover:bg-fill-strong active:bg-fill-strong aria-pressed:bg-text aria-pressed:text-bg',
  quiet: 'bg-transparent text-text hover:bg-fill active:bg-fill-strong',
  danger: 'bg-danger text-on-accent hover:bg-danger/90 active:bg-danger/80',
};
const SIZE: Record<ButtonSize, string> = {
  md: 'min-h-11 px-4 text-body',
  sm: 'min-h-9 px-3 text-small pointer-coarse:min-h-11 pointer-coarse:px-4 pointer-coarse:text-body',
};

export function Button({
  variant = 'secondary',
  size = 'md',
  loading = false,
  icon: Icon,
  success = false,
  successLabel,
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
        'os-press inline-flex items-center justify-center gap-2 rounded-control font-medium',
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
      {successLabel === undefined ? (
        children
      ) : (
        // both labels share one grid cell, so the button keeps the wider one's width
        <span className="inline-grid">
          <span
            className={cx(
              'col-start-1 row-start-1 inline-flex items-center justify-center',
              success && 'invisible',
            )}
            aria-hidden={success || undefined}
          >
            {children}
          </span>
          <span
            aria-live="polite"
            className={cx(
              'col-start-1 row-start-1 inline-flex items-center justify-center gap-2',
              !success && 'invisible',
            )}
          >
            {success ? (
              <>
                <Check aria-hidden="true" size={20} strokeWidth={1.75} />
                {successLabel}
              </>
            ) : null}
          </span>
        </span>
      )}
    </button>
  );
}
