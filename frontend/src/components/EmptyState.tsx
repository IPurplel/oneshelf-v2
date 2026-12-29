import type { ReactNode } from 'react';
import { cx } from '../lib/cx';

interface EmptyStateProps {
  title: string;
  body?: string;
  /** usually one Button; an empty state is a sentence and one action, no illustration (S-17) */
  action?: ReactNode;
  className?: string;
}

/** Nothing here yet: one sentence in the title face and the one way to fill it (DESIGN §9). */
export function EmptyState({ title, body, action, className }: EmptyStateProps) {
  return (
    <div className={cx('flex max-w-prose flex-col items-start gap-5 py-6 lg:py-10', className)}>
      <div className="flex flex-col gap-2">
        <p className="text-balance font-title text-title-2 font-semibold text-text">{title}</p>
        {body ? <p className="text-body text-text-muted">{body}</p> : null}
      </div>
      {action}
    </div>
  );
}
