import { useQueryClient } from '@tanstack/react-query';
import { Download } from 'lucide-react';
import { useEffect, useMemo, useRef, useState } from 'react';
import { useNavigate } from 'react-router';
import { keys } from '../../api/keys';
import { useSession } from '../../api/session';
import type { FileJob, SourceInfo, Track, Unit } from '../../api/types';
import { useToast } from '../../app/toast';
import { Button } from '../../components/Button';
import { Dialog } from '../../components/Dialog';
import { ErrorState } from '../../components/ErrorState';
import { IconButton } from '../../components/IconButton';
import { Menu, type MenuItem } from '../../components/Menu';
import { useT } from '../../i18n';
import { LiveAnnouncer, useAnnouncer } from '../downloads/announce';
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
  // The work's `Track.local_units` ("N of M on the server") changed too, so refetch it with the units (S4), and
  // say what was saved in one polite live region (S5).
  const { t, tn } = useT();
  const { message, announce } = useAnnouncer();
  const trackId = track?.id;
  const workId = track?.work_id;
  const previous = useRef<Map<string, FileJob>>(new Map());
  // biome-ignore lint/correctness/useExhaustiveDependencies: keyed on the job map; labels are read at the time
  useEffect(() => {
    const left = [...previous.current.keys()].filter((id) => !byUnit.has(id));
    previous.current = new Map(byUnit);
    if (left.length === 0 || !trackId) return;
    void (async () => {
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: keys.tracks.units(trackId) }),
        workId ? queryClient.invalidateQueries({ queryKey: keys.work(workId) }) : undefined,
      ]);
      const fresh = queryClient.getQueryData<{ units: Unit[] }>(keys.tracks.units(trackId))?.units ?? [];
      const saved = fresh.filter((u) => left.includes(u.id) && u.local === 'ready');
      if (saved.length === 1) {
        const u = saved[0] as Unit;
        announce(
          t('downloads.announce.done', {
            unit: u.title ?? (u.number ? t('work.chapter', { n: u.number }) : ''),
          }),
        );
      } else if (saved.length > 1) announce(tn('downloads.announce.many', saved.length));
    })();
  }, [byUnit]);

  return {
    policy,
    allowed,
    isOwner: session.data?.profile?.is_owner === true,
    jobsByUnit: byUnit,
    hasJobs: (jobs.data?.jobs.length ?? 0) > 0,
    announcement: message,
  };
}
export type WorkDownloads = ReturnType<typeof useWorkDownloads>;

export const isDownloadable = (u: Unit, d: WorkDownloads, jobs: Map<string, FileJob>): boolean =>
  d.allowed && isReadable(u) && u.local === 'none' && !jobs.has(u.id);

/**
 * Everything about server copies of this track, behind one quiet control: all or unread (or, for a single book, the
 * book itself), the Downloads page and the owner's "delete this work's files".
 */
export function DownloadMenu({
  track,
  workId,
  downloads,
  fileCount,
  isImported,
  sourceRemoved,
  single,
}: {
  track: Track;
  workId: string;
  downloads: WorkDownloads;
  fileCount: number;
  isImported: boolean;
  /** the source is no longer in the app: a deleted file cannot be fetched again */
  sourceRemoved: boolean;
  /** a book is one unit: offer to download it rather than "all" and "unread" */
  single?: Unit;
}) {
  const { t, tn } = useT();
  const toast = useToast();
  const navigate = useNavigate();
  const request = useRequestDownload(track.id);
  const remove = useDeleteWorkFiles(workId, isImported);
  const [confirming, setConfirming] = useState(false);

  const send = (body: { track_id: string; scope: 'all' | 'unread' } | { unit_ids: string[] }) =>
    request.mutate(body, {
      onSuccess: (result) => {
        const created = result.created.length;
        const skipped = result.skipped.length;
        const parts = [created > 0 ? tn('work.download.created', created) : t('work.download.nothingAdded')];
        if (skipped > 0) parts.push(tn('work.download.skipped', skipped));
        toast.confirm(parts.join('. '));
      },
    });

  const items: MenuItem[] = [];
  if (single) {
    if (isDownloadable(single, downloads, downloads.jobsByUnit))
      items.push({
        key: 'one',
        label: t('work.download.one'),
        onSelect: () => send({ unit_ids: [single.id] }),
      });
  } else if (downloads.allowed) {
    items.push(
      {
        key: 'all',
        label: t('work.download.all'),
        onSelect: () => send({ track_id: track.id, scope: 'all' }),
      },
      {
        key: 'unread',
        label: t('work.download.unread'),
        onSelect: () => send({ track_id: track.id, scope: 'unread' }),
      },
    );
  }
  if (downloads.hasJobs)
    items.push({ key: 'list', label: t('downloads.link'), onSelect: () => navigate('/downloads') });
  if (downloads.isOwner && fileCount > 0)
    items.push({
      key: 'delete',
      label: t('work.delete.works'),
      danger: true,
      onSelect: () => setConfirming(true),
    });

  return (
    <>
      <LiveAnnouncer message={downloads.announcement} />
      {single && items.length === 1 && items[0]?.key === 'one' ? (
        // the one thing to do with a book is said in words
        <Button icon={Download} loading={request.isPending} onClick={items[0].onSelect}>
          {items[0].label}
        </Button>
      ) : items.length > 0 ? (
        <Menu
          label={t('work.download.menu')}
          items={items}
          widthClass="w-64"
          trigger={(props) => (
            <IconButton
              label={t('work.download.menu')}
              icon={Download}
              disabled={request.isPending}
              tipAtEnd
              {...props}
            />
          )}
        />
      ) : null}
      {request.isError ? <ErrorState className="order-last basis-full py-2" error={request.error} /> : null}

      <Dialog open={confirming} onClose={() => setConfirming(false)} title={t('work.delete.worksTitle')}>
        {isImported ? (
          <p className="text-body">{t('work.delete.importedWork')}</p>
        ) : (
          <>
            <p className="text-body">{tn('work.delete.worksBody', fileCount)}</p>
            {sourceRemoved ? <p className="text-body font-medium">{t('work.delete.imported')}</p> : null}
          </>
        )}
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
                  // the server prunes an imported work with its last file: nothing is left to show here
                  if (isImported) navigate('/shelf', { replace: true });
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
  sourceRemoved,
  lastFile,
  onClose,
}: {
  unit: Unit | null;
  unitLabel: string;
  trackId: string;
  workId: string;
  isImported: boolean;
  sourceRemoved: boolean;
  /** the only file left of an imported work: deleting it removes the work too */
  lastFile: boolean;
  onClose: () => void;
}) {
  const { t } = useT();
  const toast = useToast();
  const navigate = useNavigate();
  const gone = isImported && lastFile;
  const remove = useDeleteUnitFile(trackId, workId, gone);
  return (
    <Dialog open={unit !== null} onClose={onClose} title={t('work.delete.title')}>
      <p className="text-body">{t('work.delete.unitBody', { unit: unitLabel })}</p>
      {isImported || sourceRemoved ? (
        <p className="text-body font-medium">
          {t(gone ? 'work.delete.importedWork' : 'work.delete.imported')}
        </p>
      ) : null}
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
                if (gone) navigate('/shelf', { replace: true });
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
