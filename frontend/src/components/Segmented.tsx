import { type KeyboardEvent, useId, useRef } from 'react';
import { useT } from '../i18n';
import { cx } from '../lib/cx';

interface SegmentedProps<V extends string> {
  options: { value: V; label: string }[];
  value: V;
  onChange: (value: V) => void;
  /** visible label above the control (DESIGN S-15) */
  label: string;
  className?: string;
}

/** A radiogroup of text segments. One tab stop; arrow keys move and select, following the UI direction. */
export function Segmented<V extends string>({
  options,
  value,
  onChange,
  label,
  className,
}: SegmentedProps<V>) {
  const { dir } = useT();
  const labelId = useId();
  const refs = useRef<(HTMLButtonElement | null)[]>([]);
  const selected = Math.max(
    0,
    options.findIndex((o) => o.value === value),
  );

  const move = (from: number, step: number) => {
    const next = (from + step + options.length) % options.length;
    const option = options[next];
    if (!option) return;
    onChange(option.value);
    refs.current[next]?.focus();
  };
  const onKeyDown = (event: KeyboardEvent, index: number) => {
    const sign = dir === 'rtl' ? -1 : 1;
    const step =
      event.key === 'ArrowRight'
        ? sign
        : event.key === 'ArrowLeft'
          ? -sign
          : event.key === 'ArrowDown'
            ? 1
            : event.key === 'ArrowUp'
              ? -1
              : 0;
    if (!step) return;
    event.preventDefault();
    move(index, step);
  };

  return (
    <div className={cx('flex flex-col gap-1', className)}>
      <span id={labelId} className="text-small text-text-muted">
        {label}
      </span>
      <div
        role="radiogroup"
        aria-labelledby={labelId}
        className="inline-flex w-fit overflow-hidden rounded-control border border-border-strong"
      >
        {options.map((option, index) => {
          const checked = index === selected;
          return (
            // biome-ignore lint/a11y/useSemanticElements: a segmented control is a radiogroup of buttons (roving tabindex, arrow keys); <input type=radio> cannot be styled as a segment
            <button
              key={option.value}
              ref={(el) => {
                refs.current[index] = el;
              }}
              type="button"
              role="radio"
              aria-checked={checked}
              tabIndex={checked ? 0 : -1}
              onClick={() => onChange(option.value)}
              onKeyDown={(event) => onKeyDown(event, index)}
              className={cx(
                'min-h-11 px-4 text-body transition-colors duration-(--dur-fast) ease-standard',
                checked ? 'bg-text font-medium text-bg' : 'bg-transparent text-text hover:bg-surface-sunk',
              )}
            >
              {option.label}
            </button>
          );
        })}
      </div>
    </div>
  );
}
