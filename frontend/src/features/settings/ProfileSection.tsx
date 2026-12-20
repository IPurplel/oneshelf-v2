import { useQueryClient } from '@tanstack/react-query';
import { useNavigate } from 'react-router';
import { api } from '../../api/client';
import type { Profile } from '../../api/types';
import { useToast } from '../../app/toast';
import { Button } from '../../components/Button';
import { ErrorState } from '../../components/ErrorState';
import { useT } from '../../i18n';
import { useUpdateMe } from './hooks';
import { ProfileForm } from './ProfileForm';

/** Settings › My profile (package U-2 owns this file). */
export function ProfileSection({ profile }: { profile: Profile }) {
  const { t, lang } = useT();
  const toast = useToast();
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const update = useUpdateMe();

  const switchProfile = async () => {
    try {
      await api.del('/api/session');
    } finally {
      queryClient.clear();
      navigate('/profiles');
    }
  };

  return (
    <div className="flex flex-col gap-6">
      <ProfileForm
        key={profile.id}
        initial={profile}
        defaultLanguage={lang}
        submitLabel={t('settings.profile.save')}
        loading={update.isPending}
        extra={update.isError ? <ErrorState error={update.error} /> : null}
        onSubmit={(values) => update.mutate(values, { onSuccess: () => toast.confirm(t('settings.saved')) })}
      />
      <Button variant="quiet" className="w-fit" onClick={switchProfile}>
        {t('settings.profile.switch')}
      </Button>
    </div>
  );
}
