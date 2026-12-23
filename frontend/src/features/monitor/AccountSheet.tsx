import { type FormEvent, useState } from 'react';
import type { MonitorAccount, MonitorDefaults } from '../../api/types';
import { Button } from '../../components/Button';
import { ErrorState } from '../../components/ErrorState';
import { useT } from '../../i18n';
import { Switch } from '../settings/Switch';
import { useCancelDownloads, useSaveLimits } from './hooks';
import { LimitField } from './LimitField';
import { parseLimit } from './limits';

const text = (n: number | null): string => (n === null ? '' : String(n));

/** The owner steps in: this account's own limits, stop its downloads, suspend it, or clear what it left behind. */
export function AccountSheet({
  account,
  defaults,
  onDone,
  onDeleteFiles,
}: {
  account: MonitorAccount;
  defaults: MonitorDefaults;
  onDone: () => void;
  onDeleteFiles: () => void;
}) {
  const { t, tn, formatBytes, formatNumber } = useT();
  const [space, setSpace] = useState(text(account.storage_gib));
  const [daily, setDaily] = useState(text(account.downloads_per_day));
  const [blocked, setBlocked] = useState(account.downloads_blocked);
  const [suspended, setSuspended] = useState(account.suspended);
  const [checked, setChecked] = useState(false);
  const save = useSaveLimits(account.id);
  const cancel = useCancelDownloads(account.id);

  const submit = (event: FormEvent) => {
    event.preventDefault();
    if (save.isPending) return;
    setChecked(true);
    const storage_gib = parseLimit(space);
    const downloads_per_day = parseLimit(daily);
    if (storage_gib === undefined || downloads_per_day === undefined) return;
    save.mutate(
      { storage_gib, downloads_per_day, downloads_blocked: blocked, suspended },
      { onSuccess: onDone },
    );
  };

  return (
    <form onSubmit={submit} noValidate className="flex flex-col gap-4">
      <Switch
        label={t('monitor.block')}
        description={t('monitor.block.hint')}
        checked={blocked}
        onChange={setBlocked}
      />
      <Switch
        label={t('monitor.suspend')}
        description={t('monitor.suspend.hint')}
        checked={suspended}
        onChange={setSuspended}
      />
      <LimitField
        label={t('monitor.limit.space')}
        value={space}
        onChange={setSpace}
        fallback={formatNumber(defaults.storage_gib)}
        checked={checked}
      />
      <LimitField
        label={t('monitor.limit.daily')}
        value={daily}
        onChange={setDaily}
        fallback={formatNumber(defaults.downloads_per_day)}
        checked={checked}
      />
      {save.isError ? <ErrorState error={save.error} /> : null}
      <div className="flex justify-end gap-2">
        <Button variant="quiet" onClick={onDone}>
          {t('common.cancel')}
        </Button>
        <Button type="submit" variant="primary" loading={save.isPending}>
          {t('monitor.save')}
        </Button>
      </div>
      {account.active_downloads > 0 || account.files > 0 ? (
        <div className="flex flex-col gap-3 border-t border-border pt-4">
          {account.active_downloads > 0 ? (
            <div className="flex flex-wrap items-center justify-between gap-2">
              <span className="text-small text-text-muted">
                {tn('monitor.waiting', account.active_downloads)}
              </span>
              <Button loading={cancel.isPending} onClick={() => cancel.mutate()}>
                {t('monitor.cancel')}
              </Button>
            </div>
          ) : null}
          {cancel.isError ? <ErrorState error={cancel.error} /> : null}
          {account.files > 0 ? (
            <div className="flex flex-wrap items-center justify-between gap-2">
              <span className="text-small text-text-muted">
                <bdi>{formatBytes(account.used_bytes)}</bdi>
              </span>
              <Button onClick={onDeleteFiles}>{t('monitor.files.delete')}</Button>
            </div>
          ) : null}
        </div>
      ) : null}
    </form>
  );
}

/** The general limits, for every account without its own. */
export function DefaultsForm({
  defaults,
  loading,
  error,
  onSave,
  onCancel,
}: {
  defaults: MonitorDefaults;
  loading: boolean;
  error: unknown;
  onSave: (value: MonitorDefaults) => void;
  onCancel: () => void;
}) {
  const { t } = useT();
  const [space, setSpace] = useState(String(defaults.storage_gib));
  const [daily, setDaily] = useState(String(defaults.downloads_per_day));
  const [total, setTotal] = useState(String(defaults.others_total_gib));
  const [checked, setChecked] = useState(false);

  const submit = (event: FormEvent) => {
    event.preventDefault();
    setChecked(true);
    const [storage_gib, downloads_per_day, others_total_gib] = [space, daily, total].map(parseLimit);
    if (storage_gib == null || downloads_per_day == null || others_total_gib == null) return;
    onSave({ storage_gib, downloads_per_day, others_total_gib });
  };

  return (
    <form onSubmit={submit} noValidate className="flex flex-col gap-4">
      <LimitField label={t('monitor.limit.space')} value={space} onChange={setSpace} checked={checked} />
      <LimitField label={t('monitor.limit.daily')} value={daily} onChange={setDaily} checked={checked} />
      <LimitField
        label={t('monitor.defaults.totalField')}
        value={total}
        onChange={setTotal}
        checked={checked}
      />
      {error ? <ErrorState error={error} /> : null}
      <div className="flex justify-end gap-2">
        <Button variant="quiet" onClick={onCancel}>
          {t('common.cancel')}
        </Button>
        <Button type="submit" variant="primary" loading={loading}>
          {t('monitor.save')}
        </Button>
      </div>
    </form>
  );
}
