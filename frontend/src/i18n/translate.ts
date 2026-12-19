import type { UiLanguage } from '../api/types';
import { LOCALE, makeFormat } from './format';

export type Vars = Record<string, string | number>;

/** Pure translator over a flat dictionary; the provider feeds it the typed `en` / `ar` objects. */
export function createTranslator(lang: UiLanguage, dict: Record<string, string>) {
  const format = makeFormat(lang);
  const plural = new Intl.PluralRules(LOCALE[lang]);

  const fill = (text: string, vars?: Vars): string =>
    vars ? text.replace(/\{(\w+)\}/g, (m, name: string) => (name in vars ? String(vars[name]) : m)) : text;

  const t = (key: string, vars?: Vars): string => fill(dict[key] ?? key, vars);

  /** keys base.zero|one|two|few|many|other; English defines every form it needs and `other` is the fallback. */
  const tn = (base: string, count: number, vars?: Vars): string => {
    const category = count === 0 && `${base}.zero` in dict ? 'zero' : plural.select(count);
    const text = dict[`${base}.${category}`] ?? dict[`${base}.other`] ?? base;
    return fill(text, { n: format.formatNumber(count), ...vars });
  };

  return { t, tn, ...format };
}
