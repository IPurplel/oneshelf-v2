import { useId } from 'react';
import { cx } from '../../lib/cx';

interface SwitchProps {
  label: string;
  checked: boolean;
  onChange: (checked: boolean) => void;
  disabled?: boolean;
  description?: string;
  /** when the visible label alone is not a full name (several rows say "Enabled") */
  accessibleName?: string;
}

/** A real switch: the label sits at inline-start, the control at inline-end (DESIGN §7, UX-PERS-007). */
export function Switch({ label, checked, onChange, disabled, description, accessibleName }: SwitchProps) {
  const id = useId();
  return (
    <div className="flex min-h-11 items-center justify-between gap-4">
      <span className="flex min-w-0 flex-col">
        <span id={`${id}-l`} className="text-body">
          {label}
        </span>
        {description ? <span className="text-small text-text-muted">{description}</span> : null}
      </span>
      <SwitchControl
        checked={checked}
        onChange={onChange}
        disabled={disabled}
        labelledBy={accessibleName ? undefined : `${id}-l`}
        label={accessibleName}
      />
    </div>
  );
}

/**
 * The bare switch button, for a SettingRow that already shows the label (lead contract, ui-refresh fix round).
 * Name it with `labelledBy` (the row label's id) or `label`. The hit area is 44 × 48 px around the 28 × 48 track.
 */
export function SwitchControl({
  checked,
  onChange,
  disabled,
  labelledBy,
  label,
  describedBy,
}: {
  checked: boolean;
  onChange: (checked: boolean) => void;
  disabled?: boolean;
  labelledBy?: string;
  label?: string;
  describedBy?: string;
}) {
  return (
    <button
      type="button"
      role="switch"
      aria-checked={checked}
      aria-labelledby={labelledBy}
      aria-label={labelledBy ? undefined : label}
      aria-describedby={describedBy}
      disabled={disabled}
      onClick={() => onChange(!checked)}
      className="os-press group inline-flex min-h-11 shrink-0 items-center disabled:cursor-not-allowed disabled:opacity-50"
    >
      <span
        aria-hidden="true"
        className={cx(
          'relative inline-flex h-7 w-12 items-center rounded-round border border-border-strong p-0.5',
          'transition-colors duration-(--dur-fast) ease-standard',
          checked ? 'bg-text' : 'bg-surface-sunk',
        )}
      >
        <span
          className={cx(
            'size-5 rounded-round transition-transform duration-(--dur-moderate) ease-expressive',
            checked ? 'bg-bg' : 'bg-border-strong',
          )}
          style={{ transform: checked ? 'translateX(calc(var(--dir-sign) * 20px))' : undefined }}
        />
      </span>
    </button>
  );
}
