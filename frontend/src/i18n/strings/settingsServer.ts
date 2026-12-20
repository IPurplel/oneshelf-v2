// ui-refresh, package U-6: new strings for this settings area (Arabic written first, DESIGN §10).
export const en = {
  'settingsServer.group.disks': 'Disks',
  'settingsServer.group.safety': 'Download limits',
  'settingsServer.group.backups': 'Backups',
  'settingsServer.group.import': 'From your device',
  'settingsServer.import.files': 'Add files',
} as const;

export const ar: { [K in keyof typeof en]: string } = {
  'settingsServer.group.disks': 'الأقراص',
  'settingsServer.group.safety': 'حدود التنزيل',
  'settingsServer.group.backups': 'النسخ الاحتياطي',
  'settingsServer.group.import': 'من جهازك',
  'settingsServer.import.files': 'أضف ملفات',
};
