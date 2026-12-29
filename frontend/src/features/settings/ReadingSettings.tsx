import { useState } from 'react';
import { useSession } from '../../api/session';
import { Chip } from '../../components/Chip';
import { ErrorState } from '../../components/ErrorState';
import { Segmented } from '../../components/Segmented';
import { Skeleton } from '../../components/Skeleton';
import { useT } from '../../i18n';
import { useMeSettings } from '../search/hooks';
import { useProfilesList, useUpdateSettings } from './hooks';
import { LANGUAGES } from './languages';
import { SettingGroup, SettingRow } from './SettingRow';

const RATINGS = ['safe', 'suggestive', 'erotica', 'pornographic'] as const;
const AUTO_VALUES = ['0', '1', '2', '3'] as const;
/** the languages most households here read: they stay in sight, with whatever is chosen */
const COMMON = ['ar', 'en', 'fr', 'es'];
type AutoValue = (typeof AUTO_VALUES)[number];

export function ReadingSettings({ isOwner }: { isOwner: boolean }) {
  const { t, lang, formatNumber } = useT();
  const settings = useMeSettings();
  const profiles = useProfilesList(!isOwner);
  const accountsOn = useSession().data?.accounts_on === true;
  const update = useUpdateSettings();
  const languages = useUpdateSettings();
  const [hint, setHint] = useState(false);
  // what was chosen when the page opened: a chip never jumps out of the fold under the finger that chose it
  const [atOpen, setAtOpen] = useState<string[] | null>(null);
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
  // while a change is on its way the next tap builds on it, not on the older list
  const chosen =
    (languages.isPending ? languages.variables.content_languages : null) ?? settings.data.content_languages;
  const options = [...LANGUAGES, ...chosen.filter((l) => !LANGUAGES.includes(l))];
  if (atOpen === null) setAtOpen(settings.data.content_languages);
  const inSight = (tag: string) => COMMON.includes(tag) || (atOpen ?? chosen).includes(tag);
  const rest = options.filter((tag) => !inSight(tag));

  const toggle = (tag: string) => {
    const next = chosen.includes(tag) ? chosen.filter((l) => l !== tag) : [...chosen, tag];
    if (next.length === 0) {
      setHint(true);
      return;
    }
    setHint(false);
    languages.mutate({ content_languages: next });
  };

  const chip = (tag: string) => (
    <Chip
      key={tag}
      label={languageName(tag)}
      selected={chosen.includes(tag)}
      locked={chosen.length === 1 && chosen[0] === tag}
      onToggle={() => toggle(tag)}
    />
  );

  return (
    <div className="flex flex-col gap-8">
      <SettingGroup
        title={t('settingsReading.group.languages')}
        description={t('settings.reading.languages.hint')}
      >
        <fieldset
          aria-label={t('settingsReading.group.languages')}
          className="m-0 flex flex-col gap-2 border-0 p-0 pt-1"
        >
          <div className="flex flex-wrap gap-2">{options.filter(inSight).map(chip)}</div>
          {rest.length > 0 ? (
            <details>
              <summary className="min-h-11 w-fit cursor-pointer py-2 text-small text-text-muted">
                {t('settingsReading.languages.more', { n: formatNumber(rest.length) })}
              </summary>
              <div className="flex flex-wrap gap-2 py-1">{rest.map(chip)}</div>
            </details>
          ) : null}
          <p className="text-small text-text-muted">
            {t('settingsReading.primary', { language: languageName(chosen[0] ?? 'ar') })}
          </p>
          <p aria-live="polite" className="min-h-5 text-small text-text-muted">
            {hint ? t('settingsReading.languages.keepOne') : ''}
          </p>
          {languages.isError ? <ErrorState error={languages.error} /> : null}
        </fieldset>
      </SettingGroup>

      <SettingGroup title={t('settingsReading.group.downloads')}>
        <SettingRow
          stack
          label={t('settings.reading.autoDownload')}
          description={t('settings.reading.autoDownload.hint')}
        >
          <Segmented<AutoValue>
            label={t('settings.reading.autoDownload')}
            hideLabel
            className="[&_button]:px-3 [&_button]:whitespace-nowrap max-[24rem]:[&_button]:px-1.5 max-[24rem]:[&_button]:whitespace-normal"
            value={String(settings.data.auto_download.next_units) as AutoValue}
            onChange={(value) =>
              update.mutate({ auto_download: { next_units: Number(value) as 0 | 1 | 2 | 3 } })
            }
            options={AUTO_VALUES.map((value) => ({
              value,
              label: t(`settings.reading.autoDownload.${value}`),
            }))}
          />
          {update.isError ? <ErrorState error={update.error} /> : null}
        </SettingRow>
      </SettingGroup>

      <SettingGroup
        title={t('settings.filter.title')}
        description={
          isOwner
            ? t('settings.filter.self')
            : accountsOn
              ? t('accounts.filter.readonly')
              : t('settings.filter.readonly', { owner: owner?.name ?? '' })
        }
      >
        <SettingRow
          label={t('settingsReading.filter.label')}
          description={RATINGS.filter((r) => settings.data.content_filter.mangadex.includes(r))
            .map((r) => t(`settings.rating.${r}`))
            .join(lang === 'ar' ? '، ' : ', ')}
        />
      </SettingGroup>
    </div>
  );
}
