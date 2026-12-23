import { CircleAlert } from 'lucide-react';
import { type HTMLAttributes, type Ref, useId } from 'react';
import { cx } from '../lib/cx';

interface FieldProps {
  /** visible label above the control (DESIGN S-15: never a placeholder as the label) */
  label: string;
  value: string;
  onChange: (value: string) => void;
  /** textarea instead of a one-line input */
  multiline?: boolean;
  rows?: number;
  /** translated error text; marks the control invalid */
  error?: string | null;
  /** one line of help under the control */
  hint?: string;
  maxLength?: number;
  name?: string;
  required?: boolean;
  disabled?: boolean;
  autoFocus?: boolean;
  /** a password field: never shown, never auto-directed */
  password?: boolean;
  autoComplete?: string;
  /** names for signing in are not sentences */
  plain?: boolean;
  inputMode?: HTMLAttributes<HTMLInputElement>['inputMode'];
  className?: string;
  ref?: Ref<HTMLInputElement & HTMLTextAreaElement>;
}

const CONTROL =
  'w-full rounded-control border border-border-strong bg-surface-sunk px-3 text-body text-text disabled:cursor-not-allowed disabled:opacity-50 aria-invalid:border-danger';

/** Phase-5 component (DESIGN §13): a labelled text input or textarea with hint and error. User text: dir="auto". */
export function Field({
  label,
  value,
  onChange,
  multiline = false,
  rows = 6,
  error,
  hint,
  maxLength,
  name,
  required,
  disabled,
  autoFocus,
  password = false,
  autoComplete,
  plain = false,
  inputMode,
  className,
  ref,
}: FieldProps) {
  const id = useId();
  const hintId = `${id}-hint`;
  const errorId = `${id}-error`;
  const describedBy = [error ? errorId : null, hint ? hintId : null].filter(Boolean).join(' ') || undefined;
  const common = {
    id,
    name,
    value,
    maxLength,
    required,
    disabled,
    autoFocus,
    dir: 'auto' as const,
    'aria-invalid': error ? true : undefined,
    'aria-describedby': describedBy,
  };
  return (
    <div className={cx('flex flex-col gap-1', className)}>
      <label htmlFor={id} className="text-small font-medium text-text">
        {label}
      </label>
      {multiline ? (
        <textarea
          {...common}
          ref={ref}
          rows={rows}
          onChange={(e) => onChange(e.target.value)}
          className={cx(CONTROL, 'py-2 leading-relaxed')}
        />
      ) : (
        <input
          {...common}
          ref={ref}
          type={password ? 'password' : 'text'}
          autoComplete={autoComplete}
          {...(plain ? { autoCapitalize: 'none', autoCorrect: 'off', spellCheck: false } : {})}
          inputMode={inputMode}
          onChange={(e) => onChange(e.target.value)}
          className={cx(CONTROL, 'min-h-11')}
        />
      )}
      {error ? (
        <p id={errorId} className="flex items-center gap-1 text-small text-danger">
          <CircleAlert aria-hidden="true" size={16} strokeWidth={1.75} />
          {error}
        </p>
      ) : null}
      {hint ? (
        <p id={hintId} className="text-small text-text-muted">
          {hint}
        </p>
      ) : null}
    </div>
  );
}
