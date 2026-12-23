import { createContext, type ReactNode, useContext, useLayoutEffect, useMemo } from 'react';
import type { UiLanguage } from '../api/types';
import type { StringKey } from './strings';
import { ar, en } from './strings';
import type { Vars } from './translate';
import { createTranslator } from './translate';

const LANGUAGE_KEY = 'oneshelf.ui_language';

/** Before a profile is chosen: last stored language, else the browser's if it starts with `ar`, else `en`. */
export function initialLanguage(): UiLanguage {
  const stored = localStorage.getItem(LANGUAGE_KEY);
  if (stored === 'ar' || stored === 'en') return stored;
  return navigator.language?.toLowerCase().startsWith('ar') ? 'ar' : 'en';
}
export function rememberLanguage(language: UiLanguage): void {
  localStorage.setItem(LANGUAGE_KEY, language);
}

export interface I18n {
  t(key: StringKey, vars?: Vars): string;
  /** keys base.zero|one|two|few|many|other; `{n}` is filled with the formatted count. */
  tn(base: string, count: number, vars?: Vars): string;
  lang: UiLanguage;
  dir: 'rtl' | 'ltr';
  formatDate(iso: string, style?: 'short' | 'relative' | 'datetime'): string;
  formatNumber(n: number): string;
  formatBytes(n: number): string;
  formatPercent(fraction: number): string;
}

const Context = createContext<I18n | null>(null);

export function I18nProvider({ language, children }: { language: UiLanguage; children: ReactNode }) {
  const value = useMemo<I18n>(() => {
    const tr = createTranslator(language, (language === 'ar' ? ar : en) as Record<string, string>);
    return {
      t: tr.t as I18n['t'],
      tn: tr.tn,
      lang: language,
      dir: language === 'ar' ? 'rtl' : 'ltr',
      formatDate: (iso, style) => tr.formatDate(iso, style),
      formatNumber: tr.formatNumber,
      formatBytes: tr.formatBytes,
      formatPercent: tr.formatPercent,
    };
  }, [language]);

  useLayoutEffect(() => {
    const root = document.documentElement;
    root.lang = value.lang;
    root.dir = value.dir;
  }, [value]);

  return <Context.Provider value={value}>{children}</Context.Provider>;
}

export function useT(): I18n {
  const value = useContext(Context);
  if (!value) throw new Error('useT must be used inside <I18nProvider>');
  return value;
}
export type { StringKey };
