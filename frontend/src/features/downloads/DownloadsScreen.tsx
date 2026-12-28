import { useQueryClient } from '@tanstack/react-query';
import { Ban, CircleAlert, Clock, Download, HardDrive, Pause } from 'lucide-react';
import { type ReactNode, useEffect, useRef, useState } from 'react';
import { flushSync } from 'react-dom';
import { Link, useNavigate } from 'react-router';
import { keys } from '../../api/keys';
import { useSession } from '../../api/session';
import type { FileJob, JobState } from '../../api/types';
import { Button } from '../../components/Button';
import { Cover } from '../../components/Cover';
import { EmptyState } from '../../components/EmptyState';
import { ErrorState } from '../../components/ErrorState';
import { PageHeader } from '../../components/PageHeader';
import { ProgressLine } from '../../components/ProgressLine';
import { SectionHeader } from '../../components/SectionHeader';
import { Skeleton } from '../../components/Skeleton';
import { useT } from '../../i18n';
import { errorText } from '../../i18n/errors';
import type { StringKey } from '../../i18n/strings';
import { cx } from '../../lib/cx';
import { sourceDisplayName, sourceRemoved } from '../../lib/sourceName';
import { useSources } from '../search/hooks';
import { Pending } from '../shelf/Pending';
import { LiveAnnouncer, useAnnouncer } from './announce';
import {
  isActiveState,
  jobFraction,
  useCancelJob,
  useFileJobs,
  useResumeDownloads,
  useRetryJob,
} from './hooks';
import { jobFailedText, jobUnitLabel, jobUnitParts } from './jobText';

const STATE_ICON = {
  queued: Clock,
  running: Download,
  waiting: Pause,
  done: HardDrive,
  failed: CircleAlert,
  cancelled: Ban,
} satisfies Record<JobState, unknown>;

/** Finished rows in sight: a long manga leaves hundreds, and the newest are the ones looked for. */
const FINISHED_SHOWN = 20;
/** What runs now, then what waits its turn, then what waits for something else; otherwise the server's order. */
const ACTIVE_ORDER: Partial<Record<JobState, number>> = { running: 0, queued: 1, waiting: 2 };

export default function DownloadsScreen() {
  const session = useSession();
  const isOwner = session.data?.profile?.is_owner === true;
  const active = useFileJobs('active');
  const finished = useFileJobs('finished');
  const sources = useSources();
  const resume = useResumeDownloads();

  const { t, tn } = useT();
  const queryClient = useQueryClient();
  const { message, announce } = useAnnouncer();

  const sourceName = (id: string | null) =>
    sourceDisplayName(
      id,
      sources.data?.items.find((s) => s.id === id),
      t,
      sourceRemoved(id, sources.data?.items),
    );
  // Only the polled list is current: the finished list's flag is as old as its last fetch (review M1).
  const paused = active.data?.paused === true;
  const activeJobs = [...(active.data?.jobs ?? [])].sort(
    (a, b) => (ACTIVE_ORDER[a.state] ?? 3) - (ACTIVE_ORDER[b.state] ?? 3),
  );
  const finishedJobs = finished.data?.jobs ?? [];

  const navigate = useNavigate();

  // A job that leaves the active list has ended on its own: refetch the finished list, and announce what was saved.
  const seen = useRef<Map<string, FileJob>>(new Map());
  const watching = useRef<Set<string>>(new Set());
  const activeIds = active.data?.jobs.map((j) => j.id).join(',');
  // biome-ignore lint/correctness/useExhaustiveDependencies: keyed on the ids of the active list
  useEffect(() => {
    if (!active.data) return;
    const now = new Map(active.data.jobs.map((j) => [j.id, j]));
    let left = false;
    for (const [id, previous] of seen.current)
      if (!now.has(id)) {
        watching.current.add(id);
        left = true;
        seen.current.delete(id);
        void previous;
      }
    for (const [id, j] of now) seen.current.set(id, j);
    if (left) void queryClient.invalidateQueries({ queryKey: keys.files.jobs('finished') });
  }, [activeIds]);

  useEffect(() => {
    if (!finished.data || watching.current.size === 0) return;
    const saved = finished.data.jobs.filter((j) => watching.current.has(j.id) && j.state === 'done');
    for (const j of finished.data.jobs) if (watching.current.has(j.id)) watching.current.delete(j.id);
    if (saved.length === 1) {
      const j = saved[0] as FileJob;
      announce(t('downloads.announce.done', { unit: jobUnitLabel(j, t) || (j.work_title ?? '') }));
    } else if (saved.length > 1) announce(tn('downloads.announce.many', saved.length));
  }, [finished.data, announce, t, tn]);

  // Cancel and Retry move the row to the other section: keep focus on it (review S5).
  const acted = useRef<{ id: string; state: FileJob['state'] } | null>(null);
  useEffect(() => {
    const pending = acted.current;
    if (!pending) return;
    const row = [...activeJobs, ...finishedJobs].find((j) => j.id === pending.id);
    if (!row || row.state === pending.state) return;
    acted.current = null;
    const li = document.querySelector<HTMLElement>(`[data-job-id="${CSS.escape(pending.id)}"]`);
    (li?.querySelector<HTMLElement>('button') ?? li)?.focus();
  });
  const loaded = active.isSuccess && finished.isSuccess;
  const failed = active.isError ? active : finished.isError ? finished : null;

  return (
    <div className="mx-auto flex w-full max-w-(--page-max) flex-col gap-6 px-4 py-6 md:px-5 lg:px-8 lg:py-7">
      <PageHeader title={t('downloads.title')} />
      <LiveAnnouncer message={message} />

      {paused ? (
        <div className="flex flex-wrap items-center justify-between gap-2 rounded-control bg-fill px-4 py-2">
          <p role="status" className="flex items-center gap-2 text-body text-text-muted">
            <Pause aria-hidden="true" size={20} strokeWidth={1.75} className="shrink-0" />
            {t(isOwner ? 'downloads.wait.pausedOwner' : 'downloads.wait.paused')}
          </p>
          {isOwner ? (
            <Button variant="secondary" loading={resume.isPending} onClick={() => resume.mutate()}>
              {t('downloads.resume')}
            </Button>
          ) : null}
        </div>
      ) : null}
      {resume.isError ? <ErrorState error={resume.error} /> : null}

      {failed ? (
        <ErrorState error={failed.error} onRetry={() => failed.refetch()} />
      ) : !loaded ? (
        <Pending>
          <div aria-hidden="true" className="flex flex-col">
            {[0, 1, 2].map((i) => (
              <Skeleton key={i} className="my-1 h-16 w-full" />
            ))}
          </div>
        </Pending>
      ) : activeJobs.length === 0 && finishedJobs.length === 0 ? (
        <EmptyState
          title={t('downloads.empty')}
          action={<Button onClick={() => navigate('/shelf')}>{t('downloads.empty.action')}</Button>}
        />
      ) : (
        // one column until there is something in both, then side by side on a wide screen
        <div
          className={cx(
            'flex flex-col gap-6',
            activeJobs.length > 0 &&
              finishedJobs.length > 0 &&
              'xl:grid xl:grid-cols-2 xl:items-start xl:gap-8',
          )}
        >
          <Section id="downloads-active" title={t('downloads.section.active')} jobs={activeJobs}>
            {(job) => (
              <JobRow
                job={job}
                coverId={job.cover_id}
                isOwner={isOwner}
                sourceName={sourceName(job.source_id)}
                onActed={(j) => {
                  acted.current = { id: j.id, state: j.state };
                }}
              />
            )}
          </Section>
          <Section
            id="downloads-finished"
            title={t('downloads.section.finished')}
            jobs={finishedJobs}
            limit={FINISHED_SHOWN}
          >
            {(job) => (
              <JobRow
                job={job}
                coverId={job.cover_id}
                isOwner={isOwner}
                sourceName={sourceName(job.source_id)}
                onActed={(j) => {
                  acted.current = { id: j.id, state: j.state };
                }}
              />
            )}
          </Section>
        </div>
      )}
    </div>
  );
}

function Section({
  id,
  title,
  jobs,
  limit = Number.POSITIVE_INFINITY,
  children,
}: {
  id: string;
  title: string;
  jobs: FileJob[];
  /** the rows in sight until the rest is asked for */
  limit?: number;
  children: (job: FileJob) => ReactNode;
}) {
  const { t, formatNumber } = useT();
  const [all, setAll] = useState(false);
  // the button goes away: focus moves to the first row it brought
  const list = useRef<HTMLUListElement>(null);
  const showAll = () => {
    flushSync(() => setAll(true));
    (list.current?.children[limit] as HTMLElement | undefined)?.focus();
  };
  if (jobs.length === 0) return null;
  return (
    <section aria-labelledby={id} className="flex flex-col gap-1">
      <SectionHeader id={id} title={title} />
      <ul ref={list} className="m-0 list-none p-0">
        {(all ? jobs : jobs.slice(0, limit)).map((job) => (
          <li
            key={job.id}
            data-job-id={job.id}
            tabIndex={-1}
            className="border-b border-border py-3 outline-none"
          >
            {children(job)}
          </li>
        ))}
      </ul>
      {!all && jobs.length > limit ? (
        <Button variant="quiet" className="w-fit" onClick={showAll}>
          {t('downloads.finished.all', { n: formatNumber(jobs.length) })}
        </Button>
      ) : null}
    </section>
  );
}

function JobRow({
  job,
  coverId,
  isOwner,
  sourceName,
  onActed,
}: {
  job: FileJob;
  coverId: string | null;
  isOwner: boolean;
  sourceName: string;
  onActed: (job: FileJob) => void;
}) {
  const { t, tn, formatNumber } = useT();
  const cancel = useCancelJob();
  const retry = useRetryJob();
  const Icon = STATE_ICON[job.state];
  const title = job.work_title ?? t('downloads.untitled');
  const unit = jobUnitLabel(job, t);
  const facts = [...jobUnitParts(job, t), sourceName].filter(Boolean);
  const fraction = jobFraction(job);
  const requester = !isOwner
    ? null
    : job.mine
      ? t('downloads.requestedByMe')
      : job.requested_by_name
        ? t('downloads.requestedBy', { name: job.requested_by_name })
        : t('downloads.requestedByOther');
  const failedText = job.state === 'failed' ? jobFailedText(job, sourceName, t) : null;
  const canRetry = job.kind === 'download' && (job.state === 'failed' || job.state === 'cancelled');
  const label = { title, unit };

  // on a very narrow screen the button drops under the row instead of squeezing the title
  return (
    <div className="flex flex-wrap items-start gap-3">
      <div className="flex min-w-64 flex-1 items-start gap-4">
        <span aria-hidden="true" className="shrink-0">
          <Cover coverId={coverId} title={title} size="sm" />
        </span>
        <div className="flex min-w-0 flex-1 flex-col gap-1">
          {job.work_id ? (
            // 44 px to touch; the clamp stays on the title itself
            <Link to={`/works/${job.work_id}`} className="flex min-h-11 items-center no-underline">
              <span dir="auto" className="os-title line-clamp-2 min-w-0 flex-1 text-lead font-medium">
                {title}
              </span>
            </Link>
          ) : (
            <span dir="auto" className="os-title line-clamp-2 text-lead font-medium">
              {title}
            </span>
          )}
          {facts.length > 0 ? (
            <p className="flex flex-wrap gap-x-3 text-small text-text-muted">
              {facts.map((fact, i) => (
                // biome-ignore lint/suspicious/noArrayIndexKey: a fixed short list that never reorders
                <bdi key={i} dir="auto" className="min-w-0 break-words">
                  {fact}
                </bdi>
              ))}
            </p>
          ) : null}

          <p
            className={cx(
              'flex flex-wrap items-center gap-x-2 text-small',
              job.state === 'failed' && 'text-danger',
            )}
          >
            <Icon aria-hidden="true" size={16} strokeWidth={1.75} className="shrink-0" />
            <span className="font-medium">{t(`downloads.state.${job.state}` as StringKey)}</span>
            {job.state === 'running' && job.pages_total ? (
              <span className="text-text-muted tabular-nums">
                {tn('downloads.progress.pages', job.pages_total, { done: formatNumber(job.pages_done ?? 0) })}
              </span>
            ) : null}
          </p>
          {job.state === 'running' ? (
            <ProgressLine value={fraction} label={t('downloads.progress.label')} />
          ) : null}
          {job.state === 'waiting' && job.wait_reason ? (
            <p className="text-small text-text-muted">
              {t(`downloads.wait.${job.wait_reason}` as StringKey)}
            </p>
          ) : null}
          {failedText ? <p className="text-small text-text-muted">{failedText}</p> : null}
          {job.kind === 'import' && job.state === 'failed' && isOwner ? (
            <Link to="/settings" className="w-fit text-small">
              {t('downloads.importLink')}
            </Link>
          ) : null}
          {requester ? <p className="break-words text-caption text-text-muted">{requester}</p> : null}
          {cancel.isError ? (
            <p className="text-small text-danger">{errorText(cancel.error, t, { source: sourceName })}</p>
          ) : null}
          {retry.isError ? (
            <p className="text-small text-danger">{errorText(retry.error, t, { source: sourceName })}</p>
          ) : null}
        </div>
      </div>
      {isActiveState(job.state) ? (
        <Button
          variant="quiet"
          className="ms-auto"
          loading={cancel.isPending}
          aria-label={t('downloads.cancel.label', label)}
          onClick={() => {
            onActed(job);
            cancel.mutate(job.id);
          }}
        >
          {t('downloads.cancel')}
        </Button>
      ) : null}
      {canRetry ? (
        <Button
          variant="quiet"
          className="ms-auto"
          loading={retry.isPending}
          aria-label={t('downloads.retry.label', label)}
          onClick={() => {
            onActed(job);
            retry.mutate(job.id);
          }}
        >
          {t('downloads.retry')}
        </Button>
      ) : null}
    </div>
  );
}
