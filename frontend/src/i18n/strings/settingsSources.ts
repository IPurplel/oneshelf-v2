// ui-refresh, package U-5: summary line and per-row disclosure of Settings › Sources (Arabic first, DESIGN §10).
export const en = {
  'settingsSources.summary.zero': 'No source working out of {total}',
  'settingsSources.summary.one': '{n} of {total} sources working',
  'settingsSources.summary.two': '{n} of {total} sources working',
  'settingsSources.summary.few': '{n} of {total} sources working',
  'settingsSources.summary.many': '{n} of {total} sources working',
  'settingsSources.summary.other': '{n} of {total} sources working',
  'settingsSources.toggle': 'Settings for {source}',
  'settingsSources.search': 'Find a source',
  'settingsSources.search.clear': 'Clear',
  'settingsSources.filter.attention': 'Needs attention ({n})',
  'settingsSources.filter.off': 'Off ({n})',
  'settingsSources.noMatch': 'No source has that name.',
} as const;

export const ar: { [K in keyof typeof en]: string } = {
  'settingsSources.summary.zero': 'لا يعمل أي مصدر من {total}',
  'settingsSources.summary.one': 'يعمل مصدر واحد من {total}',
  'settingsSources.summary.two': 'يعمل مصدران من {total}',
  'settingsSources.summary.few': 'تعمل {n} مصادر من {total}',
  'settingsSources.summary.many': 'تعمل {n} مصدرًا من {total}',
  'settingsSources.summary.other': 'يعمل {n} مصدر من {total}',
  'settingsSources.toggle': 'إعدادات {source}',
  'settingsSources.search': 'ابحث عن مصدر',
  'settingsSources.search.clear': 'مسح',
  'settingsSources.filter.attention': 'تحتاج انتباهًا ({n})',
  'settingsSources.filter.off': 'موقوفة ({n})',
  'settingsSources.noMatch': 'لا مصدر بهذا الاسم.',
};
