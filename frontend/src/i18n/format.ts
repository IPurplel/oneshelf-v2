import type { Iso, UiLanguage } from '../api/types';

/** Western digits in both languages (DESIGN §8.3). */
export const LOCALE: Record<UiLanguage, string> = { ar: 'ar-u-nu-latn', en: 'en' };

const BYTE_UNITS = ['byte', 'kilobyte', 'megabyte', 'gigabyte', 'terabyte'] as const;

export function makeFormat(lang: UiLanguage) {
  const locale = LOCALE[lang];
  const number = new Intl.NumberFormat(locale);
  const percent = new Intl.NumberFormat(locale, { style: 'percent', maximumFractionDigits: 0 });
  const shortDate = new Intl.DateTimeFormat(locale, { year: 'numeric', month: 'short', day: 'numeric' });
  const dateTime = new Intl.DateTimeFormat(locale, {
    year: 'numeric',
    month: 'long',
    day: 'numeric',
    hour: 'numeric',
    minute: '2-digit',
  });
  const relative = new Intl.RelativeTimeFormat(locale, { numeric: 'auto' });

  const formatNumber = (n: number): string => number.format(n);
  const formatPercent = (fraction: number): string => percent.format(fraction);

  const formatBytes = (n: number): string => {
    let value = Math.max(0, n);
    let unit = 0;
    while (value >= 1024 && unit < BYTE_UNITS.length - 1) {
      value /= 1024;
      unit++;
    }
    const digits = unit === 0 || value >= 100 ? 0 : 1;
    return new Intl.NumberFormat(locale, {
      style: 'unit',
      unit: BYTE_UNITS[unit] as string,
      unitDisplay: 'short',
      maximumFractionDigits: digits,
    }).format(value);
  };

  const formatDate = (
    iso: Iso,
    style: 'short' | 'relative' | 'datetime' = 'short',
    now: Date = new Date(),
  ): string => {
    const date = new Date(iso);
    if (style === 'short') return shortDate.format(date);
    if (style === 'datetime') return dateTime.format(date);
    const seconds = Math.round((date.getTime() - now.getTime()) / 1000);
    const abs = Math.abs(seconds);
    if (abs < 45) return relative.format(0, 'second');
    if (abs < 45 * 60) return relative.format(Math.round(seconds / 60), 'minute');
    if (abs < 22 * 3600) return relative.format(Math.round(seconds / 3600), 'hour');
    if (abs < 26 * 86400) return relative.format(Math.round(seconds / 86400), 'day');
    if (abs < 320 * 86400) return relative.format(Math.round(seconds / (30 * 86400)), 'month');
    return relative.format(Math.round(seconds / (365 * 86400)), 'year');
  };

  return { formatNumber, formatPercent, formatBytes, formatDate };
}
export type Formatters = ReturnType<typeof makeFormat>;
