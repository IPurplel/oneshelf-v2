import type { LucideIcon } from 'lucide-react';
import type { ButtonHTMLAttributes, Ref } from 'react';
import { cx } from '../../lib/cx';

interface Props extends ButtonHTMLAttributes<HTMLButtonElement> {
  icon: LucideIcon;
  /** draw the glyph filled when pressed (heart, bell) */
  fillable?: boolean;
  /** a filled glyph with a mark inside it (a check): the mark is cut out of the fill, or it would vanish in it */
  marked?: boolean;
  ref?: Ref<HTMLButtonElement>;
}

/**
 * One of the quiet actions under the title: an icon over its word on a phone, beside it on a desktop. Pressed is said by
 * shape and words, never by colour alone: the glyph fills in and the word changes or gains weight.
 */
export function StageAction({ icon: Icon, fillable, marked, children, className, ...rest }: Props) {
  const pressed = rest['aria-pressed'] === true;
  return (
    <button
      type="button"
      className={cx(
        'os-press group flex min-h-14 w-full min-w-0 flex-col items-center gap-1 rounded-control px-1 pt-2 text-caption',
        'transition-colors duration-(--dur-fast) ease-standard hover:bg-fill disabled:opacity-50',
        'lg:min-h-11 lg:w-auto lg:flex-row lg:justify-center lg:gap-2 lg:px-2 lg:py-0 lg:text-small',
        pressed && 'font-semibold',
        className,
      )}
      {...rest}
    >
      <Icon
        aria-hidden="true"
        size={20}
        strokeWidth={1.75}
        fill={pressed && (fillable || marked) ? 'currentColor' : 'none'}
        className={cx('shrink-0', pressed && marked && '[&_path:last-child]:stroke-bg')}
      />
      <span className="max-w-full text-center leading-tight">{children}</span>
    </button>
  );
}
