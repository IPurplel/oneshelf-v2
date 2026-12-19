// Navigation shell and the toast (DESIGN.md §7, §2 S-18).
export const en = {
  'shell.brand': 'OneShelf',
  'shell.nav.label': 'Main',
  'shell.nav.side': 'Sidebar',
  'shell.nav.home': 'Home',
  'shell.nav.search': 'Search',
  'shell.nav.shelf': 'My shelf',
  'shell.nav.settings': 'Settings',
  'shell.profile.menu': 'Profile menu for {name}',
  'shell.profile.switch': 'Switch profile',
  'shell.toast.dismiss': 'Dismiss',
} as const;

export const ar: { [K in keyof typeof en]: string } = {
  'shell.brand': 'OneShelf',
  'shell.nav.label': 'التنقّل الرئيسي',
  'shell.nav.side': 'الشريط الجانبي',
  'shell.nav.home': 'الرئيسية',
  'shell.nav.search': 'بحث',
  'shell.nav.shelf': 'رفّي',
  'shell.nav.settings': 'الإعدادات',
  'shell.profile.menu': 'قائمة ملف {name}',
  'shell.profile.switch': 'تبديل الملف',
  'shell.toast.dismiss': 'إخفاء',
};
