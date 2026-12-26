import { useQuery } from '@tanstack/react-query';
import { api } from '../../api/client';
import { keys } from '../../api/keys';
import { useSession } from '../../api/session';
import type { StorageStatus } from '../../api/types';
import { useT } from '../../i18n';
import { useTheme } from '../../lib/theme';
import { useMeSettings, useSources } from '../search/hooks';
import { usePeople } from './hooks';
import type { SectionId } from './sections';

export type Summaries = Partial<Record<SectionId, string>>;

/**
 * One muted line per index row, built only from queries the app already has (same query keys, so nothing is fetched
 * twice). Anything not loaded yet, or failed, simply has no line: no spinner, no placeholder.
 */
export function useSettingsSummaries(isOwner: boolean): Summaries {
  const { t, tn, lang, formatBytes } = useT();
  const profile = useSession().data?.profile;
  const { theme } = useTheme();
  const settings = useMeSettings().data;
  const profiles = usePeople(isOwner).data;
  const sources = useSources().data;
  // Same key and request as useStorage (E49); that hook has no `enabled`, and a member must not call the owner API.
  const storage = useQuery({
    queryKey: keys.storage,
    queryFn: ({ signal }) => api.get<StorageStatus>('/api/storage', { signal }),
    enabled: isOwner,
  }).data;

  const names = new Intl.DisplayNames([lang], { type: 'language' });
  const languageName = (tag: string): string => {
    try {
      return names.of(tag) ?? tag;
    } catch {
      return tag;
    }
  };

  const out: Summaries = {};
  // the hub's head shows the name itself, so its line says where the tap goes and the language
  if (profile)
    out.profile = [t('settings.section.profile'), languageName(profile.ui_language)].join(
      t('settingsNav.sep'),
    );
  out.appearance = t(`settings.profile.theme.${theme}`);
  if (settings) {
    const parts = [settings.content_languages.map(languageName).join(t('settingsNav.sep'))];
    const ahead = settings.auto_download.next_units;
    if (ahead > 0) parts.push(tn('settingsNav.summary.ahead', ahead));
    out.reading = parts.join(t('settingsNav.sep'));
  }
  if (isOwner && profiles) out.profiles = tn('settingsNav.summary.profiles', profiles.items.length);
  if (sources) {
    out.sources = t('settingsNav.summary.sources', {
      working: sources.items.filter((s) => s.status === 'ok').length,
      total: sources.items.length,
    });
  }
  // Room for books and chapters is the content root's; the other roots hold the database, caches and backups.
  const free = storage?.roots.find((r) => r.kind === 'content')?.free_bytes;
  if (isOwner && free != null) out.storage = t('settingsNav.summary.storage', { size: formatBytes(free) });
  return out;
}
