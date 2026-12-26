import { useQueryClient } from '@tanstack/react-query';
import { useEffect, useRef, useState } from 'react';
import { useNavigate } from 'react-router';
import { api } from '../../api/client';
import { useSession } from '../../api/session';
import type { Profile } from '../../api/types';
import { Button } from '../../components/Button';
import { ErrorState } from '../../components/ErrorState';
import { useT } from '../../i18n';
import { AccountCreated, AccountRows } from './AccountRows';
import { useUpdateMe } from './hooks';
import { ProfileForm } from './ProfileForm';
import { SettingGroup, SettingRow } from './SettingRow';

const SAVED_MS = 1500;

/** Settings › My profile (package U-2 owns this file). */
export function ProfileSection({ profile }: { profile: Profile }) {
  const { t, lang } = useT();
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const accountsOn = useSession().data?.accounts_on === true;
  const update = useUpdateMe();
  const [saved, setSaved] = useState(false);
  const timer = useRef<ReturnType<typeof setTimeout> | undefined>(undefined);

  useEffect(() => () => clearTimeout(timer.current), []);

  const switchProfile = async () => {
    try {
      await api.del('/api/session');
    } finally {
      queryClient.clear();
      navigate('/profiles');
    }
  };

  const showSaved = () => {
    clearTimeout(timer.current);
    setSaved(true);
    timer.current = setTimeout(() => setSaved(false), SAVED_MS);
  };

  return (
    <div className="flex flex-col gap-6">
      <ProfileForm
        key={profile.id}
        variant="settings"
        initial={profile}
        defaultLanguage={lang}
        submitLabel={t('settings.profile.save')}
        saved={saved}
        loading={update.isPending}
        extra={update.isError ? <ErrorState error={update.error} /> : null}
        onSubmit={(values) => update.mutate(values, { onSuccess: showSaved })}
      />
      {accountsOn ? <AccountRows profile={profile} /> : null}
      <SettingGroup>
        <SettingRow label={t('settingsProfile.switch.label')} description={t('settingsProfile.switch.hint')}>
          <Button variant="secondary" aria-label={t('settings.profile.switch')} onClick={switchProfile}>
            {t('settingsProfile.switch.button')}
          </Button>
        </SettingRow>
      </SettingGroup>
      {accountsOn ? null : <AccountCreated profile={profile} />}
    </div>
  );
}
