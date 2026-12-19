import type { UiLanguage } from '../api/types';
import { LOCALE, makeFormat } from './format';

const FSI = '\u2068'; // FIRST STRONG ISOLATE
const PDI = '\u2069'; // POP DIRECTIONAL ISOLATE

const RTL = /[\u0590-\u08FF\uFB1D-\uFDFF\uFE70-\uFEFF]/;
const LTR = /[A-Za-z]/;

export type Vars = Record<string, string | number>;

/** Pure translator over a flat dictionary; the provider feeds it the typed `en` / `ar` objects. */
export function createTranslator(lang: UiLanguage, dict: Record<string, string>) {
  const format = makeFormat(lang);
  const plural = new Intl.PluralRules(LOCALE[lang]);

  /** A value whose script runs against the sentence (an Arabic name in English text, `3asq` in Arabic text) or mixes
   * both (`العاشق · 3asq`) is isolated (FSI ... PDI) so it keeps its own bidi run and never reorders against the
   * words around it (CLAUDE.md: isolate LTR fragments). Plain same-script values are left untouched. */
  const isolate = (value: string): string => {
    const rtl = RTL.test(value);
    const ltr = LTR.test(value);
    return (rtl && ltr) || (lang === 'en' ? rtl : ltr) ? `${FSI}${value}${PDI}` : value;
  };

  const fill = (text: string, vars?: Vars): string =>
    vars
      ? text.replace(/\{(\w+)\}/g, (m, name: string) => (name in vars ? isolate(String(vars[name])) : m))
      : text;

  const t = (key: string, vars?: Vars): string => fill(dict[key] ?? key, vars);

  /** keys base.zero|one|two|few|many|other; English defines every form it needs and `other` is the fallback. */
  const tn = (base: string, count: number, vars?: Vars): string => {
    const category = count === 0 && `${base}.zero` in dict ? 'zero' : plural.select(count);
    const text = dict[`${base}.${category}`] ?? dict[`${base}.other`] ?? base;
    return fill(text.replace('{n}', format.formatNumber(count)), vars); // the count is a number: no isolate
  };

  return { t, tn, ...format };
}
