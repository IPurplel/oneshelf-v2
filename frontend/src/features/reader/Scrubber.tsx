import type { KeyboardEvent } from 'react';
import type { PagedDirection } from './direction';

interface ScrubberProps {
  /** 0-based */
  value: number;
  count: number;
  /** the work's direction: the scrubber starts on the same side the work starts (DESIGN §11) */
  dir: PagedDirection;
  label: string;
  /** "Page 3 of 18" */
  valueText: string;
  onChange: (index: number) => void;
}

/** Page scrubber (UX-MEDIA-002): a real range input with a visible label via `aria-label`, value text, and
 * arrow keys that follow the work's direction. The fill is drawn from the work's start side. */
export function Scrubber({ value, count, dir, label, valueText, onChange }: ScrubberProps) {
  const last = Math.max(0, count - 1);
  const fraction = last === 0 ? 0 : Math.min(1, Math.max(0, value / last));

  const onKeyDown = (event: KeyboardEvent<HTMLInputElement>) => {
    const forward = dir === 'rtl' ? 'ArrowLeft' : 'ArrowRight';
    const backward = dir === 'rtl' ? 'ArrowRight' : 'ArrowLeft';
    let next: number | null = null;
    if (event.key === forward || event.key === 'ArrowUp') next = Math.min(last, value + 1);
    else if (event.key === backward || event.key === 'ArrowDown') next = Math.max(0, value - 1);
    else if (event.key === 'Home') next = 0;
    else if (event.key === 'End') next = last;
    if (next === null) return;
    event.preventDefault();
    event.stopPropagation();
    onChange(next);
  };

  return (
    <div
      dir={dir}
      className="reader-scrubber relative h-11 pointer-coarse:h-12 min-w-0 flex-1 rounded-control has-focus-visible:outline-(length:--focus-width) has-focus-visible:outline-offset-2 has-focus-visible:outline-reader-chrome-text"
    >
      <div
        aria-hidden="true"
        className="absolute inset-x-0 top-1/2 h-1 -translate-y-1/2 rounded-round bg-reader-chrome-muted/40"
      />
      <div
        aria-hidden="true"
        className="absolute start-0 top-1/2 h-1 -translate-y-1/2 rounded-round bg-reader-chrome-accent"
        style={{ inlineSize: `${fraction * 100}%` }}
      />
      <div
        aria-hidden="true"
        className="absolute top-1/2 size-5 -translate-y-1/2 rounded-round bg-reader-chrome-text"
        style={{ insetInlineStart: `calc((100% - 1.25rem) * ${fraction})` }}
      />
      <input
        type="range"
        min={1}
        max={Math.max(1, count)}
        step={1}
        value={value + 1}
        dir={dir}
        aria-label={label}
        aria-valuetext={valueText}
        onChange={(event) => onChange(Number(event.target.value) - 1)}
        onKeyDown={onKeyDown}
      />
    </div>
  );
}
