import { Ban, CircleAlert } from 'lucide-react';
import type { ReactNode } from 'react';
import type { MonitorAccount, MonitorDefaults } from '../../api/types';
import { Avatar } from '../../components/Avatar';
import { Button } from '../../components/Button';
import { useT } from '../../i18n';
import { accountState, dailyLimit, spaceLimit } from './limits';
import { Meter } from './Meter';

function Usage({ label, value, meter }: { label: string; value: ReactNode; meter?: ReactNode }) {
  return (
    <div className="flex min-w-0 flex-col gap-1.5">
      <span className="flex items-baseline justify-between gap-3 text-small lg:flex-col lg:items-start lg:gap-0.5">
        <span className="text-text-muted">{label}</span>
        <bdi className="font-medium tabular-nums">{value}</bdi>
      </span>
      {meter}
    </div>
  );
}

/** One account: who, what it uses of its limits, and one button to step in. */
export function AccountRow({
  account,
  defaults,
  onManage,
}: {
  account: MonitorAccount;
  defaults: MonitorDefaults;
  onManage: () => void;
}) {
  const { t, tn, formatBytes, formatDate, formatNumber } = useT();
  const state = accountState(account, defaults);
  const space = spaceLimit(account, defaults);
  const daily = dailyLimit(account, defaults);
  const mine = account.is_owner;
  const StateIcon = state === 'suspended' || state === 'blocked' ? Ban : CircleAlert;
  return (
    <li className="grid gap-4 py-4 lg:grid-cols-[minmax(0,1.5fr)_minmax(0,1fr)_minmax(0,1fr)_7rem] lg:items-center lg:gap-6">
      <div className="flex min-w-0 items-start gap-3">
        <Avatar profile={account} size="sm" />
        <div className="flex min-w-0 flex-col gap-0.5">
          <span className="flex min-w-0 flex-wrap items-baseline gap-x-2">
            <bdi className="truncate text-body font-medium">{account.name}</bdi>
            {account.username ? (
              <bdi className="truncate text-small text-text-muted">{account.username}</bdi>
            ) : null}
          </span>
          {state ? (
            <span className="flex items-center gap-1 text-small font-medium text-danger">
              <StateIcon aria-hidden="true" size={16} strokeWidth={1.75} className="shrink-0" />
              {t(`monitor.state.${state}`)}
            </span>
          ) : null}
          {mine ? <span className="text-small text-text-muted">{t('monitor.you')}</span> : null}
          <span className="text-small text-text-muted">
            {account.last_active_at
              ? t('monitor.active', { when: formatDate(account.last_active_at, 'relative') })
              : t('monitor.never')}
            {account.devices > 0 ? t('settingsNav.sep') + tn('monitor.devices', account.devices) : null}
          </span>
          {mine ? null : (
            <span className="text-small text-text-muted">
              {t('monitor.created', { when: formatDate(account.created_at) })}
            </span>
          )}
          {!mine && account.added_people > 0 ? (
            <span className="text-small text-text-muted">{tn('monitor.added', account.added_people)}</span>
          ) : null}
        </div>
      </div>
      <Usage
        label={t('monitor.space')}
        value={
          mine
            ? formatBytes(account.used_bytes)
            : t('monitor.of', { used: formatBytes(account.used_bytes), limit: formatBytes(space) })
        }
        meter={mine ? null : <Meter value={account.used_bytes} limit={space} />}
      />
      <Usage
        label={t('monitor.downloads')}
        value={
          mine
            ? formatNumber(account.downloads_24h)
            : t('monitor.of', { used: formatNumber(account.downloads_24h), limit: formatNumber(daily) })
        }
        meter={mine ? null : <Meter value={account.downloads_24h} limit={daily} />}
      />
      {mine ? (
        <span aria-hidden="true" className="hidden lg:block" />
      ) : (
        <Button
          className="w-fit lg:justify-self-end"
          aria-label={t('monitor.manage.named', { name: account.name })}
          onClick={onManage}
        >
          {t('monitor.manage')}
        </Button>
      )}
    </li>
  );
}
