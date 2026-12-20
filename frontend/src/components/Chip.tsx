import { X } from 'lucide-react';
import { cx } from '../lib/cx';

interface ChipProps {
  /** user or content text in any script; isolated with <bdi> */
  label: string;
  /** toggle chip (filters, tag pickers): a button with aria-pressed */
  selected?: boolean;
  onToggle?: () => void;
  /** removable chip (a work's tags): a static label plus a labelled remove button */
  onRemove?: () => void;
  /** accessible name of the remove button, e.g. "Remove tag Isekai" (from the area's strings) */
  removeLabel?: string;
  className?: string;
}

const BASE =
  'inline-flex min-h-11 pointer-coarse:min-h-11 pointer-coarse:min-w-11 items-center gap-1 rounded-control text-body transition-colors duration-(--dur-fast) ease-standard';
const PRESS = 'os-press';

/** Phase-5 component (DESIGN §13): a compact label that toggles or can be removed. Selected = ink fill, never accent. */
export function Chip({ label, selected = false, onToggle, onRemove, removeLabel, className }: ChipProps) {
  if (onToggle) {
    return (
      <button
        type="button"
        aria-pressed={selected}
        onClick={onToggle}
        className={cx(
          BASE,
          PRESS,
          'px-3',
          selected
            ? 'bg-text font-medium text-bg'
            : 'border border-border-strong bg-transparent text-text hover:bg-surface-sunk',
          className,
        )}
      >
        <bdi>{label}</bdi>
      </button>
    );
  }
  return (
    <span className={cx(BASE, 'border border-border-strong ps-3', onRemove ? 'pe-0' : 'pe-3', className)}>
      <bdi>{label}</bdi>
      {onRemove ? (
        <button
          type="button"
          aria-label={removeLabel ?? label}
          onClick={onRemove}
          className="inline-flex min-h-11 min-w-11 items-center justify-center rounded-control text-text-muted hover:bg-surface-sunk hover:text-text"
        >
          <X aria-hidden="true" size={16} strokeWidth={1.75} />
        </button>
      ) : null}
    </span>
  );
}
