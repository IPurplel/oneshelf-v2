import type { SourceInfo } from '../api/types';
import type { I18n } from '../i18n';

/** The source's own name for a real source; the app's own label (one language, the UI's) for the `local` one
 * (DESIGN §7 "one language at a time", S-11). */
export function sourceDisplayName(
  id: string | null,
  source: SourceInfo | undefined,
  t: I18n['t'],
  removed = false,
): string {
  if (id === 'local') return t('sources.local.name');
  if (removed) return t('sources.removed.name');
  return source?.name ?? id ?? '';
}

/** True when the loaded source list has no such source: it was taken out of the app. Works kept from it still show.
 * (A source hidden from the profile never gets this far: the server leaves its works out.) */
export function sourceRemoved(id: string | null | undefined, sources: SourceInfo[] | undefined): boolean {
  return Boolean(id) && id !== 'local' && sources !== undefined && !sources.some((s) => s.id === id);
}

export function sourceAttribution(source: SourceInfo, t: I18n['t']): string {
  return source.id === 'local' ? t('sources.local.attribution') : source.attribution;
}
