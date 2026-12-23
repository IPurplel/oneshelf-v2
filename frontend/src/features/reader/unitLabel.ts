import type { ReaderContext, Unit } from '../../api/types';
import type { I18n } from '../../i18n';

/** "Ch. 12", the unit's own title, or both ("Ch. 12 · Title"). */
export function unitLabel(unit: Pick<Unit, 'number' | 'title'>, t: I18n['t']): string {
  const chapter = unit.number ? t('reader.chapter', { number: unit.number }) : '';
  if (chapter && unit.title && unit.title !== unit.number) return `${chapter} · ${unit.title}`;
  return chapter || unit.title || '';
}

/** The source's own name: `attribution` without the scanlation groups the server appends to it. */
export function sourceName({ attribution, unit }: Pick<ReaderContext, 'attribution' | 'unit'>): string {
  const groups = ` · ${unit.groups.join(', ')}`;
  return unit.groups.length > 0 && attribution.endsWith(groups)
    ? attribution.slice(0, -groups.length)
    : attribution;
}
