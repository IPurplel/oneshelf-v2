export const en = {
  'home.continue.title': 'Continue reading',
  'home.continue.empty': 'Nothing in progress yet. Find a work and open its first chapter.',
  'home.continue.empty.action': 'Search',
  'home.continue.chapter': 'Ch. {chapter}',
  'home.continue.percent': '{percent} read',
  'home.continue.next': 'Up next',
  'home.continue.open': 'Open {title}',
  'home.recent.title': 'Recently on your shelf',
  'home.recent.open': 'Open shelf',
  'home.error': "Couldn't load your reading list.",
  'home.latest.title': 'New on {source}',
} as const;

export const ar: { [K in keyof typeof en]: string } = {
  'home.continue.title': 'تابع القراءة',
  'home.continue.empty': 'لا شيء قيد القراءة بعد. ابحث عن عمل وافتح أول فصل.',
  'home.continue.empty.action': 'ابحث',
  'home.continue.chapter': 'الفصل {chapter}',
  'home.continue.percent': 'قُرئ {percent}',
  'home.continue.next': 'التالي',
  'home.continue.open': 'افتح {title}',
  'home.recent.title': 'أُضيف حديثًا إلى رفّك',
  'home.recent.open': 'عرض الرف',
  'home.error': 'تعذّر تحميل قائمة القراءة.',
  'home.latest.title': 'جديد على {source}',
};
