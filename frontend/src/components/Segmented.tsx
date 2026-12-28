import { type KeyboardEvent, useEffect, useId, useLayoutEffect, useRef, useState } from 'react';
import { useT } from '../i18n';
import { cx } from '../lib/cx';

interface SegmentedProps<V extends string> {
  options: { value: V; label: string }[];
  value: V;
  onChange: (value: V) => void;
  /** visible label above the control (DESIGN S-15) */
  label: string;
  /** only where a heading or a row right beside it already shows the same words */
  hideLabel?: boolean;
  className?: string;
}

/** A radiogroup of text segments. One tab stop; arrow keys move and select, following the UI direction. */
export function Segmented<V extends string>({
  options,
  value,
  onChange,
  label,
  hideLabel = false,
  className,
}: SegmentedProps<V>) {
  const { dir } = useT();
  const labelId = useId();
  const refs = useRef<(HTMLButtonElement | null)[]>([]);
  const selected = Math.max(
    0,
    options.findIndex((o) => o.value === value),
  );

  const group = useRef<HTMLDivElement>(null);
  const thumb = useRef<HTMLSpanElement>(null);
  const [thumbBox, setThumbBox] = useState<{ x: number; y: number; w: number; h: number } | null>(null);
  const [animate, setAnimate] = useState(false);

  // The thumb is one 1 px dot behind the segments, moved and stretched to the chosen one, on whatever row it is (only
  // transform animates, DESIGN §6). Offsets are relative to the thumb's own unmoved position, so this is the same
  // in LTR and RTL. jsdom measures 0: no thumb then, and the selected segment keeps a plain fill (see below).
  useLayoutEffect(() => {
    const measure = () => {
      const seg = refs.current[selected];
      const el = thumb.current;
      if (!seg || !el || seg.offsetWidth === 0) return;
      setThumbBox({
        x: seg.offsetLeft - el.offsetLeft,
        y: seg.offsetTop - el.offsetTop,
        w: seg.offsetWidth,
        h: seg.offsetHeight,
      });
    };
    measure();
    if (typeof ResizeObserver === 'undefined' || !group.current) return;
    const observer = new ResizeObserver(measure);
    observer.observe(group.current);
    return () => observer.disconnect();
  }, [selected]);
  // switch the slide transition on only after the first placement, so the thumb never flies in on mount
  useEffect(() => {
    if (thumbBox) setAnimate(true);
  }, [thumbBox]);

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
      <span id={labelId} className={hideLabel ? 'sr-only' : 'text-small font-medium'}>
        {label}
      </span>
      <div
        ref={group}
        role="radiogroup"
        aria-labelledby={labelId}
        className="relative flex w-fit max-w-full flex-wrap overflow-hidden rounded-control bg-fill"
      >
        <span
          ref={thumb}
          data-segmented-thumb
          aria-hidden="true"
          className={cx(
            'absolute top-0 size-px origin-[0_0] bg-text',
            animate && 'transition-transform duration-(--dur-moderate) ease-expressive',
            !thumbBox && 'invisible', // not display:none, which would lose the offset it is measured from
          )}
          style={
            thumbBox
              ? {
                  transform: `translate(${thumbBox.x}px, ${thumbBox.y}px) scale(${thumbBox.w}, ${thumbBox.h})`,
                }
              : undefined
          }
        />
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
                'relative min-h-11 pointer-coarse:min-h-11 pointer-coarse:min-w-11 px-4 text-body transition-colors duration-(--dur-fast) ease-standard',
                // with a measured thumb behind it the selected segment is transparent; the text colour still flips
                checked
                  ? cx('font-medium text-bg', thumbBox ? 'bg-transparent' : 'bg-text')
                  : 'bg-transparent text-text hover:bg-fill-strong',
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
