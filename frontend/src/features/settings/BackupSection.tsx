import { useId, useState } from 'react';
import type { FilesSettings, UiLanguage } from '../../api/types';
import { useToast } from '../../app/toast';
import { Button } from '../../components/Button';
import { ErrorState } from '../../components/ErrorState';
import { Skeleton } from '../../components/Skeleton';
import { useT } from '../../i18n';
import { LOCALE } from '../../i18n/format';
import { cx } from '../../lib/cx';
import { normalizeDigits } from '../../lib/digits';
import { useBackups, useFilesSettings, useRunBackup, useSaveFilesSettings } from './filesHooks';
import { SettingGroup, SettingRow } from './SettingRow';

const TIME = /^(\d{1,2})[:.٫\s]?(\d{2})$/;
/** "٤:٣٠", "4:30", "4.30" and "0430" are all 04:30; null when it is not a time of day. */
export const normalizeTime = (input: string): string | null => {
  const m = TIME.exec(normalizeDigits(input.trim()));
  if (!m) return null;
  const hh = Number(m[1]);
  const mm = Number(m[2]);
  if (hh > 23 || mm > 59) return null;
  return `${String(hh).padStart(2, '0')}:${String(mm).padStart(2, '0')}`;
};
const DAILY = [1, 60] as const;
const WEEKLY = [0, 52] as const;
const inRange = (value: string, [lo, hi]: readonly [number, number]) => {
  const n = Number(normalizeDigits(value.trim()));
  return value.trim() !== '' && Number.isInteger(n) && n >= lo && n <= hi ? n : null;
};

const dateTime = (lang: UiLanguage) =>
  new Intl.DateTimeFormat(LOCALE[lang], {
    year: 'numeric',
    month: 'short',
    day: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
    hour12: false,
  });

/** Owner: nightly backup switch, time and retention, the list of backups and "Back up now" (E55, E56). */
export function BackupSection() {
  const { t } = useT();
  const settings = useFilesSettings();
  const backups = useBackups();
  if (settings.isPending || backups.isPending) return <Skeleton className="h-48 w-full" />;
  if (settings.isError) return <ErrorState error={settings.error} onRetry={() => settings.refetch()} />;
  if (backups.isError) return <ErrorState error={backups.error} onRetry={() => backups.refetch()} />;
  return (
    <SettingGroup title={t('settingsServer.group.backups')}>
      <BackupSettings current={settings.data} />
      <BackupList />
    </SettingGroup>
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
    const nextTime = normalizeTime(time ?? current.backup_time);
    const d = inRange(daily ?? String(current.keep_daily), DAILY);
    const w = inRange(weekly ?? String(current.keep_weekly), WEEKLY);
    const badTime = nextTime === null;
    setTimeInvalid(badTime);
    setKeepInvalid(d === null || w === null);
    if (nextTime === null || d === null || w === null) return;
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

  const field = (
    name: string,
    label: string,
    value: string,
    set: (v: string) => void,
    invalid: boolean,
    errorId: string,
    errorText: string | null,
    inputMode: 'numeric' | 'text' = 'numeric',
  ) => (
    <SettingRow
      label={<label htmlFor={`${id}-${name}`}>{label}</label>}
      description={
        invalid && errorText ? (
          <span id={errorId} className="text-danger">
            {errorText}
          </span>
        ) : undefined
      }
    >
      <input
        id={`${id}-${name}`}
        type="text"
        inputMode={inputMode}
        dir="ltr"
        value={value}
        aria-invalid={invalid || undefined}
        aria-describedby={invalid ? errorId : undefined}
        onChange={(event) => set(event.target.value)}
        className="min-h-11 w-28 rounded-control border border-border-strong bg-surface-sunk px-3"
      />
    </SettingRow>
  );

  return (
    <>
      <SettingRow label={t('storage.backup.enabled')} labelId={`${id}-enabled`}>
        <button
          type="button"
          role="switch"
          aria-checked={current.backup_enabled}
          aria-labelledby={`${id}-enabled`}
          disabled={save.isPending}
          onClick={() => save.mutate({ ...current, backup_enabled: !current.backup_enabled })}
          className={cx(
            'relative inline-flex h-7 w-12 shrink-0 items-center rounded-round border border-border-strong p-0.5',
            'transition-colors duration-(--dur-fast) ease-standard disabled:cursor-not-allowed disabled:opacity-50',
            current.backup_enabled ? 'bg-text' : 'bg-surface-sunk',
          )}
        >
          <span
            aria-hidden="true"
            className={cx(
              'size-5 rounded-round transition-transform duration-(--dur-fast) ease-standard',
              current.backup_enabled ? 'bg-bg' : 'bg-border-strong',
            )}
            style={{
              transform: current.backup_enabled ? 'translateX(calc(var(--dir-sign) * 20px))' : undefined,
            }}
          />
        </button>
      </SettingRow>
      {field(
        'time',
        t('storage.backup.time'),
        time ?? current.backup_time,
        setTime,
        timeInvalid,
        `${id}-time-error`,
        t('storage.backup.time.invalid'),
        'text',
      )}
      {field(
        'daily',
        t('storage.backup.keepDaily'),
        daily ?? String(current.keep_daily),
        setDaily,
        keepInvalid,
        `${id}-keep-error`,
        t('storage.backup.keep.invalid'),
      )}
      {field(
        'weekly',
        t('storage.backup.keepWeekly'),
        weekly ?? String(current.keep_weekly),
        setWeekly,
        keepInvalid,
        `${id}-keep-error`,
        null,
      )}
      <SettingRow label={t('storage.save')}>
        <Button variant="secondary" loading={save.isPending} onClick={submit}>
          {t('storage.save')}
        </Button>
      </SettingRow>
      {save.isError ? (
        <div className="py-3">
          <ErrorState error={save.error} />
        </div>
      ) : null}
    </>
  );
}

function BackupList() {
  const { t, lang, formatBytes } = useT();
  const formatWhen = (iso: string) => dateTime(lang).format(new Date(iso));
  const backups = useBackups();
  const run = useRunBackup();
  const list = backups.data;
  if (!list) return null;
  const running = list.running || run.isPending;
  return (
    <>
      {list.location_state === 'unavailable' ? (
        <p className="py-3 text-small">{t('storage.unavailable.note')}</p>
      ) : null}
      {list.last_error_code ? (
        <p className="py-3 text-small text-danger">{t('storage.backup.failed')}</p>
      ) : null}
      <SettingRow
        label={t('storage.backup.now')}
        description={
          list.next_run_at ? t('storage.backup.next', { time: formatWhen(list.next_run_at) }) : undefined
        }
      >
        <div className="flex flex-wrap items-center gap-3">
          <p role="status" className="text-small text-text-muted">
            {running ? t('storage.backup.running') : ''}
          </p>
          <Button variant="secondary" loading={running} onClick={() => run.mutate()}>
            {t('storage.backup.now')}
          </Button>
        </div>
      </SettingRow>
      {run.isError ? (
        <div className="py-3">
          <ErrorState error={run.error} />
        </div>
      ) : null}
      {list.items.length === 0 ? (
        <p className="py-3 text-body text-text-muted">{t('storage.backup.empty')}</p>
      ) : (
        <ul className="m-0 flex list-none flex-col divide-y divide-border p-0">
          {list.items.map((item) => (
            <li key={item.name} className="flex items-baseline justify-between gap-3 py-3 text-small">
              <span>
                <bdi>
                  {t('storage.backup.item', {
                    date: formatWhen(item.created_at),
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
    </>
  );
}
