import { ArrowLeft, CircleAlert } from 'lucide-react';
import { type ReactNode, useEffect, useState } from 'react';
import type { BookPreparing } from '../../api/types';
import { ProgressLine } from '../../components/ProgressLine';
import { Spinner } from '../../components/Spinner';
import { useT } from '../../i18n';
import { errorText } from '../../i18n/errors';
import { ChromeButton, ChromeLink } from './ChromeControls';
import './reader.css';

/** The full-screen black canvas every reader state sits on (no shell, DESIGN §7): the way back in its corner,
 * what is happening in the middle. */
export function ReaderFrame({
  children,
  backTo,
  backLabel,
}: {
  children: ReactNode;
  backTo?: string;
  /** where `backTo` leads, when it is not the work */
  backLabel?: string;
}) {
  const { t } = useT();
  return (
    <div className="reader-ink fixed inset-0 flex flex-col bg-reader-canvas text-reader-chrome-text">
      {backTo ? (
        <div className="reader-top absolute inset-x-0 top-0">
          <ChromeLink to={backTo} className="my-1 border-0 text-reader-chrome-muted no-underline">
            <ArrowLeft aria-hidden="true" size={20} strokeWidth={1.75} className="rtl:-scale-x-100" />
            {backLabel ?? t('reader.back')}
          </ChromeLink>
        </div>
      ) : null}
      <main className="reader-safe flex min-h-0 flex-1 flex-col items-center justify-center overflow-y-auto">
        <div className="flex w-full max-w-sm flex-col items-start gap-4 p-6">{children}</div>
      </main>
    </div>
  );
}

export function ReaderLoading({ backTo }: { backTo?: string }) {
  return (
    <ReaderFrame backTo={backTo}>
      <span className="self-center">
        <Spinner />
      </span>
    </ReaderFrame>
  );
}

/** How long a book is prepared before the note on slow first opens shows; most are ready sooner. */
const SLOW_NOTE_MS = 4000;

/** `reader.book.preparing` with a determinate line (indeterminate when the size is unknown), polite live region. */
export function PreparingView({ preparing, backTo }: { preparing: BookPreparing; backTo: string }) {
  const { t, formatPercent, formatBytes } = useT();
  const [slow, setSlow] = useState(false);
  useEffect(() => {
    const id = window.setTimeout(() => setSlow(true), SLOW_NOTE_MS);
    return () => window.clearTimeout(id);
  }, []);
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
      <div className="flex w-full flex-col gap-3">
        <p role="status" className="text-body">
          {text}
        </p>
        <div data-theme="dark">
          <ProgressLine value={fraction} label={t('reader.book.progress')} />
        </div>
        {slow ? (
          <p className="text-small text-reader-chrome-muted">{t('reader.book.preparing.slow')}</p>
        ) : null}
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
