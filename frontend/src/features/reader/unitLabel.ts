import type { ReaderContext, Unit } from '../../api/types';
import type { I18n } from '../../i18n';

/** The chapter's number and its own title, as separate facts. */
export function unitParts(unit: Pick<Unit, 'number' | 'title'>, t: I18n['t']): string[] {
  const chapter = unit.number ? t('reader.chapter', { number: unit.number }) : '';
  const title = unit.title && unit.title !== unit.number ? unit.title : '';
  return [chapter, title].filter(Boolean);
}

/** The two in one line, for names that are read out and lists that have one line. */
export function unitLabel(unit: Pick<Unit, 'number' | 'title'>, t: I18n['t']): string {
  return unitParts(unit, t).join(' · ');
}

/** The source's own name: `attribution` without the scanlation groups the server appends to it. */
export function sourceName({ attribution, unit }: Pick<ReaderContext, 'attribution' | 'unit'>): string {
  const groups = ` · ${unit.groups.join(', ')}`;
  return unit.groups.length > 0 && attribution.endsWith(groups)
    ? attribution.slice(0, -groups.length)
    : attribution;
}
