import { Link } from 'react-router';
import { ErrorState } from '../../components/ErrorState';
import { Segmented } from '../../components/Segmented';
import { Skeleton } from '../../components/Skeleton';
import { useT } from '../../i18n';
import { useMeSettings } from '../search/hooks';
import { useProfilesList, useUpdateSettings } from './hooks';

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

      <div className="flex flex-col gap-2">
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
        <p className="text-small text-text-muted">{t('settings.reading.autoDownload.hint')}</p>
        <Link to="/downloads" className="w-fit text-body">
          {t('downloads.link')}
        </Link>
        {/* O-24: the Following list is also reached from Settings, not only from Updates */}
        <Link to="/following" className="w-fit text-body">
          {t('following.title')}
        </Link>
      </div>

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
