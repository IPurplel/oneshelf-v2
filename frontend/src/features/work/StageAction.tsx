import type { LucideIcon } from 'lucide-react';
import type { ButtonHTMLAttributes, Ref } from 'react';
import { cx } from '../../lib/cx';

interface Props extends ButtonHTMLAttributes<HTMLButtonElement> {
  icon: LucideIcon;
  /** draw the glyph filled when pressed (heart, bell) */
  fillable?: boolean;
  ref?: Ref<HTMLButtonElement>;
}

/**
 * One of the small actions under the title: an icon over its word on a phone, beside it on a desktop. Pressed is said
 * by shape as well as colour: the glyph stands on a filled tile (and hearts and bells fill in), and the word changes.
 */
export function StageAction({ icon: Icon, fillable, children, className, ...rest }: Props) {
  const pressed = rest['aria-pressed'] === true;
  return (
    <button
      type="button"
      className={cx(
        'os-press group flex min-h-14 w-full min-w-0 flex-col items-center justify-center gap-1 rounded-control px-1 text-caption',
        'transition-colors duration-(--dur-fast) ease-standard hover:bg-fill disabled:opacity-50',
        'lg:min-h-11 lg:w-auto lg:flex-row lg:gap-2 lg:pe-3 lg:ps-1 lg:text-small',
        pressed && 'font-semibold',
        className,
      )}
      {...rest}
    >
      <span
        aria-hidden="true"
        className={cx(
          'flex size-9 shrink-0 items-center justify-center rounded-control',
          pressed && 'bg-text text-bg',
        )}
      >
        <Icon size={20} strokeWidth={1.75} fill={pressed && fillable ? 'currentColor' : 'none'} />
      </span>
      <span className="max-w-full text-center leading-tight">{children}</span>
    </button>
  );
}
