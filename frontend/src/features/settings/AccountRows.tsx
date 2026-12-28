import { useQuery } from '@tanstack/react-query';
import { useEffect, useState } from 'react';
import { api } from '../../api/client';
import { keys } from '../../api/keys';
import type { Person, Profile } from '../../api/types';
import { Button } from '../../components/Button';
import { Dialog } from '../../components/Dialog';
import { ErrorState } from '../../components/ErrorState';
import { useT } from '../../i18n';
import { useSignOut } from '../profiles/accounts';
import { OwnAccountForm } from '../profiles/OwnAccountForm';
import { SettingGroup, SettingRow } from './SettingRow';

const SAVED_MS = 1500;

/** When the account was made, in small text (owner request, 2026-12-23). */
export function AccountCreated({ profile }: { profile: Profile }) {
  const { t, formatDate } = useT();
  return (
    <time dateTime={profile.created_at} className="text-caption text-text-muted">
      {t('accounts.created', { when: formatDate(profile.created_at, 'datetime') })}
    </time>
  );
}

/** Settings › My profile, while accounts are on: how this person signs in, and leaving this device. */
export function AccountRows({ profile }: { profile: Profile }) {
  const { t } = useT();
  const account = useQuery({
    queryKey: keys.myAccount,
    queryFn: ({ signal }) => api.get<Person>('/api/me/account', { signal }),
  });
  const signOut = useSignOut(profile.id);
  const [open, setOpen] = useState(false);
  const [saved, setSaved] = useState(false);
  useEffect(() => {
    if (!saved) return;
    const timer = setTimeout(() => setSaved(false), SAVED_MS);
    return () => clearTimeout(timer);
  }, [saved]);

  const username = account.data?.has_password ? account.data.username : null;
  return (
    <SettingGroup title={t('accounts.own.group')}>
      {account.isError ? <ErrorState error={account.error} onRetry={() => account.refetch()} /> : null}
      <SettingRow
        label={t('accounts.own.row')}
        description={
          account.data ? (
            <span className="flex flex-col">
              <span>{username === null ? t('accounts.own.none') : <bdi>{username}</bdi>}</span>
              <AccountCreated profile={profile} />
            </span>
          ) : undefined
        }
      >
        <Button
          variant="secondary"
          disabled={!account.data}
          success={saved}
          successLabel={t('accounts.own.saved')}
          onClick={() => setOpen(true)}
        >
          {t(account.data && username === null ? 'accounts.own.choose' : 'accounts.own.change')}
        </Button>
      </SettingRow>
      {username === null ? null : ( // without a password they could not come back in
        <SettingRow label={t('accounts.signOut.row')} description={t('accounts.signOut.hint')}>
          <Button
            variant="secondary"
            aria-label={t('accounts.signOut.row')}
            loading={signOut.isPending}
            onClick={() => signOut.mutate()}
          >
            {t('accounts.signOut.button')}
          </Button>
        </SettingRow>
      )}
      {signOut.isError ? <ErrorState error={signOut.error} /> : null}
      <Dialog open={open} onClose={() => setOpen(false)} title={t('accounts.own.title')}>
        {open ? (
          <OwnAccountForm
            username={username}
            submitLabel={t('accounts.save')}
            onCancel={() => setOpen(false)}
            onDone={() => {
              setOpen(false);
              setSaved(true);
            }}
          />
        ) : null}
      </Dialog>
    </SettingGroup>
  );
}

/** Owner, while accounts are off: what turning them on does, and the owner's own username and password. */
export function TurnOnAccounts() {
  const { t } = useT();
  const [open, setOpen] = useState(false);
  return (
    <SettingGroup className="border-t border-border pt-1">
      <SettingRow label={t('accounts.on.title')} description={t('accounts.on.body')}>
        <Button variant="secondary" onClick={() => setOpen(true)}>
          {t('accounts.on.button')}
        </Button>
      </SettingRow>
      <Dialog open={open} onClose={() => setOpen(false)} title={t('accounts.on.dialog')}>
        <p className="text-body">{t('accounts.on.dialogBody')}</p>
        {open ? (
          <OwnAccountForm
            username={null}
            submitLabel={t('accounts.on.submit')}
            onCancel={() => setOpen(false)}
            onDone={() => setOpen(false)}
          />
        ) : null}
      </Dialog>
    </SettingGroup>
  );
}
