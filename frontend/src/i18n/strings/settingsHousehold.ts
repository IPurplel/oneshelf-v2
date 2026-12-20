// ui-refresh, package U-4: household settings (profiles list, owner PIN row). Arabic first (DESIGN §10).
export const en = {
  'settingsHousehold.owner.line': 'Server owner · protected by a PIN',
  'settingsHousehold.menu.label': 'Actions for {name}',
  'settingsHousehold.menu.edit': 'Edit profile',
  'settingsHousehold.menu.filter': 'Content settings',
  'settingsHousehold.menu.sources': 'Hidden sources',
  'settingsHousehold.menu.delete': 'Delete profile',
  'settingsHousehold.new': 'New profile',
  'settingsHousehold.pin.row': 'Owner PIN',
  'settingsHousehold.pin.change': 'Change',
  'settingsHousehold.pin.changed': 'PIN changed',
} as const;

export const ar: { [K in keyof typeof en]: string } = {
  'settingsHousehold.owner.line': 'صاحب الخادم · محمي برمز',
  'settingsHousehold.menu.label': 'إجراءات {name}',
  'settingsHousehold.menu.edit': 'تعديل الملف',
  'settingsHousehold.menu.filter': 'إعدادات المحتوى',
  'settingsHousehold.menu.sources': 'المصادر المخفية',
  'settingsHousehold.menu.delete': 'حذف الملف',
  'settingsHousehold.new': 'ملف جديد',
  'settingsHousehold.pin.row': 'رمز صاحب الخادم',
  'settingsHousehold.pin.change': 'تغيير',
  'settingsHousehold.pin.changed': 'غُيّر الرمز',
};
