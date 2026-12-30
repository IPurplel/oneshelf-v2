import { CircleAlert } from 'lucide-react';
import type { ReactNode } from 'react';
import { useT } from '../i18n';
import { errorText } from '../i18n/errors';
import type { Vars } from '../i18n/translate';
import { cx } from '../lib/cx';
import { Button } from './Button';

interface ErrorStateProps {
  error: unknown;
  onRetry?: () => void;
  /** placeholder values, e.g. { source: 'MangaDex' } */
  vars?: Vars;
  /** another way on, beside the retry: a link out, say */
  action?: ReactNode;
  className?: string;
}

/** Icon + text + colour (S-14). Says what happened and what to do; never raw server text. */
export function ErrorState({ error, onRetry, vars, action, className }: ErrorStateProps) {
  const { t } = useT();
  return (
    <div role="alert" className={cx('flex flex-col items-start gap-3 text-text', className)}>
      <p className="flex items-start gap-2 text-body">
        <CircleAlert
          aria-hidden="true"
          size={20}
          strokeWidth={1.75}
          className="mt-0.5 shrink-0 text-danger"
        />
        <span>{errorText(error, t, vars)}</span>
      </p>
      {onRetry || action ? (
        <div className="flex flex-wrap items-center gap-2">
          {action}
          {onRetry ? <Button onClick={onRetry}>{t('common.retry')}</Button> : null}
        </div>
      ) : null}
    </div>
  );
}
