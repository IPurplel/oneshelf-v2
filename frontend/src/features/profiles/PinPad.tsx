import { CircleAlert, Delete } from 'lucide-react';
import { type ReactNode, useId } from 'react';
import { useT } from '../../i18n';
import { cx } from '../../lib/cx';
import { normalizeDigits } from '../../lib/digits';

export const PIN_MAX = 8;
export const PIN_MIN = 4;

/** Digits only, ASCII, at most 8 (Arabic-Indic digits typed or pasted are normalised, DESIGN §8.3). */
export const cleanPin = (raw: string): string => normalizeDigits(raw).replace(/\D/g, '').slice(0, PIN_MAX);

interface PinFieldProps {
  /** visible label above the dots (DESIGN S-15) */
  label: string;
  value: string;
  onChange: (value: string) => void;
  onSubmit?: () => void;
  onFocus?: () => void;
  disabled?: boolean;
  error?: string | null;
  hint?: string;
  autoFocus?: boolean;
  /** the keypad types into this one (setup has two) */
  active?: boolean;
  /** Setup only: a field beside other fields. */
  id?: string;
}

/**
 * Masked dots over a real `<input type=password inputmode=numeric>`: a hardware keyboard, paste and password
 * managers work, the dots are the visible face of it. The PIN lives only in the parent's state (plan P4).
 */
export function PinField({
  label,
  value,
  onChange,
  onSubmit,
  onFocus,
  disabled,
  error,
  hint,
  autoFocus,
  active = false,
  id,
}: PinFieldProps) {
  const auto = useId();
  const inputId = id ?? auto;
  const noteId = `${inputId}-note`;
  const slots = Math.max(PIN_MIN, value.length);
  return (
    <div className="flex flex-col gap-2">
      <label htmlFor={inputId} className="text-small font-medium text-text">
        {label}
      </label>
      <div className="relative">
        <input
          id={inputId}
          type="password"
          inputMode="numeric"
          autoComplete="off"
          maxLength={PIN_MAX * 2}
          value={value}
          disabled={disabled}
          // biome-ignore lint/a11y/noAutofocus: the PIN dialog exists to type a PIN
          autoFocus={autoFocus}
          aria-invalid={error ? true : undefined}
          aria-describedby={error || hint ? noteId : undefined}
          onFocus={onFocus}
          onChange={(event) => onChange(cleanPin(event.target.value))}
          onKeyDown={(event) => {
            if (event.key === 'Enter' && onSubmit) {
              event.preventDefault();
              onSubmit();
            }
          }}
          className="peer absolute inset-0 size-full cursor-text opacity-0"
        />
        <div
          aria-hidden="true"
          className={cx(
            'flex min-h-16 items-center justify-center rounded-control border-2 bg-fill px-4',
            'peer-focus-visible:outline-2 peer-focus-visible:outline-offset-2 peer-focus-visible:outline-focus',
            'peer-disabled:opacity-50',
            error ? 'border-danger' : active ? 'border-border-strong' : 'border-transparent',
          )}
        >
          <bdi dir="ltr" className="flex items-center gap-4">
            {Array.from({ length: slots }, (_, i) => (
              <span
                // biome-ignore lint/suspicious/noArrayIndexKey: fixed positional slots
                key={i}
                className={cx(
                  'size-4 rounded-round border-2',
                  error ? 'border-danger' : i < value.length ? 'border-text' : 'border-text-muted',
                  i < value.length ? 'bg-text' : 'bg-transparent',
                )}
              />
            ))}
          </bdi>
        </div>
      </div>
      <div id={noteId} className="flex flex-col gap-1">
        {error ? (
          <p role="alert" className="flex items-start gap-2 text-small text-danger">
            <CircleAlert aria-hidden="true" size={20} strokeWidth={1.75} className="mt-0.5 shrink-0" />
            <span>{error}</span>
          </p>
        ) : null}
        {hint ? <p className="text-small text-text-muted">{hint}</p> : null}
      </div>
    </div>
  );
}

interface KeypadProps {
  value: string;
  onChange: (value: string) => void;
  disabled?: boolean;
}

/** 3×4 keypad, LTR in both languages: a keypad is a physical convention, not text (DESIGN §7, S-12). */
export function Keypad({ value, onChange, disabled }: KeypadProps) {
  const { t } = useT();
  const press = (digit: string) => onChange(cleanPin(value + digit));
  const key =
    'os-press min-h-16 rounded-control bg-fill text-title-2 font-medium text-text tabular-nums ' +
    'hover:bg-fill-strong active:bg-fill-strong ' +
    'disabled:cursor-not-allowed disabled:opacity-50';
  return (
    <div dir="ltr" className="grid grid-cols-3 gap-2">
      {'123456789'.split('').map((digit) => (
        <button key={digit} type="button" disabled={disabled} onClick={() => press(digit)} className={key}>
          {digit}
        </button>
      ))}
      <span aria-hidden="true" />
      <button type="button" disabled={disabled} onClick={() => press('0')} className={key}>
        0
      </button>
      <button
        type="button"
        disabled={disabled || value.length === 0}
        aria-label={t('profiles.pin.delete')}
        onClick={() => onChange(value.slice(0, -1))}
        className={cx(key, 'inline-flex items-center justify-center')}
      >
        <Delete aria-hidden="true" size={20} strokeWidth={1.75} />
      </button>
    </div>
  );
}

interface PinPadProps extends Omit<PinFieldProps, 'onChange' | 'value'> {
  value: string;
  onChange: (value: string) => void;
  /** said between the dots and the keys (the lock countdown) */
  note?: ReactNode;
}

/** Field + keypad, the PIN dialog's body. */
export default function PinPad({ note, ...props }: PinPadProps) {
  return (
    <div className="flex flex-col gap-4">
      <PinField {...props} />
      {note}
      <Keypad value={props.value} onChange={props.onChange} disabled={props.disabled} />
    </div>
  );
}
