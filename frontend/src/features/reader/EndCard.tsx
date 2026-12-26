import { Check } from 'lucide-react';
import { useEffect, useId, useRef } from 'react';
import { Link } from 'react-router';
import type { WorkSummary } from '../../api/types';
import { Button } from '../../components/Button';
import { Cover } from '../../components/Cover';
import { ErrorState } from '../../components/ErrorState';
import { useCoverColour, useStageGround } from '../../components/Stage';
import { useT } from '../../i18n';
import { useFollowActions, useWorkFollows } from '../follows/hooks';

interface EndCardProps {
  work: WorkSummary;
  trackId: string;
  /** the source's own name, for errors */
  source: string;
  /** what was finished: "End of chapter 12" */
  title: string;
  /** the next chapter's number and title, once known */
  nextLabel: string | null;
  /** null when there is no later chapter */
  onNext: (() => void) | null;
  onMarkRead: () => void;
  marked: boolean;
  markPending: boolean;
  backTo: string;
  /** the source and its scanlation groups, e.g. "MangaDex · Group A" (credit required by MangaDex's API policy) */
  attribution?: string;
  /** why marking as read failed */
  markError?: unknown;
}

/** End of chapter: the one book, on the colour of its cover. The next chapter is focused (DESIGN §7, LIB-UX-018). */
export function EndCard({
  work,
  trackId,
  source,
  title,
  nextLabel,
  onNext,
  onMarkRead,
  marked,
  markPending,
  backTo,
  attribution,
  markError,
}: EndCardProps) {
  const { t } = useT();
  const headingId = useId();
  const nextNameId = useId();
  const nextLabelId = useId();
  const next = useRef<HTMLButtonElement>(null);
  const back = useRef<HTMLAnchorElement>(null);
  const { tint, onImage } = useCoverColour(work.cover_id);
  useStageGround(tint);
  useEffect(() => {
    (next.current ?? back.current)?.focus();
  }, []);
  return (
    <section
      aria-labelledby={headingId}
      className="os-stage reader-safe flex min-h-full w-full items-center justify-center"
    >
      <div className="flex w-full max-w-sm flex-col items-stretch gap-4 p-6">
        <div className="flex items-end gap-4">
          <span aria-hidden="true" className="shrink-0">
            <Cover coverId={work.cover_id} title={work.title} size="md" onImage={onImage} />
          </span>
          <div className="flex min-w-0 flex-col gap-1">
            <p dir="auto" className="os-title line-clamp-3 font-read text-lead text-text-muted">
              {work.title}
            </p>
            <h2 id={headingId} className="text-title-2 font-semibold">
              {title}
            </h2>
          </div>
        </div>

        {onNext ? (
          <Button
            ref={next}
            variant="primary"
            aria-labelledby={nextNameId}
            aria-describedby={nextLabel ? nextLabelId : undefined}
            onClick={onNext}
            className="min-h-18 flex-col gap-0! py-2"
          >
            <span id={nextNameId} className="text-lead font-semibold">
              {t('reader.end.next')}
            </span>
            {nextLabel ? (
              <span id={nextLabelId} className="line-clamp-2 font-normal">
                <bdi>{nextLabel}</bdi>
              </span>
            ) : null}
          </Button>
        ) : (
          <>
            <p className="text-body">{t('reader.end.last')}</p>
            <FollowFromEnd workId={work.id} trackId={trackId} />
          </>
        )}

        <div className="flex flex-wrap items-center gap-2">
          <Button onClick={onMarkRead} disabled={marked || markPending}>
            {marked ? <Check aria-hidden="true" size={20} strokeWidth={1.75} /> : null}
            {marked ? t('reader.end.marked') : t('reader.end.markRead')}
          </Button>
          <Link
            ref={back}
            to={backTo}
            className="inline-flex min-h-11 items-center rounded-control px-3 text-body"
          >
            {t('reader.end.back')}
          </Link>
        </div>
        {markError ? <ErrorState error={markError} vars={{ source }} onRetry={onMarkRead} /> : null}
        {attribution ? (
          <p className="text-caption text-text-muted">{t('reader.end.source', { source: attribution })}</p>
        ) : null}
      </div>
    </section>
  );
}

/** Nothing further to read yet: offer to hear about it. Absent for a track that cannot be followed (O-22). */
function FollowFromEnd({ workId, trackId }: { workId: string; trackId: string }) {
  const { t } = useT();
  const follows = useWorkFollows(workId);
  const { write } = useFollowActions(trackId);
  const track = follows.data?.tracks.find((x) => x.track_id === trackId && x.followable);
  if (!track) return null;
  if (track.following || write.isSuccess)
    return (
      <p role="status" className="flex items-start gap-2 text-body">
        <Check aria-hidden="true" size={20} strokeWidth={1.75} className="mt-0.5 shrink-0" />
        {t('reader.end.following')}
      </p>
    );
  return (
    <div className="flex flex-col gap-2">
      <Button
        variant="primary"
        loading={write.isPending}
        onClick={() => write.mutate({ notify: true, download_new: false })}
      >
        {t('reader.end.follow')}
      </Button>
      {write.isError ? <ErrorState error={write.error} /> : null}
    </div>
  );
}
