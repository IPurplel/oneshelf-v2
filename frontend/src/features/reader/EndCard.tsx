import { Check } from 'lucide-react';
import type { ReactNode } from 'react';
import { useEffect, useId, useRef } from 'react';
import { useT } from '../../i18n';
import { ChromeButton, ChromeLink } from './ChromeControls';

interface EndCardProps {
  title: string;
  /** the next chapter's title, once known */
  upNext: string | null;
  /** null when there is no later chapter */
  onNext: (() => void) | null;
  onMarkRead: () => void;
  marked: boolean;
  markPending: boolean;
  backTo: string;
  /** the source and its scanlation groups, e.g. "MangaDex · Group A" (credit required by MangaDex's API policy) */
  attribution?: string;
  /** a notice about a failed mark */
  error?: ReactNode;
}

/** End of chapter: a full-height card on the canvas. The next chapter is focused (DESIGN §7, LIB-UX-018). */
export function EndCard({
  title,
  upNext,
  onNext,
  onMarkRead,
  marked,
  markPending,
  backTo,
  attribution,
  error,
}: EndCardProps) {
  const { t } = useT();
  const headingId = useId();
  const next = useRef<HTMLButtonElement>(null);
  const back = useRef<HTMLAnchorElement>(null);
  useEffect(() => {
    (next.current ?? back.current)?.focus();
  }, []);
  return (
    <section
      aria-labelledby={headingId}
      className="reader-safe flex min-h-full w-full items-center justify-center bg-reader-canvas text-reader-chrome-text"
    >
      <div className="flex w-full max-w-sm flex-col items-start gap-4 p-6">
        <h2 id={headingId} className="text-title-2 font-semibold">
          {title}
        </h2>
        {onNext ? (
          upNext ? (
            <p className="font-read text-lead text-reader-chrome-muted">
              {t('reader.end.upNext', { title: upNext })}
            </p>
          ) : null
        ) : (
          <p className="text-body text-reader-chrome-muted">{t('reader.end.last')}</p>
        )}
        <div className="flex w-full flex-col gap-2">
          {onNext ? (
            <ChromeButton ref={next} variant="primary" onClick={onNext}>
              {t('reader.end.next')}
            </ChromeButton>
          ) : null}
          <ChromeButton
            onClick={onMarkRead}
            disabled={marked || markPending}
            aria-disabled={marked || markPending}
          >
            {marked ? <Check aria-hidden="true" size={20} strokeWidth={1.75} /> : null}
            {marked ? t('reader.end.marked') : t('reader.end.markRead')}
          </ChromeButton>
          <ChromeLink ref={back} to={backTo} className="border-0 text-reader-chrome-muted">
            {t('reader.end.back')}
          </ChromeLink>
        </div>
        {attribution ? (
          <p className="text-caption text-reader-chrome-muted">
            {t('reader.end.source', { source: attribution })}
          </p>
        ) : null}
        {error}
      </div>
    </section>
  );
}
