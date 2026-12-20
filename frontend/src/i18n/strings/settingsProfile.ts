// ui-refresh, package U-2: strings for Settings › My profile and Appearance (Arabic first, DESIGN §10).
export const en = {
  'settingsProfile.group.identity': 'Identity',
  'settingsProfile.avatar.change': 'Change',
  'settingsProfile.avatar.sheetTitle': 'Choose an avatar',
  'settingsProfile.avatar.done': 'Done',
  'settingsProfile.language.hint': 'The language of menus and buttons.',
  'settingsProfile.switch.label': 'Profile picker',
  'settingsProfile.switch.hint': 'Go back to the list of profiles.',
  'settingsProfile.theme.hint': 'Saved in this browser only.',
} as const;

export const ar: { [K in keyof typeof en]: string } = {
  'settingsProfile.group.identity': 'الهوية',
  'settingsProfile.avatar.change': 'تغيير',
  'settingsProfile.avatar.sheetTitle': 'اختر صورة رمزية',
  'settingsProfile.avatar.done': 'تم',
  'settingsProfile.language.hint': 'لغة القوائم والأزرار.',
  'settingsProfile.switch.label': 'قائمة الملفات',
  'settingsProfile.switch.hint': 'ارجع إلى قائمة الملفات.',
  'settingsProfile.theme.hint': 'يُحفظ في هذا المتصفح فقط.',
};
