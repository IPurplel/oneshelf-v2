import { Ban, CircleAlert, Clock, Download, HardDrive, Pause } from 'lucide-react';
import type { ReactNode } from 'react';
import { Link } from 'react-router';
import { useSession } from '../../api/session';
import type { FileJob, JobState } from '../../api/types';
import { Button } from '../../components/Button';
import { EmptyState } from '../../components/EmptyState';
import { ErrorState } from '../../components/ErrorState';
import { ProgressLine } from '../../components/ProgressLine';
import { Skeleton } from '../../components/Skeleton';
import { useT } from '../../i18n';
import { errorText } from '../../i18n/errors';
import { en, type StringKey } from '../../i18n/strings';
import { cx } from '../../lib/cx';
import { useSources } from '../search/hooks';
import { Pending } from '../shelf/Pending';
import {
  isActiveState,
  type JobView,
  jobFraction,
  useCancelJob,
  useFileJobs,
  useResumeDownloads,
  useRetryJob,
} from './hooks';

const STATE_ICON = {
  queued: Clock,
  running: Download,
  waiting: Pause,
  done: HardDrive,
  failed: CircleAlert,
  cancelled: Ban,
} satisfies Record<JobState, unknown>;

export default function DownloadsScreen() {
  const { t } = useT();
  const session = useSession();
  const isOwner = session.data?.profile?.is_owner === true;
  const active = useFileJobs('active');
  const finished = useFileJobs('finished');
  const sources = useSources();
  const resume = useResumeDownloads();

  const sourceName = (id: string | null) =>
    id ? (sources.data?.items.find((s) => s.id === id)?.name ?? id) : '';
  const paused = active.data?.paused === true || finished.data?.paused === true;
  const activeJobs = active.data?.jobs ?? [];
  const finishedJobs = finished.data?.jobs ?? [];
  const loaded = active.isSuccess && finished.isSuccess;
  const failed = active.isError ? active : finished.isError ? finished : null;

  return (
    <div className="mx-auto flex w-full max-w-180 flex-col gap-6 px-4 py-6 md:px-5 lg:px-6 lg:py-7">
      <h1 className="text-title-2 font-semibold">{t('downloads.title')}</h1>

      {paused ? (
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-border pb-3">
          <p role="status" className="flex items-center gap-2 text-body text-text-muted">
            <Pause aria-hidden="true" size={20} strokeWidth={1.75} className="shrink-0" />
            {t('downloads.wait.paused')}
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
        <EmptyState title={t('downloads.empty')} />
      ) : (
        <>
          <Section id="downloads-active" title={t('downloads.section.active')} jobs={activeJobs}>
            {(job) => <JobRow job={job} isOwner={isOwner} sourceName={sourceName(job.source_id)} />}
          </Section>
          <Section id="downloads-finished" title={t('downloads.section.finished')} jobs={finishedJobs}>
            {(job) => <JobRow job={job} isOwner={isOwner} sourceName={sourceName(job.source_id)} />}
          </Section>
        </>
      )}
    </div>
  );
}

function Section({
  id,
  title,
  jobs,
  children,
}: {
  id: string;
  title: string;
  jobs: FileJob[];
  children: (job: JobView) => ReactNode;
}) {
  if (jobs.length === 0) return null;
  return (
    <section aria-labelledby={id} className="flex flex-col">
      <h2 id={id} className="border-b border-border pb-2 text-title-3 font-semibold">
        {title}
      </h2>
      <ul className="m-0 list-none p-0">
        {jobs.map((job) => (
          <li key={job.id} className="border-b border-border py-3">
            {children(job)}
          </li>
        ))}
      </ul>
    </section>
  );
}

function JobRow({ job, isOwner, sourceName }: { job: JobView; isOwner: boolean; sourceName: string }) {
  const { t, formatNumber } = useT();
  const cancel = useCancelJob();
  const retry = useRetryJob();
  const Icon = STATE_ICON[job.state];
  const title = job.work_title ?? t('downloads.untitled');
  const unit = job.kind === 'import' ? t('downloads.import') : (job.unit_label ?? '');
  const fraction = jobFraction(job);
  const requester = !isOwner
    ? null
    : job.mine
      ? t('downloads.requestedByMe')
      : job.requester_name
        ? t('downloads.requestedBy', { name: job.requester_name })
        : t('downloads.requestedByOther');
  const failedKey = `errors.${job.error_code}` as StringKey;
  const failedText =
    job.state === 'failed'
      ? job.error_code && failedKey in en
        ? t(failedKey)
        : t('downloads.failed.generic')
      : null;
  const label = { title, unit };

  return (
    <div className="relative flex flex-col gap-1 pb-2">
      <div className="flex items-start justify-between gap-3">
        <div className="flex min-w-0 flex-col">
          {job.work_id ? (
            <Link to={`/works/${job.work_id}`} className="font-read text-lead font-medium">
              <bdi>{title}</bdi>
            </Link>
          ) : (
            <span className="font-read text-lead font-medium">
              <bdi>{title}</bdi>
            </span>
          )}
          <p className="text-small text-text-muted">
            {unit ? <bdi>{unit}</bdi> : null}
            {unit && sourceName ? ' · ' : ''}
            {sourceName ? <bdi>{sourceName}</bdi> : null}
          </p>
        </div>
        <div className="flex shrink-0 items-center gap-1">
          {isActiveState(job.state) ? (
            <Button
              variant="quiet"
              loading={cancel.isPending}
              aria-label={t('downloads.cancel.label', label)}
              onClick={() => cancel.mutate(job.id)}
            >
              {t('downloads.cancel')}
            </Button>
          ) : null}
          {job.state === 'failed' || job.state === 'cancelled' ? (
            <Button
              variant="quiet"
              loading={retry.isPending}
              aria-label={t('downloads.retry.label', label)}
              onClick={() => retry.mutate(job.id)}
            >
              {t('downloads.retry')}
            </Button>
          ) : null}
        </div>
      </div>

      <p className={cx('flex items-center gap-2 text-small', job.state === 'failed' ? 'text-danger' : '')}>
        <Icon aria-hidden="true" size={20} strokeWidth={1.75} className="shrink-0" />
        <span className="font-medium">{t(`downloads.state.${job.state}` as StringKey)}</span>
        {job.state === 'running' && job.pages_total ? (
          <span className="text-text-muted tabular-nums">
            {t('downloads.progress.pages', {
              done: formatNumber(job.pages_done ?? 0),
              total: formatNumber(job.pages_total),
            })}
          </span>
        ) : null}
      </p>
      {job.state === 'waiting' && job.wait_reason ? (
        <p className="text-small text-text-muted">{t(`downloads.wait.${job.wait_reason}` as StringKey)}</p>
      ) : null}
      {failedText ? <p className="text-small text-text-muted">{failedText}</p> : null}
      {requester ? <p className="text-caption text-text-muted">{requester}</p> : null}
      {cancel.isError ? <p className="text-small text-danger">{errorText(cancel.error, t)}</p> : null}
      {retry.isError ? <p className="text-small text-danger">{errorText(retry.error, t)}</p> : null}
      {job.state === 'running' ? (
        <ProgressLine
          value={fraction}
          label={t('downloads.progress.label')}
          className="absolute inset-x-0 bottom-0"
        />
      ) : null}
    </div>
  );
}
