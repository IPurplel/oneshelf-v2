import { Search, X } from 'lucide-react';
import type { InputHTMLAttributes, Ref } from 'react';
import { cx } from '../lib/cx';
import { IconButton } from './IconButton';

interface SearchFieldProps
  extends Omit<InputHTMLAttributes<HTMLInputElement>, 'onChange' | 'value' | 'type' | 'size'> {
  /** the accessible name; the placeholder says the same thing in the field while it is empty */
  label: string;
  value: string;
  onChange: (value: string) => void;
  clearLabel: string;
  onClear?: () => void;
  ref?: Ref<HTMLInputElement>;
}

/** The one search box: a fill with the search icon, no outline and no separate label, because the icon and the words in it
 * already say what it is (the only exception to S-15). */
export function SearchField({
  label,
  value,
  onChange,
  clearLabel,
  onClear,
  className,
  placeholder,
  ref,
  ...rest
}: SearchFieldProps) {
  return (
    <div data-search-field className={cx('relative min-w-0', className)}>
      <span className="pointer-events-none absolute inset-y-0 start-3 flex items-center text-text-muted">
        <Search aria-hidden="true" size={20} strokeWidth={1.75} />
      </span>
      <input
        ref={ref}
        type="text"
        inputMode="search"
        enterKeyHint="search"
        autoComplete="off"
        aria-label={label}
        placeholder={placeholder ?? label}
        value={value}
        onChange={(event) => onChange(event.target.value)}
        className="min-h-12 w-full rounded-control bg-fill ps-10 pe-11 text-body placeholder:text-text-muted placeholder:opacity-100"
        {...rest}
      />
      {value ? (
        <span className="absolute inset-y-0 end-0.5 flex items-center">
          <IconButton
            label={clearLabel}
            icon={X}
            tipAtEnd
            onClick={(event) => {
              // this button goes away with the words: the field takes the focus
              event.currentTarget.closest('[data-search-field]')?.querySelector('input')?.focus();
              if (onClear) onClear();
              else onChange('');
            }}
          />
        </span>
      ) : null}
    </div>
  );
}
