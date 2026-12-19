import { useId, useState } from 'react';
import type { FilesSettings } from '../../api/types';
import { useToast } from '../../app/toast';
import { Button } from '../../components/Button';
import { ErrorState } from '../../components/ErrorState';
import { Skeleton } from '../../components/Skeleton';
import { useT } from '../../i18n';
import { normalizeDigits } from '../../lib/digits';
import { useBackups, useFilesSettings, useRunBackup, useSaveFilesSettings } from './filesHooks';
import { Switch } from './Switch';

const TIME = /^([01]\d|2[0-3]):[0-5]\d$/;
const DAILY = [1, 60] as const;
const WEEKLY = [0, 52] as const;
const inRange = (value: string, [lo, hi]: readonly [number, number]) => {
  const n = Number(normalizeDigits(value.trim()));
  return value.trim() !== '' && Number.isInteger(n) && n >= lo && n <= hi ? n : null;
};

/** Owner: nightly backup switch, time and retention, the list of backups and "Back up now" (E55, E56). */
export function BackupSection() {
  const { t } = useT();
  const settings = useFilesSettings();
  const backups = useBackups();
  if (settings.isPending || backups.isPending) return <Skeleton className="h-48 w-full" />;
  if (settings.isError) return <ErrorState error={settings.error} onRetry={() => settings.refetch()} />;
  if (backups.isError) return <ErrorState error={backups.error} onRetry={() => backups.refetch()} />;
  return (
    <div className="flex flex-col gap-5">
      <h3 className="text-lead font-medium">{t('storage.backup.title')}</h3>
      <BackupSettings current={settings.data} />
      <BackupList />
    </div>
  );
}

function BackupSettings({ current }: { current: FilesSettings }) {
  const { t } = useT();
  const toast = useToast();
  const save = useSaveFilesSettings();
  const id = useId();
  const [time, setTime] = useState<string | null>(null);
  const [daily, setDaily] = useState<string | null>(null);
  const [weekly, setWeekly] = useState<string | null>(null);
  const [timeInvalid, setTimeInvalid] = useState(false);
  const [keepInvalid, setKeepInvalid] = useState(false);

  const submit = () => {
    const nextTime = (time ?? current.backup_time).trim();
    const d = inRange(daily ?? String(current.keep_daily), DAILY);
    const w = inRange(weekly ?? String(current.keep_weekly), WEEKLY);
    const badTime = !TIME.test(nextTime);
    setTimeInvalid(badTime);
    setKeepInvalid(d === null || w === null);
    if (badTime || d === null || w === null) return;
    save.mutate(
      { ...current, backup_time: nextTime, keep_daily: d, keep_weekly: w },
      {
        onSuccess: () => {
          setTime(null);
          setDaily(null);
          setWeekly(null);
          toast.confirm(t('storage.saved'));
        },
      },
    );
  };

  const field = (name: string, label: string, value: string, set: (v: string) => void, invalid: boolean) => (
    <div className="flex flex-col gap-1">
      <label htmlFor={`${id}-${name}`} className="text-small font-medium">
        {label}
      </label>
      <input
        id={`${id}-${name}`}
        type="text"
        inputMode="numeric"
        dir="ltr"
        value={value}
        aria-invalid={invalid || undefined}
        onChange={(event) => set(event.target.value)}
        className="min-h-11 w-28 rounded-control border border-border-strong bg-surface-sunk px-3"
      />
    </div>
  );

  return (
    <div className="flex flex-col gap-4">
      <Switch
        label={t('storage.backup.enabled')}
        checked={current.backup_enabled}
        disabled={save.isPending}
        onChange={(backup_enabled) => save.mutate({ ...current, backup_enabled })}
      />
      <div className="flex flex-wrap gap-4">
        {field('time', t('storage.backup.time'), time ?? current.backup_time, setTime, timeInvalid)}
        {field(
          'daily',
          t('storage.backup.keepDaily'),
          daily ?? String(current.keep_daily),
          setDaily,
          keepInvalid,
        )}
        {field(
          'weekly',
          t('storage.backup.keepWeekly'),
          weekly ?? String(current.keep_weekly),
          setWeekly,
          keepInvalid,
        )}
      </div>
      {timeInvalid ? <p className="text-small text-danger">{t('storage.backup.time.invalid')}</p> : null}
      {keepInvalid ? <p className="text-small text-danger">{t('storage.backup.keep.invalid')}</p> : null}
      <Button variant="secondary" loading={save.isPending} className="w-fit" onClick={submit}>
        {t('storage.save')}
      </Button>
      {save.isError ? <ErrorState error={save.error} /> : null}
    </div>
  );
}

function BackupList() {
  const { t, formatDate, formatBytes } = useT();
  const backups = useBackups();
  const run = useRunBackup();
  const list = backups.data;
  if (!list) return null;
  const running = list.running || run.isPending;
  return (
    <div className="flex flex-col gap-3">
      {list.location_state !== 'ok' ? <p className="text-small">{t('storage.unavailable.note')}</p> : null}
      {list.last_error_code ? <p className="text-small text-danger">{t('storage.backup.failed')}</p> : null}
      {list.items.length === 0 ? (
        <p className="text-body text-text-muted">{t('storage.backup.empty')}</p>
      ) : (
        <ul className="m-0 list-none border-t border-border p-0">
          {list.items.map((item) => (
            <li
              key={item.name}
              className="flex items-baseline justify-between gap-3 border-b border-border py-3 text-small"
            >
              <span>
                <bdi>
                  {t('storage.backup.item', {
                    date: formatDate(item.created_at),
                    size: formatBytes(item.size_bytes),
                  })}
                </bdi>
              </span>
              <span className="text-text-muted">
                {item.verified ? t('storage.backup.verified') : t('storage.backup.unverified')}
              </span>
            </li>
          ))}
        </ul>
      )}
      {list.next_run_at ? (
        <p className="text-small text-text-muted">
          {t('storage.backup.next', { time: formatDate(list.next_run_at) })}
        </p>
      ) : null}
      <div className="flex flex-wrap items-center gap-3">
        <Button variant="secondary" loading={running} onClick={() => run.mutate()}>
          {t('storage.backup.now')}
        </Button>
        <p role="status" className="text-small text-text-muted">
          {running ? t('storage.backup.running') : ''}
        </p>
      </div>
      {run.isError ? <ErrorState error={run.error} /> : null}
    </div>
  );
}
