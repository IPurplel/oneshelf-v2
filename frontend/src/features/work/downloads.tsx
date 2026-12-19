import { useQueryClient } from '@tanstack/react-query';
import { useEffect, useMemo, useRef, useState } from 'react';
import { Link } from 'react-router';
import { keys } from '../../api/keys';
import { useSession } from '../../api/session';
import type { FileJob, SourceInfo, Track, Unit } from '../../api/types';
import { useToast } from '../../app/toast';
import { Button } from '../../components/Button';
import { Dialog } from '../../components/Dialog';
import { ErrorState } from '../../components/ErrorState';
import { useT } from '../../i18n';
import {
  isActiveState,
  useDeleteUnitFile,
  useDeleteWorkFiles,
  useFileJobs,
  useRequestDownload,
} from '../downloads/hooks';
import { isReadable } from './hooks';

/** Everything the work page needs for downloads, derived once (plan P3-6): the policy of the track's source,
 * the active jobs of this track's units, and the owner flag. */
export function useWorkDownloads(track: Track | undefined, source: SourceInfo | undefined, units: Unit[]) {
  const session = useSession();
  const queryClient = useQueryClient();
  const policy = source?.downloads ?? 'off';
  const allowed = policy === 'allowed';
  const jobs = useFileJobs('active', allowed);
  const unitIds = useMemo(() => new Set(units.map((u) => u.id)), [units]);
  const byUnit = useMemo(() => {
    const map = new Map<string, FileJob>();
    for (const job of jobs.data?.jobs ?? [])
      if (job.unit_id && unitIds.has(job.unit_id) && isActiveState(job.state)) map.set(job.unit_id, job);
    return map;
  }, [jobs.data, unitIds]);

  // A job that left the active list has finished: the unit's `local` state changed, so refetch the units once.
  const trackId = track?.id;
  const previous = useRef(0);
  useEffect(() => {
    if (byUnit.size < previous.current && trackId)
      void queryClient.invalidateQueries({ queryKey: keys.tracks.units(trackId) });
    previous.current = byUnit.size;
  }, [byUnit.size, trackId, queryClient]);

  return {
    policy,
    allowed,
    isOwner: session.data?.profile?.is_owner === true,
    jobsByUnit: byUnit,
    hasJobs: (jobs.data?.jobs.length ?? 0) > 0,
  };
}
export type WorkDownloads = ReturnType<typeof useWorkDownloads>;

export const isDownloadable = (u: Unit, d: WorkDownloads, jobs: Map<string, FileJob>): boolean =>
  d.allowed && isReadable(u) && u.local === 'none' && !jobs.has(u.id);

/** "Download all / unread", the never-source line, the Downloads link and the owner's "delete this work's files". */
export function DownloadBar({
  track,
  workId,
  downloads,
  fileCount,
  isImported,
}: {
  track: Track;
  workId: string;
  downloads: WorkDownloads;
  fileCount: number;
  isImported: boolean;
}) {
  const { t, tn } = useT();
  const toast = useToast();
  const request = useRequestDownload(track.id);
  const remove = useDeleteWorkFiles(workId);
  const [confirming, setConfirming] = useState(false);

  const send = (scope: 'all' | 'unread') =>
    request.mutate(
      { track_id: track.id, scope },
      {
        onSuccess: (result) => {
          const created = result.created.length;
          const skipped = result.skipped.length;
          const parts = [
            created > 0 ? tn('work.download.created', created) : t('work.download.nothingAdded'),
          ];
          if (skipped > 0) parts.push(tn('work.download.skipped', skipped));
          toast.confirm(parts.join('. '));
        },
      },
    );

  return (
    <>
      {downloads.policy === 'never' ? (
        <p className="text-small text-text-muted">{t('work.download.never')}</p>
      ) : null}
      {downloads.allowed || (downloads.isOwner && fileCount > 0) || downloads.hasJobs ? (
        <div className="flex flex-wrap items-center gap-2 border-b border-border py-3">
          {downloads.allowed ? (
            <>
              <Button variant="secondary" loading={request.isPending} onClick={() => send('all')}>
                {t('work.download.all')}
              </Button>
              <Button variant="secondary" loading={request.isPending} onClick={() => send('unread')}>
                {t('work.download.unread')}
              </Button>
            </>
          ) : null}
          {downloads.isOwner && fileCount > 0 ? (
            <Button variant="secondary" onClick={() => setConfirming(true)}>
              {t('work.delete.works')}
            </Button>
          ) : null}
          {downloads.hasJobs ? (
            <Link to="/downloads" className="text-body">
              {t('downloads.link')}
            </Link>
          ) : null}
        </div>
      ) : null}
      {request.isError ? <ErrorState className="py-3" error={request.error} /> : null}

      <Dialog open={confirming} onClose={() => setConfirming(false)} title={t('work.delete.worksTitle')}>
        <p className="text-body">{tn('work.delete.worksBody', fileCount)}</p>
        {isImported ? <p className="text-body font-medium">{t('work.delete.imported')}</p> : null}
        {remove.isError ? <ErrorState error={remove.error} /> : null}
        <div className="flex justify-end gap-2">
          <Button variant="quiet" onClick={() => setConfirming(false)}>
            {t('common.cancel')}
          </Button>
          <Button
            variant="danger"
            loading={remove.isPending}
            onClick={() =>
              remove.mutate(undefined, {
                onSuccess: () => {
                  setConfirming(false);
                  toast.confirm(t('work.delete.done'));
                },
              })
            }
          >
            {t('work.delete.action.works')}
          </Button>
        </div>
      </Dialog>
    </>
  );
}

/** Confirmation for one unit's file (E52). Immediate and without a trash: the dialog says what stays. */
export function DeleteUnitDialog({
  unit,
  unitLabel,
  trackId,
  workId,
  isImported,
  onClose,
}: {
  unit: Unit | null;
  unitLabel: string;
  trackId: string;
  workId: string;
  isImported: boolean;
  onClose: () => void;
}) {
  const { t } = useT();
  const toast = useToast();
  const remove = useDeleteUnitFile(trackId, workId);
  return (
    <Dialog open={unit !== null} onClose={onClose} title={t('work.delete.title')}>
      <p className="text-body">{t('work.delete.unitBody', { unit: unitLabel })}</p>
      {isImported ? <p className="text-body font-medium">{t('work.delete.imported')}</p> : null}
      {remove.isError ? <ErrorState error={remove.error} /> : null}
      <div className="flex justify-end gap-2">
        <Button variant="quiet" onClick={onClose}>
          {t('common.cancel')}
        </Button>
        <Button
          variant="danger"
          loading={remove.isPending}
          onClick={() =>
            unit &&
            remove.mutate(unit.id, {
              onSuccess: () => {
                onClose();
                toast.confirm(t('work.delete.done'));
              },
            })
          }
        >
          {t('work.delete.action.unit')}
        </Button>
      </div>
    </Dialog>
  );
}
