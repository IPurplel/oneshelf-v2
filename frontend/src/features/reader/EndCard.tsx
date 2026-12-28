import { Check } from 'lucide-react';
import { Fragment, useEffect, useId, useRef } from 'react';
import { Link } from 'react-router';
import type { WorkSummary } from '../../api/types';
import { Button } from '../../components/Button';
import { Cover } from '../../components/Cover';
import { ErrorState } from '../../components/ErrorState';
import { PlaceLine } from '../../components/PlaceLine';
import { useCoverColour, useStageGround } from '../../components/Stage';
import { useT } from '../../i18n';
import { cx } from '../../lib/cx';
import { useFollowActions, useWorkFollows } from '../follows/hooks';

interface EndCardProps {
  work: WorkSummary;
  trackId: string;
  /** the source's own name, for errors */
  source: string;
  /** what was finished: "End of chapter 12" */
  title: string;
  /** the next chapter's number and its title, empty until known */
  nextFacts: string[];
  /** the last page of a book: nothing further will come, and the whole line is read */
  finished?: boolean;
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

/** End of chapter: the one book, on the colour of its cover, what was finished, one way on and the quiet choices. The next
 * chapter is focused (DESIGN §7, LIB-UX-018). At the last chapter and the end of a book the cover stands larger. */
export function EndCard({
  work,
  trackId,
  source,
  title,
  nextFacts,
  finished = false,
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
      data-theme="dark" // it stands on the black canvas, whatever the interface theme
      className="os-stage reader-safe flex min-h-full w-full items-center justify-center"
    >
      <div className="flex w-full max-w-sm flex-col items-stretch gap-5 p-6 lg:max-w-md">
        <div className="flex items-end gap-4">
          <span aria-hidden="true" className={cx('flex shrink-0 flex-col', onNext ? 'w-28' : 'w-36')}>
            <Cover coverId={work.cover_id} title={work.title} size="lg" onImage={onImage} />
            {/* the book is read to its end: its whole line, no ribbon (DESIGN §1) */}
            {finished ? <PlaceLine value={1} className="reader-line" /> : null}
          </span>
          <div className="flex min-w-0 flex-col gap-2">
            <h2 id={headingId} className="text-balance text-title-2 font-semibold">
              {title}
            </h2>
            <p dir="auto" className="os-title line-clamp-3 text-body text-text-muted">
              {work.title}
            </p>
          </div>
        </div>

        {onNext ? (
          <Button
            ref={next}
            variant="primary"
            aria-labelledby={nextNameId}
            aria-describedby={nextFacts.length > 0 ? nextLabelId : undefined}
            onClick={onNext}
            className="min-h-18 flex-col gap-0! py-2"
          >
            <span id={nextNameId} className="text-lead font-semibold">
              {t('reader.end.next')}
            </span>
            {nextFacts.length > 0 ? (
              <span id={nextLabelId} className="flex max-w-full flex-wrap justify-center gap-x-3 font-normal">
                {nextFacts.map((fact, i) => (
                  // biome-ignore lint/suspicious/noArrayIndexKey: a number and a title, in that order
                  <Fragment key={i}>
                    {/* read out as one line; on screen the gap separates the two */}
                    {i > 0 ? (
                      <>
                        {' '}
                        <span className="sr-only">·</span>{' '}
                      </>
                    ) : null}
                    <span dir="auto" className="os-title line-clamp-2">
                      {fact}
                    </span>
                  </Fragment>
                ))}
              </span>
            ) : null}
          </Button>
        ) : (
          <>
            {/* a finished book has said so already */}
            {finished ? null : <p className="text-body">{t('reader.end.last')}</p>}
            <FollowFromEnd workId={work.id} trackId={trackId} />
          </>
        )}

        <div className="-ms-4 flex flex-wrap items-center gap-x-2">
          <Button variant="quiet" onClick={onMarkRead} disabled={marked || markPending}>
            {marked ? <Check aria-hidden="true" size={20} strokeWidth={1.75} /> : null}
            {marked ? t('reader.end.marked') : t('reader.end.markRead')}
          </Button>
          <Link
            ref={back}
            to={backTo}
            className="os-press inline-flex min-h-11 items-center rounded-control px-4 text-body font-medium no-underline hover:bg-fill"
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
