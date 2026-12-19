import { useId, useState } from 'react';
import { ApiError } from '../../api/client';
import type { RootKind, StorageRoot } from '../../api/types';
import { useToast } from '../../app/toast';
import { Button } from '../../components/Button';
import { Dialog } from '../../components/Dialog';
import { ErrorState } from '../../components/ErrorState';
import { Skeleton } from '../../components/Skeleton';
import { useT } from '../../i18n';
import type { StringKey } from '../../i18n/strings';
import { normalizeDigits } from '../../lib/digits';
import { useAdoptRoot, useFilesSettings, useSaveFilesSettings, useStorage } from './filesHooks';
import { Switch } from './Switch';

const MIN_FREE_RANGE = [1, 10_000] as const;
const ROOT_ORDER: RootKind[] = ['data', 'cache', 'content', 'backup'];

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
    <div className="flex flex-col gap-5">
      <ul className="m-0 list-none border-t border-border p-0">
        {roots.map((root) => (
          <li key={root.kind} className="flex flex-col gap-1 border-b border-border py-3">
            <div className="flex items-baseline justify-between gap-3">
              <h3 className="text-lead font-medium">{t(`storage.root.${root.kind}`)}</h3>
              <span className="text-small">{t(`storage.state.${root.state}`)}</span>
            </div>
            {root.state === 'ok' ? <p className="text-small text-text-muted">{space(root)}</p> : null}
            {root.state === 'unavailable' ? (
              <p className="text-small">{t('storage.unavailable.note')}</p>
            ) : null}
            {root.state === 'unadopted' ? <p className="text-small">{t('storage.unadopted.note')}</p> : null}
            {root.state === 'unavailable' ? (
              <Button
                variant="secondary"
                size="sm"
                className="mt-1 w-fit"
                onClick={() => setAdopting(root.kind)}
              >
                {t('storage.adopt')}
              </Button>
            ) : null}
          </li>
        ))}
      </ul>
      <p className="text-small text-text-muted">
        {t('storage.content.totals', {
          files: formatNumber(status.content_files),
          size: formatBytes(status.content_bytes),
        })}
      </p>
      {status.strays > 0 ? (
        <p className="text-small text-text-muted">{tn('storage.strays', status.strays)}</p>
      ) : null}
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
  const toast = useToast();
  const settings = useFilesSettings();
  const save = useSaveFilesSettings();
  const fieldId = useId();
  const [draft, setDraft] = useState<string | null>(null);
  const [invalid, setInvalid] = useState(false);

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
          toast.confirm(t('storage.saved'));
        },
      },
    );
  };

  return (
    <div className="flex flex-col gap-4">
      <Switch
        label={t('storage.paused')}
        description={t('storage.paused.hint')}
        checked={current.downloads_paused}
        disabled={save.isPending}
        onChange={(downloads_paused) => save.mutate({ ...current, downloads_paused })}
      />
      <div className="flex flex-col gap-1">
        <label htmlFor={fieldId} className="text-small font-medium">
          {t('storage.minFree')}
        </label>
        <div className="flex items-start gap-2">
          <input
            id={fieldId}
            type="text"
            inputMode="numeric"
            dir="ltr"
            value={value}
            aria-invalid={invalid || undefined}
            aria-describedby={`${fieldId}-hint`}
            onChange={(event) => setDraft(event.target.value)}
            className="min-h-11 w-32 rounded-control border border-border-strong bg-surface-sunk px-3"
          />
          <Button variant="secondary" loading={save.isPending} onClick={submit}>
            {t('storage.save')}
          </Button>
        </div>
        <p id={`${fieldId}-hint`} className="text-small text-text-muted">
          {invalid ? t('storage.minFree.invalid') : t('storage.minFree.hint')}
        </p>
      </div>
      {save.isError ? <ErrorState error={save.error} /> : null}
    </div>
  );
}
