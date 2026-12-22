import type { ProfileSettings, SourceInfo } from '../../api/types';
import { sources } from '../shelf/testdata';

export const settingsBody = (over: Partial<ProfileSettings> = {}): ProfileSettings => ({
  content_languages: ['ar', 'en'],
  reader_pages: { mode: 'paged', direction: 'auto', fit: 'auto', spread: 'auto' },
  reader_book: { theme: 'light', font: 'serif', font_scale: 1, line_height: 1.6, measure: 'normal' },
  auto_download: { next_units: 0 },
  discover_sources: null,
  content_filter: { mangadex: ['safe', 'suggestive'] },
  ...over,
});

const base = sources[0] as SourceInfo;
/** WEBTOON at link-only access: no search, three choices for the owner (O-11). */
export const webtoon: SourceInfo = {
  ...base,
  id: 'webtoon',
  name: 'WEBTOON',
  kinds: ['manhwa', 'comic'],
  languages: ['en', 'fr'],
  capabilities: ['work', 'catalog'],
  homepage_url: 'https://www.webtoons.com',
  attribution: 'WEBTOON · webtoons.com',
  settings: { access: 'catalog' },
  access_levels: ['link', 'catalog'],
  downloads: 'never',
};
export const tapas: SourceInfo = {
  ...webtoon,
  id: 'tapas',
  name: 'Tapas',
  languages: ['en'],
  homepage_url: 'https://tapas.io',
  attribution: 'Tapas · tapas.io',
  settings: { access: 'link' },
  capabilities: ['work'],
};
