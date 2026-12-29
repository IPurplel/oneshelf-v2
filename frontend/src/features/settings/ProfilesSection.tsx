import { useState } from 'react';
import { ApiError } from '../../api/client';
import { useSession } from '../../api/session';
import type { Person } from '../../api/types';
import { Avatar } from '../../components/Avatar';
import { Button } from '../../components/Button';
import { Dialog } from '../../components/Dialog';
import { ErrorState } from '../../components/ErrorState';
import { Sheet } from '../../components/Sheet';
import { Skeleton } from '../../components/Skeleton';
import { useT } from '../../i18n';
import { useSetSignUpOpen } from '../profiles/accounts';
import { ItemMenu } from '../shelf/ItemMenu';
import { TurnOnAccounts } from './AccountRows';
import { ContentFilterEditor } from './ContentFilterEditor';
import { HiddenSourcesEditor } from './HiddenSourcesEditor';
import { useCreateProfile, useDeleteProfile, useEditProfile, usePeople } from './hooks';
import { PersonAccountForm } from './PersonAccountForm';
import { ProfileForm } from './ProfileForm';
import { SettingGroup } from './SettingRow';
import { Switch } from './Switch';
import { VerifyPassword } from './VerifyPassword';

/** The people the current profile added: list, add, edit, delete, how they sign in, and what they may see. For the
 * owner that includes their own row; for someone the owner lets add their family, only that family (§4.6). */
export function ProfilesSection() {
  const { t, lang } = useT();
  const session = useSession().data;
  const accountsOn = session?.accounts_on === true;
  const asOwner = session?.profile?.is_owner === true;
  const list = usePeople();
  const create = useCreateProfile();
  const edit = useEditProfile();
  const del = useDeleteProfile();
  const [adding, setAdding] = useState(false);
  const [editing, setEditing] = useState<Person | null>(null);
  const [deleting, setDeleting] = useState<Person | null>(null);
  const [filtering, setFiltering] = useState<Person | null>(null);
  const signUp = useSetSignUpOpen();
  const [account, setAccount] = useState<Person | null>(null);
  const [hiding, setHiding] = useState<Person | null>(null);

  if (list.error instanceof ApiError && list.error.code === 'PASSWORD_REQUIRED') return <VerifyPassword />;

  return (
    <div className="flex flex-col gap-4">
      {accountsOn ? <p className="text-small text-text-muted">{t('accounts.people.private')}</p> : null}
      {list.isPending ? (
        <Skeleton className="h-28 w-full" />
      ) : list.isError ? (
        <ErrorState error={list.error} onRetry={() => list.refetch()} />
      ) : list.data.items.length === 0 ? (
        <p className="text-body">{t('accounts.people.empty')}</p>
      ) : (
        <SettingGroup>
          <ul className="m-0 flex list-none flex-col divide-y divide-border p-0">
            {list.data.items.map((p) => (
              <li key={p.id} className="flex min-h-14 items-center gap-4 py-2">
                <Avatar profile={p} size="sm" />
                <span className="flex min-w-0 flex-1 flex-col">
                  <span dir="auto" className="os-title text-body font-medium">
                    {p.name}
                  </span>
                  {p.is_owner ? (
                    <span className="text-small text-text-muted">{t('settingsHousehold.owner.line')}</span>
                  ) : accountsOn ? (
                    <span className="flex flex-col text-small text-text-muted">
                      <span>{p.username ? <bdi>{p.username}</bdi> : t('accounts.people.noPassword')}</span>
                      {p.self_created ? <span>{t('accounts.people.selfCreated')}</span> : null}
                      {p.can_add_people ? <span>{t('accounts.people.canAdd')}</span> : null}
                    </span>
                  ) : null}
                </span>
                <ItemMenu
                  label={t('settingsHousehold.menu.label', { name: p.name })}
                  tipAtEnd
                  actions={[
                    {
                      key: 'edit',
                      label: t('settingsHousehold.menu.edit'),
                      onSelect: () => {
                        edit.reset();
                        setEditing(p);
                      },
                    },
                    ...(accountsOn && !p.is_owner
                      ? [
                          {
                            key: 'account',
                            label: t('accounts.people.menu.account'),
                            onSelect: () => setAccount(p),
                          },
                        ]
                      : []),
                    {
                      key: 'filter',
                      label: t('settingsHousehold.menu.filter'),
                      onSelect: () => setFiltering(p),
                    },
                    {
                      key: 'sources',
                      label: t('settingsHousehold.menu.sources'),
                      onSelect: () => setHiding(p),
                    },
                    ...(p.is_owner
                      ? []
                      : [
                          {
                            key: 'delete',
                            label: t('settingsHousehold.menu.delete'),
                            danger: true,
                            onSelect: () => {
                              del.reset();
                              setDeleting(p);
                            },
                          },
                        ]),
                  ]}
                />
              </li>
            ))}
          </ul>
        </SettingGroup>
      )}
      <Button
        variant="secondary"
        className="w-fit"
        onClick={() => {
          create.reset();
          setAdding(true);
        }}
      >
        {t(accountsOn ? 'accounts.people.add' : 'settingsHousehold.new')}
      </Button>

      {/* how the household signs in: set once, so it stands after the people */}
      {asOwner && !accountsOn ? <TurnOnAccounts /> : null}
      {asOwner && accountsOn ? (
        <div className="flex flex-col gap-2 border-t border-border pt-4">
          <Switch
            label={t('accounts.signUp.switch')}
            description={t('accounts.signUp.switchHint')}
            checked={session?.sign_up_open === true}
            disabled={signUp.isPending}
            onChange={(open) => signUp.mutate(open)}
          />
          {signUp.isError ? <ErrorState error={signUp.error} /> : null}
        </div>
      ) : null}

      <Sheet
        open={adding}
        onClose={() => setAdding(false)}
        title={t(accountsOn ? 'accounts.people.addTitle' : 'settings.profiles.add.title')}
      >
        {adding ? (
          <ProfileForm
            submitLabel={t(accountsOn ? 'accounts.people.create' : 'settings.profiles.create')}
            account={accountsOn ? { canGrant: asOwner } : undefined}
            loading={create.isPending}
            defaultLanguage={lang}
            extra={create.isError ? <ErrorState error={create.error} /> : null}
            onCancel={() => setAdding(false)}
            onSubmit={(values) => create.mutate(values, { onSuccess: () => setAdding(false) })}
          />
        ) : null}
      </Sheet>

      <Sheet
        open={editing !== null}
        onClose={() => setEditing(null)}
        title={t('settings.profiles.edit.title', { name: editing?.name ?? '' })}
      >
        {editing ? (
          <ProfileForm
            initial={editing}
            submitLabel={t('settings.profile.save')}
            loading={edit.isPending}
            defaultLanguage={lang}
            extra={edit.isError ? <ErrorState error={edit.error} /> : null}
            onCancel={() => setEditing(null)}
            onSubmit={(values) =>
              edit.mutate({ id: editing.id, body: values }, { onSuccess: () => setEditing(null) })
            }
          />
        ) : null}
      </Sheet>

      <Sheet
        open={account !== null}
        onClose={() => setAccount(null)}
        title={t('accounts.people.accountTitle', { name: account?.name ?? '' })}
      >
        {account ? (
          <PersonAccountForm person={account} asOwner={asOwner} onDone={() => setAccount(null)} />
        ) : null}
      </Sheet>

      <Dialog
        open={deleting !== null}
        onClose={() => setDeleting(null)}
        title={t('settings.profiles.delete.title', { name: deleting?.name ?? '' })}
      >
        <p className="text-body">
          {t(deleting?.can_add_people ? 'accounts.people.deleteFamily' : 'settings.profiles.delete.body')}
        </p>
        {del.isError ? <ErrorState error={del.error} /> : null}
        <div className="flex justify-end gap-2">
          <Button variant="quiet" onClick={() => setDeleting(null)}>
            {t('common.cancel')}
          </Button>
          <Button
            variant="danger"
            loading={del.isPending}
            onClick={() => deleting && del.mutate(deleting.id, { onSuccess: () => setDeleting(null) })}
          >
            {t('settings.profiles.delete.confirm')}
          </Button>
        </div>
      </Dialog>

      {hiding ? <HiddenSourcesEditor profile={hiding} open onClose={() => setHiding(null)} /> : null}
      {filtering ? <ContentFilterEditor profile={filtering} open onClose={() => setFiltering(null)} /> : null}
    </div>
  );
}
