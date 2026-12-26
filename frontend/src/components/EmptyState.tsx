import type { ReactNode } from 'react';
import { cx } from '../lib/cx';

interface EmptyStateProps {
  title: string;
  body?: string;
  /** usually one Button; an empty state is a sentence and one action, no illustration (S-17) */
  action?: ReactNode;
  className?: string;
}

/** An empty shelf: the sentence stands on the board where covers would, with the way to fill it underneath. */
export function EmptyState({ title, body, action, className }: EmptyStateProps) {
  return (
    <div className={cx('flex max-w-prose flex-col items-start gap-4', className)}>
      <div className="flex min-h-28 w-full flex-col justify-end gap-1 border-b-(length:--plank-h) border-plank pb-3">
        <p className="text-balance text-title-3 font-semibold text-text">{title}</p>
        {body ? <p className="text-body text-text-muted">{body}</p> : null}
      </div>
      {action}
    </div>
  );
}
