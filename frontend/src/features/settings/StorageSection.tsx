import { CircleAlert, CircleCheck, CircleDashed } from 'lucide-react';
import { useEffect, useId, useRef, useState } from 'react';
import { ApiError } from '../../api/client';
import type { RootKind, StorageRoot } from '../../api/types';
import { Button } from '../../components/Button';
import { Dialog } from '../../components/Dialog';
import { ErrorState } from '../../components/ErrorState';
import { Skeleton } from '../../components/Skeleton';
import { useT } from '../../i18n';
import type { StringKey } from '../../i18n/strings';
import { cx } from '../../lib/cx';
import { normalizeDigits } from '../../lib/digits';
import { Meter } from '../monitor/Meter';
import { useAdoptRoot, useFilesSettings, useSaveFilesSettings, useStorage } from './filesHooks';
import { SettingGroup, SettingRow } from './SettingRow';
import { SwitchControl } from './Switch';

const SAVED_MS = 1500;

const MIN_FREE_RANGE = [1, 10_000] as const;
const ROOT_ORDER: RootKind[] = ['data', 'cache', 'content', 'backup'];
const STATE_ICON = { ok: CircleCheck, unavailable: CircleAlert, unadopted: CircleDashed } as const;

/** Owner: one row per storage root (state in words, free/total in <bdi>), content totals, the downloads pause switch
 * and the free-space floor (DESIGN §7 "Storage & backup"). */
export function StorageSection() {
  const { t, tn, formatBytes, formatNumber } = useT();
  const storage = useStorage();
  const [adopting, setAdopting] = useState<RootKind | null>(null);
  const adopt = useAdoptRoot();

  if (storage.isPending) return <Skeleton className="h-40 w-full" />;
  if (storage.isError) return <ErrorState error={storage.error} onRetry={() => storage.refetch()} />;
  const status = storage.data;
  const roots = ROOT_ORDER.map((kind) => status.roots.find((r) => r.kind === kind)).filter(
    (r): r is StorageRoot => r !== undefined,
  );

  const space = (root: StorageRoot) =>
    root.free_bytes === null || root.total_bytes === null ? (
      t('storage.root.spaceUnknown')
    ) : (
      <bdi>
        {t('storage.root.space', {
          free: formatBytes(root.free_bytes),
          total: formatBytes(root.total_bytes),
        })}
      </bdi>
    );

  return (
    <div className="flex flex-col gap-8">
      <div className="flex flex-col gap-2">
        <SettingGroup title={t('settingsServer.group.disks')}>
          <ul className="m-0 flex list-none flex-col divide-y divide-border p-0">
            {roots.map((root) => {
              const measured = root.state === 'ok' && root.free_bytes !== null && root.total_bytes;
              const StateIcon = STATE_ICON[root.state];
              return (
                <li key={root.kind} className="flex flex-col gap-1.5 py-3">
                  <div className="flex flex-wrap items-center justify-between gap-x-4">
                    <span className="text-body font-medium">{t(`storage.root.${root.kind}`)}</span>
                    <span
                      className={cx(
                        'flex items-center gap-1.5 text-small',
                        root.state === 'unavailable' ? 'font-medium text-danger' : 'text-text-muted',
                      )}
                    >
                      <StateIcon aria-hidden="true" size={16} strokeWidth={1.75} className="shrink-0" />
                      {t(`storage.state.${root.state}`)}
                    </span>
                  </div>
                  {root.state === 'ok' ? (
                    <p className="text-small text-text-muted tabular-nums">{space(root)}</p>
                  ) : (
                    <p className="max-w-prose text-small text-text-muted">
                      {t(
                        root.state === 'unavailable' ? 'storage.unavailable.note' : 'storage.unadopted.note',
                      )}
                    </p>
                  )}
                  {measured ? (
                    <Meter
                      value={(root.total_bytes ?? 0) - (root.free_bytes ?? 0)}
                      limit={root.total_bytes ?? 0}
                    />
                  ) : null}
                  {root.state === 'unavailable' ? (
                    <Button variant="secondary" className="w-fit" onClick={() => setAdopting(root.kind)}>
                      {t('storage.adopt')}
                    </Button>
                  ) : null}
                </li>
              );
            })}
          </ul>
        </SettingGroup>
        <p className="text-small text-text-muted">
          {t('storage.content.totals', {
            files: formatNumber(status.content_files),
            size: formatBytes(status.content_bytes),
          })}
        </p>
        {status.strays > 0 ? (
          <p className="text-small text-text-muted">{tn('storage.strays', status.strays)}</p>
        ) : null}
      </div>
      <DownloadControls />
      <Dialog
        open={adopting !== null}
        onClose={() => {
          setAdopting(null);
          adopt.reset();
        }}
        title={t('storage.adopt.title')}
        description={t('storage.adopt.body')}
      >
        <div className="flex flex-col gap-3 p-1">
          {adopt.isError ? <AdoptError error={adopt.error} /> : null}
          <div className="flex flex-wrap justify-end gap-2">
            <Button
              variant="quiet"
              onClick={() => {
                setAdopting(null);
                adopt.reset();
              }}
            >
              {t('common.cancel')}
            </Button>
            <Button
              variant="primary"
              loading={adopt.isPending}
              onClick={() => {
                if (adopting) adopt.mutate(adopting, { onSuccess: () => setAdopting(null) });
              }}
            >
              {t('storage.adopt.confirm')}
            </Button>
          </div>
        </div>
      </Dialog>
    </div>
  );
}

const ADOPT_REFUSALS = ['files_on_missing_disk', 'not_empty', 'already_ok', 'content_unavailable'];

/** E51 409 reasons are sentences; any other failure is the usual error text. */
function AdoptError({ error }: { error: unknown }) {
  const { t } = useT();
  const reason = error instanceof ApiError ? error.body?.reason : undefined;
  if (reason && ADOPT_REFUSALS.includes(reason))
    return (
      <p role="alert" className="text-body">
        {t(`storage.adopt.refused.${reason}` as StringKey)}
      </p>
    );
  return <ErrorState error={error} />;
}

function DownloadControls() {
  const { t } = useT();
  const settings = useFilesSettings();
  const save = useSaveFilesSettings();
  const fieldId = useId();
  const [draft, setDraft] = useState<string | null>(null);
  const [invalid, setInvalid] = useState(false);
  const [saved, setSaved] = useState(false);
  const timer = useRef<ReturnType<typeof setTimeout> | undefined>(undefined);
  useEffect(() => () => clearTimeout(timer.current), []);

  if (settings.isPending) return <Skeleton className="h-24 w-full" />;
  if (settings.isError) return <ErrorState error={settings.error} onRetry={() => settings.refetch()} />;
  const current = settings.data;
  const value = draft ?? String(current.content_min_free_gib);

  const submit = () => {
    const n = Number(normalizeDigits(value.trim()));
    if (!Number.isInteger(n) || n < MIN_FREE_RANGE[0] || n > MIN_FREE_RANGE[1]) {
      setInvalid(true);
      return;
    }
    setInvalid(false);
    save.mutate(
      { ...current, content_min_free_gib: n },
      {
        onSuccess: () => {
          setDraft(null);
          clearTimeout(timer.current);
          setSaved(true);
          timer.current = setTimeout(() => setSaved(false), SAVED_MS);
        },
      },
    );
  };

  return (
    <SettingGroup title={t('settingsServer.group.safety')}>
      <SettingRow
        label={t('storage.paused')}
        description={t('storage.paused.hint')}
        labelId={`${fieldId}-paused`}
      >
        <SwitchControl
          checked={current.downloads_paused}
          labelledBy={`${fieldId}-paused`}
          disabled={save.isPending}
          onChange={(paused) => save.mutate({ ...current, downloads_paused: paused })}
        />
      </SettingRow>
      <SettingRow
        stack
        label={<label htmlFor={fieldId}>{t('storage.minFree')}</label>}
        description={
          <span id={`${fieldId}-hint`} className={invalid ? 'text-danger' : undefined}>
            {invalid ? t('storage.minFree.invalid') : t('storage.minFree.hint')}
          </span>
        }
      >
        <div className="flex items-center gap-2">
          <input
            id={fieldId}
            type="text"
            inputMode="numeric"
            dir="ltr"
            value={value}
            aria-invalid={invalid || undefined}
            aria-describedby={`${fieldId}-hint`}
            onChange={(event) => setDraft(event.target.value)}
            className="min-h-11 w-24 rounded-control border border-border-strong bg-surface px-3 tabular-nums"
          />
          <Button
            variant="secondary"
            loading={save.isPending}
            success={saved}
            successLabel={t('storage.saved')}
            onClick={submit}
          >
            {t('storage.save')}
          </Button>
        </div>
      </SettingRow>
      {save.isError ? (
        <div className="py-3">
          <ErrorState error={save.error} />
        </div>
      ) : null}
    </SettingGroup>
  );
}
