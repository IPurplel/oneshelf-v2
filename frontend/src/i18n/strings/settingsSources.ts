// ui-refresh, package U-5: summary line and per-row disclosure of Settings › Sources (Arabic first, DESIGN §10).
export const en = {
  'settingsSources.summary.zero': 'No source working out of {total}',
  'settingsSources.summary.one': '{n} of {total} sources working',
  'settingsSources.summary.two': '{n} of {total} sources working',
  'settingsSources.summary.few': '{n} of {total} sources working',
  'settingsSources.summary.many': '{n} of {total} sources working',
  'settingsSources.summary.other': '{n} of {total} sources working',
  'settingsSources.toggle': 'Settings for {source}',
} as const;

export const ar: { [K in keyof typeof en]: string } = {
  'settingsSources.summary.zero': 'لا مصدر يعمل من أصل {total}',
  'settingsSources.summary.one': 'مصدر واحد من {total} يعمل',
  'settingsSources.summary.two': 'مصدران من {total} يعملان',
  'settingsSources.summary.few': '{n} من {total} مصادر تعمل',
  'settingsSources.summary.many': '{n} من {total} مصدرًا تعمل',
  'settingsSources.summary.other': '{n} من {total} مصدر تعمل',
  'settingsSources.toggle': 'إعدادات {source}',
};
