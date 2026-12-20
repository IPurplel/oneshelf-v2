import { type ReactNode, useEffect } from 'react';
import { useSession } from '../../api/session';
import { useT } from '../../i18n';
import { useSources } from '../search/hooks';
import { AppearanceSection } from './AppearanceSection';
import { BackupSection } from './BackupSection';
import { ImportSection } from './ImportSection';
import { ProfileSection } from './ProfileSection';
import { ProfilesSection } from './ProfilesSection';
import { ReadingSettings } from './ReadingSettings';
import { SecuritySection } from './SecuritySection';
import { SourcesSection } from './SourcesSection';
import { StorageSection } from './StorageSection';

function Section({ id, title, children }: { id: string; title: string; children: ReactNode }) {
  return (
    <section
      id={id}
      aria-labelledby={`${id}-h`}
      className="flex scroll-mt-6 flex-col gap-4 border-t border-border pt-6"
    >
      <h2 id={`${id}-h`} className="text-title-3 font-semibold">
        {title}
      </h2>
      {children}
    </section>
  );
}

export default function SettingsScreen() {
  const { t } = useT();
  const profile = useSession().data?.profile;
  const isOwner = profile?.is_owner === true;

  // /settings#profiles from the picker's "Manage profiles"
  useEffect(() => {
    const id = window.location.hash.slice(1);
    if (id) document.getElementById(id)?.scrollIntoView();
  }, []);

  if (!profile) return null;
  return (
    <div className="mx-auto flex w-full max-w-180 flex-col gap-7 px-4 py-6 md:px-5 lg:py-7">
      <h1 className="text-title-2 font-semibold">{t('settings.title')}</h1>
      <Section id="profile" title={t('settings.section.profile')}>
        <ProfileSection profile={profile} />
      </Section>
      <Section id="reading" title={t('settings.section.reading')}>
        <ReadingSettings isOwner={isOwner} />
      </Section>
      <Section id="device" title={t('settings.section.device')}>
        <AppearanceSection />
      </Section>
      {isOwner ? null : <MemberSources />}
      {isOwner ? (
        <>
          <Section id="security" title={t('settings.section.security')}>
            <SecuritySection />
          </Section>
          <Section id="profiles" title={t('settings.section.profiles')}>
            <ProfilesSection />
          </Section>
          <Section id="sources" title={t('settings.section.sources')}>
            <SourcesSection />
          </Section>
          <Section id="storage" title={t('storage.title')}>
            <StorageSection />
            <BackupSection />
          </Section>
          <Section id="import" title={t('settings.section.import')}>
            <ImportSection />
          </Section>
        </>
      ) : null}
    </div>
  );
}

/** A member cannot change how a source opens, but sees how (only sources with a choice; no section otherwise). */
function MemberSources() {
  const { t } = useT();
  const sources = useSources();
  if (!sources.data?.items.some((s) => s.access_levels.length > 0)) return null;
  return (
    <Section id="sources" title={t('settings.section.sources')}>
      <p className="text-small text-text-muted">{t('settings.access.readonly')}</p>
      <SourcesSection readOnly />
    </Section>
  );
}
