import type { ReactNode } from 'react';
import { cx } from '../lib/cx';

interface EmptyStateProps {
  title: string;
  body?: string;
  /** usually one Button; an empty state is a sentence and one action, no illustration (S-17) */
  action?: ReactNode;
  className?: string;
}

export function EmptyState({ title, body, action, className }: EmptyStateProps) {
  return (
    <div className={cx('flex flex-col items-start gap-2 py-6', className)}>
      <p className="text-lead font-medium text-text">{title}</p>
      {body ? <p className="max-w-prose text-body text-text-muted">{body}</p> : null}
      {action ? <div className="mt-2">{action}</div> : null}
    </div>
  );
}
