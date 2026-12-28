import { createContext, type ReactNode, useContext } from 'react';
import { cx } from '../../lib/cx';

/**
 * Settings building blocks (ui-refresh contract, lead-owned; DESIGN §7 Settings).
 * A section page is a stack of SettingGroups; a group is a heading + rows with hairlines between them, no box around.
 * A row names the setting at inline-start (label + one muted line) and holds its control at inline-end; the control stays
 * beside the text at every width (a switch never drops under its label); a wide control (Segmented, chips, a field)
 * drops under the text with `stack`. Rows live in a 448-640 px pane, so sizes follow the group's container.
 */
/**
 * Heading level of a group title. Default 2 (phone section page: h1 section title, h2 groups). The desktop two-pane
 * layout puts the section title at h2 under the h1 "Settings", so it provides 3. Sources rows use h3 inside a group.
 */
export const GroupLevelContext = createContext<2 | 3>(2);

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
  const Heading = useContext(GroupLevelContext) === 2 ? 'h2' : 'h3';
  return (
    <section className={cx('@container flex flex-col gap-2', className)}>
      {title ? <Heading className="font-title text-title-3 font-semibold">{title}</Heading> : null}
      {description ? <p className="max-w-prose text-small text-text-muted">{description}</p> : null}
      <div className="flex flex-col divide-y divide-border">{children}</div>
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
      data-setting-row=""
      className={cx(
        'flex min-h-14 gap-x-3 gap-y-3 py-3 @sm:gap-x-4',
        stack ? 'flex-col' : 'flex-row items-center justify-between large-text:flex-wrap',
      )}
    >
      <div className={cx('flex min-w-0 flex-col gap-0.5', stack ? '' : 'flex-1 large-text:basis-full')}>
        <span id={labelId} className="text-body font-medium">
          {label}
        </span>
        {description ? <span className="text-small text-text-muted">{description}</span> : null}
      </div>
      {children ? <div className={cx('min-w-0', stack ? '' : 'shrink-0')}>{children}</div> : null}
    </div>
  );
}
