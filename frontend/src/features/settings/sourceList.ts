import type { SourceInfo } from '../../api/types';

/** Above this many sources a list of them gets a search box. */
export const SEARCH_FROM = 8;

export const needsAttention = (s: SourceInfo): boolean =>
  s.status === 'unavailable' || s.status === 'catalog_building';

const rank = (s: SourceInfo) => (needsAttention(s) ? 0 : s.status === 'disabled' ? 2 : 1);
export const sortByState = (items: readonly SourceInfo[]): SourceInfo[] =>
  [...items].sort((a, b) => rank(a) - rank(b));

/** Case, Arabic hamza forms and vowel marks do not matter when looking for a name. */
const fold = (text: string) =>
  text.normalize('NFKD').replace(/\p{M}/gu, '').replace(/ى/g, 'ي').replace(/ة/g, 'ه').toLowerCase().trim();

/** A credit that only repeats the name («3asq» under «العاشق · 3asq») is not worth a line of its own. */
export const saysMore = (name: string, attribution: string): boolean =>
  !fold(name).includes(fold(attribution));

export const matchesName = (source: SourceInfo, query: string): boolean => {
  const q = fold(query);
  return q === '' || [source.name, source.attribution, source.id].some((v) => fold(v).includes(q));
};
