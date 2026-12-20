import type { SourceInfo } from '../api/types';
import type { I18n } from '../i18n';

/** The source's own name for a real source; the app's own label (one language, the UI's) for the `local` one
 * (DESIGN §7 "one language at a time", S-11). */
export function sourceDisplayName(id: string | null, source: SourceInfo | undefined, t: I18n['t']): string {
  if (id === 'local') return t('sources.local.name');
  return source?.name ?? id ?? '';
}

export function sourceAttribution(source: SourceInfo, t: I18n['t']): string {
  return source.id === 'local' ? t('sources.local.attribution') : source.attribution;
}
