import { useQueryClient } from '@tanstack/react-query';
import { type ReactNode, useEffect } from 'react';
import { useNavigate } from 'react-router';
import { api } from '../../api/client';
import { useSession } from '../../api/session';
import type { Profile } from '../../api/types';
import { useToast } from '../../app/toast';
import { Button } from '../../components/Button';
import { ErrorState } from '../../components/ErrorState';
import { Segmented } from '../../components/Segmented';
import { Skeleton } from '../../components/Skeleton';
import { useT } from '../../i18n';
import { type ThemeChoice, useTheme } from '../../lib/theme';
import { useMeSettings, useSources } from '../search/hooks';
import { ChangePinSection } from './ChangePinSection';
import { useProfilesList, useUpdateMe, useUpdateSettings } from './hooks';
import { ProfileForm } from './ProfileForm';
import { ProfilesSection } from './ProfilesSection';
import { SourcesSection } from './SourcesSection';

const LANGUAGES = ['ar', 'en', 'fr', 'es', 'pt-br', 'de', 'ru', 'tr', 'id', 'ja', 'it', 'fa'];
const MAX_LANGUAGES = 10;
const RATINGS = ['safe', 'suggestive', 'erotica', 'pornographic'] as const;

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
        <MyProfile profile={profile} />
      </Section>
      <Section id="reading" title={t('settings.section.reading')}>
        <Reading isOwner={isOwner} />
      </Section>
      <Section id="device" title={t('settings.section.device')}>
        <ThisDevice />
      </Section>
      {isOwner ? null : <MemberSources />}
      {isOwner ? (
        <>
          <Section id="security" title={t('settings.section.security')}>
            <ChangePinSection />
          </Section>
          <Section id="profiles" title={t('settings.section.profiles')}>
            <ProfilesSection />
          </Section>
          <Section id="sources" title={t('settings.section.sources')}>
            <SourcesSection />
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

function MyProfile({ profile }: { profile: Profile }) {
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

/** Stored in this browser (localStorage), not on the profile, so it lives apart from the profile form. */
function ThisDevice() {
  const { t } = useT();
  const { theme, setTheme } = useTheme();
  return (
    <Segmented<ThemeChoice>
      label={t('settings.profile.theme')}
      value={theme}
      onChange={setTheme}
      options={[
        { value: 'system', label: t('settings.profile.theme.system') },
        { value: 'light', label: t('settings.profile.theme.light') },
        { value: 'dark', label: t('settings.profile.theme.dark') },
      ]}
    />
  );
}

function Reading({ isOwner }: { isOwner: boolean }) {
  const { t, lang } = useT();
  const settings = useMeSettings();
  const profiles = useProfilesList();
  const update = useUpdateSettings();
  const owner = profiles.data?.items.find((p) => p.is_owner);

  const names = new Intl.DisplayNames([lang], { type: 'language' });
  const languageName = (tag: string) => {
    try {
      return names.of(tag) ?? tag;
    } catch {
      return tag;
    }
  };

  if (settings.isPending) return <Skeleton className="h-40 w-full" />;
  if (settings.isError) return <ErrorState error={settings.error} onRetry={() => settings.refetch()} />;
  const chosen = settings.data.content_languages;
  const options = [...LANGUAGES, ...chosen.filter((l) => !LANGUAGES.includes(l))];

  const toggle = (tag: string) => {
    const next = chosen.includes(tag) ? chosen.filter((l) => l !== tag) : [...chosen, tag];
    if (next.length === 0 || next.length > MAX_LANGUAGES) return;
    update.mutate({ content_languages: next });
  };

  return (
    <div className="flex flex-col gap-6">
      <fieldset className="m-0 flex flex-col gap-1 border-0 p-0">
        <legend className="text-body font-medium">{t('settings.reading.languages')}</legend>
        <p className="mb-2 text-small text-text-muted">{t('settings.reading.languages.hint')}</p>
        <div className="grid grid-cols-2 gap-x-4 sm:grid-cols-3">
          {options.map((tag) => (
            <label key={tag} className="flex min-h-11 items-center gap-3">
              <input
                type="checkbox"
                checked={chosen.includes(tag)}
                disabled={chosen.length === 1 && chosen.includes(tag)}
                onChange={() => toggle(tag)}
                className="size-5 accent-(--color-text)"
              />
              {languageName(tag)}
            </label>
          ))}
        </div>
        {update.isError ? <ErrorState error={update.error} /> : null}
      </fieldset>

      <div className="flex flex-col gap-1">
        <h3 className="text-body font-medium">{t('settings.filter.title')}</h3>
        <p className="text-small text-text-muted">
          {isOwner ? t('settings.filter.self') : t('settings.filter.readonly', { owner: owner?.name ?? '' })}
        </p>
        <p className="text-small">
          {t('settings.filter.allowed', {
            ratings: RATINGS.filter((r) => settings.data.content_filter.mangadex.includes(r))
              .map((r) => t(`settings.rating.${r}`))
              .join(lang === 'ar' ? '، ' : ', '),
          })}
        </p>
      </div>
    </div>
  );
}
