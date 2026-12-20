import { Chip } from '../../components/Chip';
import { ErrorState } from '../../components/ErrorState';
import { Segmented } from '../../components/Segmented';
import { Skeleton } from '../../components/Skeleton';
import { useT } from '../../i18n';
import { useMeSettings } from '../search/hooks';
import { useProfilesList, useUpdateSettings } from './hooks';
import { SettingGroup, SettingRow } from './SettingRow';

const LANGUAGES = ['ar', 'en', 'fr', 'es', 'pt-br', 'de', 'ru', 'tr', 'id', 'ja', 'it', 'fa'];
const MAX_LANGUAGES = 10;
const RATINGS = ['safe', 'suggestive', 'erotica', 'pornographic'] as const;
const AUTO_VALUES = ['0', '1', '2', '3'] as const;
type AutoValue = (typeof AUTO_VALUES)[number];

export function ReadingSettings({ isOwner }: { isOwner: boolean }) {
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
      <SettingGroup title={t('settingsReading.group.languages')}>
        <SettingRow
          stack
          label={t('settingsReading.languages.label')}
          description={t('settings.reading.languages.hint')}
          labelId="reading-languages-label"
        >
          <fieldset
            aria-labelledby="reading-languages-label"
            className="m-0 flex flex-col gap-2 border-0 p-0"
          >
            <div className="flex flex-wrap gap-2">
              {options.map((tag) => (
                <Chip
                  key={tag}
                  label={languageName(tag)}
                  selected={chosen.includes(tag)}
                  onToggle={() => toggle(tag)}
                />
              ))}
            </div>
            <p className="text-small text-text-muted">
              {t('settingsReading.primary', { language: languageName(chosen[0] ?? 'ar') })}
            </p>
            {update.isError ? <ErrorState error={update.error} /> : null}
          </fieldset>
        </SettingRow>
      </SettingGroup>

      <SettingGroup title={t('settingsReading.group.downloads')}>
        <SettingRow
          stack
          label={t('settings.reading.autoDownload')}
          description={t('settings.reading.autoDownload.hint')}
        >
          <Segmented<AutoValue>
            label={t('settings.reading.autoDownload')}
            value={String(settings.data.auto_download.next_units) as AutoValue}
            onChange={(value) =>
              update.mutate({ auto_download: { next_units: Number(value) as 0 | 1 | 2 | 3 } })
            }
            options={AUTO_VALUES.map((value) => ({
              value,
              label: t(`settings.reading.autoDownload.${value}`),
            }))}
          />
        </SettingRow>
      </SettingGroup>

      <SettingGroup title={t('settings.filter.title')}>
        <SettingRow
          label={
            isOwner ? t('settings.filter.self') : t('settings.filter.readonly', { owner: owner?.name ?? '' })
          }
        />
        <SettingRow
          label={t('settings.filter.allowed', {
            ratings: RATINGS.filter((r) => settings.data.content_filter.mangadex.includes(r))
              .map((r) => t(`settings.rating.${r}`))
              .join(lang === 'ar' ? '، ' : ', '),
          })}
        />
      </SettingGroup>
    </div>
  );
}
