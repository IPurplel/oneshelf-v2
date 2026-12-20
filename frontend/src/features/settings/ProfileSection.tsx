import { useQueryClient } from '@tanstack/react-query';
import { Check } from 'lucide-react';
import { useEffect, useRef, useState } from 'react';
import { useNavigate } from 'react-router';
import { api } from '../../api/client';
import type { Profile } from '../../api/types';
import { Button } from '../../components/Button';
import { ErrorState } from '../../components/ErrorState';
import { useT } from '../../i18n';
import { useUpdateMe } from './hooks';
import { ProfileForm } from './ProfileForm';
import { SettingGroup, SettingRow } from './SettingRow';

const SAVED_MS = 1500;

/** Settings › My profile (package U-2 owns this file). */
export function ProfileSection({ profile }: { profile: Profile }) {
  const { t, lang } = useT();
  const navigate = useNavigate();
  const queryClient = useQueryClient();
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
        loading={update.isPending}
        extra={update.isError ? <ErrorState error={update.error} /> : null}
        submitAdornment={
          // the live region stays mounted so the change is announced
          <span
            aria-live="polite"
            className="inline-flex min-h-11 items-center gap-1 text-small text-text-muted"
          >
            {saved ? (
              <>
                <Check aria-hidden="true" size={16} strokeWidth={2} />
                {t('settings.saved')}
              </>
            ) : null}
          </span>
        }
        onSubmit={(values) => update.mutate(values, { onSuccess: showSaved })}
      />
      <SettingGroup>
        <SettingRow label={t('settingsProfile.switch.label')} description={t('settingsProfile.switch.hint')}>
          <Button variant="quiet" onClick={switchProfile}>
            {t('settings.profile.switch')}
          </Button>
        </SettingRow>
      </SettingGroup>
    </div>
  );
}
