import { ChevronRight } from 'lucide-react';
import { Link } from 'react-router';
import type { Profile } from '../../api/types';
import { useT } from '../../i18n';
import { GroupLevelContext } from './SettingRow';
import { SettingsIndex } from './SettingsIndex';
import { SECTIONS, type SectionId, type SettingsSection } from './sections';
import { useSettingsSummaries } from './useSettingsSummaries';

interface LayoutProps {
  profile: Profile;
  isOwner: boolean;
  visible: readonly SettingsSection[];
  /** the section in the URL, if any */
  sectionId: SectionId | undefined;
  desktop: boolean;
}

/** Phone: the index, or one section page with a back link. Desktop (>= 1024): index column + section pane. */
export function SettingsLayout({ profile, isOwner, visible, sectionId, desktop }: LayoutProps) {
  const { t } = useT();
  const summaries = useSettingsSummaries(isOwner);
  const openId: SectionId | undefined = sectionId ?? (desktop ? 'profile' : undefined);
  const open = openId ? SECTIONS.find((s) => s.id === openId) : undefined;

  const index = (
    <SettingsIndex
      sections={visible}
      currentId={desktop ? openId : undefined}
      showSummaries={!desktop}
      summaries={summaries}
      isOwner={isOwner}
    />
  );
  const pane = open ? (
    <section key={open.id} aria-labelledby="settings-section-h" className="os-enter flex flex-col gap-5">
      {desktop ? null : (
        <Link
          to="/settings"
          viewTransition
          className="inline-flex min-h-11 w-fit items-center gap-1 text-small text-text-muted no-underline hover:text-text"
        >
          <ChevronRight aria-hidden="true" size={16} className="rotate-180 rtl:rotate-0" />
          {t('settingsNav.back')}
        </Link>
      )}
      {desktop ? (
        <h2 id="settings-section-h" className="text-title-2 font-semibold">
          {t(open.titleKey)}
        </h2>
      ) : (
        <h1 id="settings-section-h" className="text-title-2 font-semibold">
          {t(open.titleKey)}
        </h1>
      )}
      {open.render({ profile, isOwner, readonlyNote: t('settings.access.readonly') })}
    </section>
  ) : null;

  if (desktop) {
    return (
      <div className="mx-auto grid w-full max-w-(--page-max) grid-cols-[18rem_minmax(0,60rem)] items-start gap-12 px-5 py-7 lg:px-6">
        <div className="flex flex-col gap-5">
          <h1 className="text-title-2 font-semibold">{t('settingsNav.title')}</h1>
          {index}
        </div>
        <GroupLevelContext.Provider value={3}>{pane}</GroupLevelContext.Provider>
      </div>
    );
  }
  return (
    <div className="mx-auto flex w-full max-w-(--page-max) flex-col gap-5 px-4 py-6 md:px-5">
      {open ? (
        pane
      ) : (
        <>
          <h1 className="text-title-2 font-semibold">{t('settingsNav.title')}</h1>
          {index}
        </>
      )}
    </div>
  );
}
