import type { ReactNode } from 'react';
import { cx } from '../../lib/cx';

/**
 * Settings building blocks (ui-refresh contract, lead-owned; DESIGN §7 Settings).
 * A section page is a stack of SettingGroups; a group is a heading + hairline-separated rows like a printed index.
 * A row names the setting at inline-start (label + one muted line) and holds its control at inline-end; on phones a
 * wide control (Segmented, chips, a field) drops under the text with `stack`.
 */
export function SettingGroup({
  title,
  description,
  children,
  className,
}: {
  title?: string;
  description?: string;
  children: ReactNode;
  className?: string;
}) {
  return (
    <section className={cx('flex flex-col gap-2', className)}>
      {title ? <h3 className="text-lead font-semibold">{title}</h3> : null}
      {description ? <p className="text-small text-text-muted">{description}</p> : null}
      <div className="flex flex-col divide-y divide-border border-y border-border">{children}</div>
    </section>
  );
}

export function SettingRow({
  label,
  description,
  children,
  stack = false,
  labelId,
}: {
  label: ReactNode;
  description?: ReactNode;
  /** the control: a Switch button, Segmented, Button, value text… */
  children?: ReactNode;
  /** put the control under the text at every width (chips, long fields) */
  stack?: boolean;
  labelId?: string;
}) {
  return (
    <div
      className={cx(
        'flex min-h-14 gap-x-4 gap-y-3 py-3',
        stack ? 'flex-col' : 'flex-col sm:flex-row sm:items-center sm:justify-between',
      )}
    >
      <div className="flex min-w-0 flex-col gap-0.5">
        <span id={labelId} className="text-body font-medium">
          {label}
        </span>
        {description ? <span className="text-small text-text-muted">{description}</span> : null}
      </div>
      {children ? <div className={cx('min-w-0', stack ? '' : 'sm:shrink-0')}>{children}</div> : null}
    </div>
  );
}
