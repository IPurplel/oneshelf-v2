import { useEffect } from 'react';
import { Navigate, useLocation, useParams } from 'react-router';
import { useSession } from '../../api/session';
import { useT } from '../../i18n';
import { DESKTOP } from '../../lib/useMediaQuery';
import { useMediaQuery } from '../reader/useMediaQuery';
import { useSources } from '../search/hooks';
import { SettingsLayout } from './SettingsLayout';
import { LEGACY_HASH, SECTIONS, type SectionId, type SettingsSection } from './sections';

/** What the profile may open. A member sees Sources (read-only) only when some source offers a choice (O-11). */
function useVisibleSections(
  isOwner: boolean,
  addsPeople: boolean,
): { visible: readonly SettingsSection[]; ready: boolean } {
  const sources = useSources();
  if (isOwner) return { visible: SECTIONS, ready: true };
  const hasChoice = sources.data?.items.some((s) => s.access_levels.length > 0) === true;
  return {
    visible: SECTIONS.filter(
      (s) => !s.ownerOnly || (addsPeople && s.peopleManagers === true) || (s.id === 'sources' && hasChoice),
    ),
    ready: !sources.isPending,
  };
}

/** `/settings` and `/settings/:section` (DESIGN §7 Settings). */
export default function SettingsScreen() {
  const { t } = useT();
  const { section } = useParams();
  const { hash } = useLocation();
  const profile = useSession().data?.profile;
  const isOwner = profile?.is_owner === true;
  const desktop = useMediaQuery(DESKTOP);
  const { visible, ready } = useVisibleSections(isOwner, profile?.can_add_people === true);

  const current = visible.find((s) => s.id === section);
  const title = current ? `${t(current.titleKey)} · ${t('settingsNav.title')}` : t('settingsNav.title');
  useEffect(() => {
    const before = document.title;
    document.title = title;
    return () => {
      document.title = before;
    };
  }, [title]);

  if (!profile || !ready) return null;
  if (section && !current) return <Navigate to="/settings" replace />;
  if (!section && hash) {
    // /settings#profiles from the picker's "Manage profiles", and every older anchor
    const id = hash.slice(1);
    const target: SectionId | string = LEGACY_HASH[id] ?? id;
    if (visible.some((s) => s.id === target)) return <Navigate to={`/settings/${target}`} replace />;
  }
  return (
    <SettingsLayout
      profile={profile}
      isOwner={isOwner}
      visible={visible}
      sectionId={current?.id}
      desktop={desktop}
    />
  );
}
