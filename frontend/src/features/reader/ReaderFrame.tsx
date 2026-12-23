import { ArrowLeft, CircleAlert } from 'lucide-react';
import type { ReactNode } from 'react';
import type { BookPreparing } from '../../api/types';
import { ProgressLine } from '../../components/ProgressLine';
import { Spinner } from '../../components/Spinner';
import { useT } from '../../i18n';
import { errorText } from '../../i18n/errors';
import { ChromeButton, ChromeIconLink } from './ChromeControls';
import './reader.css';

/** The full-screen black canvas every reader state sits on (no shell, DESIGN §7). */
export function ReaderFrame({ children, backTo }: { children: ReactNode; backTo?: string }) {
  const { t } = useT();
  return (
    <div className="reader-ink fixed inset-0 flex flex-col bg-reader-canvas text-reader-chrome-text">
      {backTo ? (
        <div className="reader-top">
          <ChromeIconLink to={backTo} label={t('reader.back')} icon={ArrowLeft} mirrorInRtl />
        </div>
      ) : null}
      <main className="reader-safe flex min-h-0 flex-1 flex-col">
        <div className="flex flex-col items-start gap-4 p-6">{children}</div>
      </main>
    </div>
  );
}

export function ReaderLoading() {
  return (
    <ReaderFrame>
      <Spinner />
    </ReaderFrame>
  );
}

/** `reader.book.preparing` with a determinate line (indeterminate when the size is unknown), polite live region. */
export function PreparingView({ preparing, backTo }: { preparing: BookPreparing; backTo: string }) {
  const { t, formatPercent, formatBytes } = useT();
  const total = preparing.total_bytes;
  const fraction = total && total > 0 ? Math.min(1, preparing.received_bytes / total) : null;
  const text =
    fraction === null || total === null
      ? t('reader.book.preparing.unknown', { received: formatBytes(preparing.received_bytes) })
      : t('reader.book.preparing', {
          percent: formatPercent(fraction),
          received: formatBytes(preparing.received_bytes),
          total: formatBytes(total),
        });
  return (
    <ReaderFrame backTo={backTo}>
      <div className="flex w-full max-w-sm flex-col gap-3">
        <p role="status" className="text-body">
          {text}
        </p>
        <div data-theme="dark">
          <ProgressLine value={fraction} label={t('reader.book.progress')} />
        </div>
      </div>
    </ReaderFrame>
  );
}

/** An error on the black canvas: icon + text, never raw server text (DESIGN S-14, §9). */
export function InlineError({
  error,
  source,
  onRetry,
}: {
  error: unknown;
  /** the source's name, for "Couldn't reach …" */
  source?: string;
  onRetry?: () => void;
}) {
  const { t } = useT();
  return (
    <div role="alert" className="flex max-w-sm flex-col items-start gap-3">
      <p className="flex items-start gap-2 text-body">
        <CircleAlert
          aria-hidden="true"
          size={20}
          strokeWidth={1.75}
          className="mt-0.5 shrink-0 text-reader-chrome-accent"
        />
        <span>{errorText(error, t, source ? { source } : {})}</span>
      </p>
      {onRetry ? <ChromeButton onClick={onRetry}>{t('common.retry')}</ChromeButton> : null}
    </div>
  );
}
