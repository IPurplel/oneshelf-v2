import { Lock } from 'lucide-react';
import { type ReactNode, useEffect, useState } from 'react';
import { Link } from 'react-router';
import { useSession } from '../../api/session';
import type { Monitor } from '../../api/types';
import { NotFoundScreen } from '../../app/RouteFallback';
import { Button } from '../../components/Button';
import { Dialog } from '../../components/Dialog';
import { ErrorState } from '../../components/ErrorState';
import { Sheet } from '../../components/Sheet';
import { Skeleton } from '../../components/Skeleton';
import { useT } from '../../i18n';
import { SettingGroup, SettingRow } from '../settings/SettingRow';
import { AccountRow } from './AccountRow';
import { AccountSheet, DefaultsForm } from './AccountSheet';
import { isLocked, useDeleteFiles, useLockMonitor, useMonitor, useSaveDefaults } from './hooks';
import { GIB } from './limits';
import { Meter } from './Meter';
import { UnlockForm } from './UnlockForm';

/** `/monitor` (ARCHITECTURE §4.7): the owner's own page, behind the PIN each time. For anyone else it does not exist;
 * the server answers 404 too. */
export default function MonitorScreen() {
  const { t } = useT();
  const isOwner = useSession().data?.profile?.is_owner === true;
  const monitor = useMonitor(isOwner);
  const lock = useLockMonitor();
  const title = t('monitor.title');
  useEffect(() => {
    if (!isOwner) return;
    const before = document.title;
    document.title = title;
    return () => {
      document.title = before;
    };
  }, [title, isOwner]);

  if (!isOwner) return <NotFoundScreen />;
  const locked = isLocked(monitor.error); // even if an earlier answer is still in memory
  return (
    <div className="mx-auto flex w-full max-w-(--page-max) flex-col gap-6 px-4 py-6 md:px-5 lg:px-8 lg:py-7">
      <header className="flex flex-col gap-2">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <h1 className="text-title-2 font-semibold">{title}</h1>
          {monitor.data && !locked ? (
            <Button icon={Lock} loading={lock.isPending} onClick={() => lock.mutate()}>
              {t('monitor.lock')}
            </Button>
          ) : null}
        </div>
        {locked ? null : <p className="max-w-prose text-small text-text-muted">{t('monitor.lead')}</p>}
        {lock.isError ? <ErrorState error={lock.error} /> : null}
      </header>
      {locked ? (
        <UnlockForm />
      ) : monitor.data ? (
        <Opened data={monitor.data} />
      ) : monitor.isError ? (
        <ErrorState error={monitor.error} onRetry={() => monitor.refetch()} />
      ) : (
        <Skeleton className="h-60 w-full" />
      )}
    </div>
  );
}

function Figure({ label, children, note }: { label: string; children: ReactNode; note?: ReactNode }) {
  return (
    <div className="flex min-w-0 flex-col gap-1 border-b border-border py-3">
      <dt className="text-small text-text-muted">{label}</dt>
      <dd className="m-0 flex flex-col gap-2 text-title-3 font-semibold tabular-nums">
        <span>
          <bdi>{children}</bdi>
          {note ? <span className="ms-2 text-small font-normal text-text-muted">{note}</span> : null}
        </span>
      </dd>
    </div>
  );
}

function Opened({ data }: { data: Monitor }) {
  const { t, tn, formatBytes, formatNumber } = useT();
  const [managing, setManaging] = useState<string | null>(null);
  /** an account id, or null for the files of accounts removed since */
  const [deleting, setDeleting] = useState<{ accountId: string | null } | null>(null);
  const [editing, setEditing] = useState(false);
  const saveDefaults = useSaveDefaults();
  const removeFiles = useDeleteFiles();
  const { defaults, deleted_accounts: gone } = data;
  const account = data.accounts.find((a) => a.id === managing);
  const target = data.accounts.find((a) => a.id === deleting?.accountId);
  const files = target ? target.files : gone.files;
  const size = formatBytes(target ? target.used_bytes : gone.bytes);
  const total = defaults.others_total_gib * GIB;
  const closeDelete = () => {
    setDeleting(null);
    removeFiles.reset();
  };

  return (
    <>
      <dl className="m-0 grid border-t border-border sm:grid-cols-3 sm:gap-x-6">
        <Figure
          label={t('monitor.free')}
          note={
            data.disk_total_bytes === null
              ? null
              : t('monitor.free.of', { total: formatBytes(data.disk_total_bytes) })
          }
        >
          {data.disk_free_bytes === null ? t('monitor.free.unknown') : formatBytes(data.disk_free_bytes)}
        </Figure>
        <Figure label={t('monitor.saved')}>{formatBytes(data.saved_bytes)}</Figure>
        <div className="flex flex-col gap-1 border-b border-border py-3">
          <dt className="text-small text-text-muted">{t('monitor.others')}</dt>
          <dd className="m-0 flex flex-col gap-2 text-title-3 font-semibold tabular-nums">
            <bdi>{t('monitor.of', { used: formatBytes(data.others_bytes), limit: formatBytes(total) })}</bdi>
            <Meter value={data.others_bytes} limit={total} />
          </dd>
        </div>
      </dl>
      {data.downloads_paused ? (
        <p className="text-body">
          {t('monitor.paused')} <Link to="/settings/storage">{t('monitor.paused.link')}</Link>
        </p>
      ) : null}

      <section aria-labelledby="monitor-accounts" className="flex flex-col gap-2">
        <h2 id="monitor-accounts" className="text-title-3 font-semibold">
          {t('monitor.accounts')}
        </h2>
        <ul className="m-0 flex list-none flex-col divide-y divide-border border-y border-border p-0">
          {data.accounts.map((a) => (
            <AccountRow key={a.id} account={a} defaults={defaults} onManage={() => setManaging(a.id)} />
          ))}
        </ul>
        {data.accounts.every((a) => a.is_owner) ? (
          <p className="text-body">{t('monitor.accounts.empty')}</p>
        ) : null}
        {gone.files > 0 ? (
          <div className="flex flex-wrap items-center justify-between gap-3 py-2">
            <p className="text-body">
              {tn('monitor.deleted', gone.files, { size: formatBytes(gone.bytes) })}
            </p>
            <Button onClick={() => setDeleting({ accountId: null })}>{t('monitor.deleted.delete')}</Button>
          </div>
        ) : null}
      </section>

      <div className="flex flex-col gap-3 lg:max-w-160">
        <SettingGroup title={t('monitor.defaults')} description={t('monitor.defaults.hint')}>
          <SettingRow label={t('monitor.defaults.space')}>
            <bdi className="tabular-nums">{formatBytes(defaults.storage_gib * GIB)}</bdi>
          </SettingRow>
          <SettingRow label={t('monitor.defaults.daily')}>
            <bdi className="tabular-nums">{formatNumber(defaults.downloads_per_day)}</bdi>
          </SettingRow>
          <SettingRow label={t('monitor.defaults.total')}>
            <bdi className="tabular-nums">{formatBytes(total)}</bdi>
          </SettingRow>
        </SettingGroup>
        <Button
          className="w-fit"
          onClick={() => {
            saveDefaults.reset();
            setEditing(true);
          }}
        >
          {t('monitor.defaults.change')}
        </Button>
      </div>

      <nav aria-label={t('settingsNav.group.shortcuts')} className="flex flex-wrap gap-x-6 text-body">
        <Link to="/settings/profiles" className="inline-flex min-h-11 items-center">
          {t('monitor.links.signUp')}
        </Link>
        <Link to="/downloads" className="inline-flex min-h-11 items-center">
          {t('monitor.links.downloads')}
        </Link>
      </nav>

      <Sheet open={account !== undefined} onClose={() => setManaging(null)} title={account?.name ?? ''}>
        {account ? (
          <AccountSheet
            key={account.id}
            account={account}
            defaults={defaults}
            onDone={() => setManaging(null)}
            onDeleteFiles={() => {
              setManaging(null);
              setDeleting({ accountId: account.id });
            }}
          />
        ) : null}
      </Sheet>

      <Sheet open={editing} onClose={() => setEditing(false)} title={t('monitor.defaults')}>
        {editing ? (
          <DefaultsForm
            defaults={defaults}
            loading={saveDefaults.isPending}
            error={saveDefaults.error}
            onCancel={() => setEditing(false)}
            onSave={(value) => saveDefaults.mutate(value, { onSuccess: () => setEditing(false) })}
          />
        ) : null}
      </Sheet>

      <Dialog
        open={deleting !== null}
        onClose={closeDelete}
        title={target ? t('monitor.files.title', { name: target.name }) : t('monitor.files.titleDeleted')}
      >
        <p className="text-body">{tn('monitor.files.body', files, { size })}</p>
        {removeFiles.isError ? <ErrorState error={removeFiles.error} /> : null}
        {removeFiles.data === false ? (
          <p role="alert" className="text-body text-danger">
            {t('monitor.files.left')}
          </p>
        ) : null}
        <div className="flex justify-end gap-2">
          <Button variant="quiet" onClick={closeDelete}>
            {t('common.cancel')}
          </Button>
          <Button
            variant="danger"
            loading={removeFiles.isPending}
            onClick={() =>
              deleting &&
              removeFiles.mutate(
                { accountId: deleting.accountId, files },
                { onSuccess: (all) => (all ? closeDelete() : undefined) },
              )
            }
          >
            {t('monitor.files.confirm')}
          </Button>
        </div>
      </Dialog>
    </>
  );
}
