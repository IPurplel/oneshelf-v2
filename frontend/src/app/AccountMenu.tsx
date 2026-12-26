import { useQueryClient } from '@tanstack/react-query';
import { useNavigate } from 'react-router';
import { api } from '../api/client';
import { useSession } from '../api/session';
import { Avatar } from '../components/Avatar';
import { Menu } from '../components/Menu';
import { useT } from '../i18n';

/**
 * The profile's avatar and what belongs to the person: settings, downloads, following, switching profile. At the foot of the
 * tablet rail, at the end of the desktop bar, and on a phone at the end of each main screen's header (PageHeader), where
 * it is the way to Settings.
 */
export function AccountMenu({ place }: { place: 'rail' | 'top' | 'page' }) {
  const { t } = useT();
  const profile = useSession().data?.profile;
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  if (!profile) return null;
  const switchProfile = async () => {
    try {
      await api.del('/api/session');
    } finally {
      queryClient.clear();
      navigate('/profiles');
    }
  };
  const go = (to: string) => () => navigate(to, { viewTransition: true });
  return (
    <Menu
      label={t('shell.profile.menu', { name: profile.name })}
      align={place === 'rail' ? 'start' : 'end'}
      items={[
        ...(place === 'top'
          ? []
          : [{ key: 'settings', label: t('shell.nav.settings'), onSelect: go('/settings') }]),
        { key: 'downloads', label: t('shell.profile.downloads'), onSelect: go('/downloads') },
        { key: 'following', label: t('shell.profile.following'), onSelect: go('/following') },
        { key: 'switch', label: t('shell.profile.switch'), onSelect: switchProfile },
      ]}
      trigger={(props) => (
        <button
          type="button"
          aria-label={t('shell.profile.menu', { name: profile.name })}
          className="os-press flex size-11 items-center justify-center rounded-round"
          {...props}
        >
          <Avatar profile={profile} size="sm" />
        </button>
      )}
    />
  );
}
