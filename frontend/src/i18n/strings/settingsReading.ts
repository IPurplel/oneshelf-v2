// ui-refresh, package U-3: new strings for this settings area (Arabic written first, DESIGN §10).
export const en = {
  'settingsReading.group.languages': 'Reading languages',
  'settingsReading.languages.label': 'Languages you read',
  'settingsReading.primary': 'Primary language: {language}',
  'settingsReading.group.downloads': 'Downloads',
  'settingsReading.filter.label': 'MangaDex ratings shown',
  'settingsReading.languages.keepOne': 'Keep at least one language',
} as const;

export const ar: { [K in keyof typeof en]: string } = {
  'settingsReading.group.languages': 'لغات القراءة',
  'settingsReading.languages.label': 'اللغات التي تقرأ بها',
  'settingsReading.primary': 'اللغة الأساسية: {language}',
  'settingsReading.group.downloads': 'التنزيل',
  'settingsReading.filter.label': 'تصنيفات MangaDex المعروضة',
  'settingsReading.languages.keepOne': 'اختر لغة واحدة على الأقل',
};
