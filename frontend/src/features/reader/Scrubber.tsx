import type { CSSProperties, KeyboardEvent } from 'react';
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

/** The reading line on the chrome (DESIGN §1): filled from the work's start as far as `at`, the ribbon hanging there. It
 * takes the direction of the box around it. Drawn only; the control or the words beside it say the place. */
export function ReaderLine({ at }: { at: number }) {
  return (
    <span
      aria-hidden="true"
      data-begun=""
      style={{ '--at': at } as CSSProperties}
      className="os-place reader-line h-1"
    >
      <span className="os-place-read" />
      <span className="os-ribbon" />
    </span>
  );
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
      {/* the ribbon is the thumb: the line sits where line and ribbon together are centred */}
      <div aria-hidden="true" className="absolute inset-x-0 top-1/2 -translate-y-2.5">
        <ReaderLine at={fraction} />
      </div>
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
