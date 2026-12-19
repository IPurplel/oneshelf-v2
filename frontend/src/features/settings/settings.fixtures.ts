import type { ProfileSettings } from '../../api/types';

export const settingsBody = (over: Partial<ProfileSettings> = {}): ProfileSettings => ({
  content_languages: ['ar', 'en'],
  reader_pages: { mode: 'paged', direction: 'auto', fit: 'width' },
  reader_book: { theme: 'light', font: 'serif', font_scale: 1, line_height: 1.6 },
  content_filter: { mangadex: ['safe', 'suggestive'] },
  ...over,
});
