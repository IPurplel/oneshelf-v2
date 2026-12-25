// The large book at the top of Home and Discover on a desktop (DESIGN.md §7 "Stage").
export const en = {
  'stage.home': 'Picks from your sites',
  'stage.discover': 'New on {source}',
  'stage.open': 'Open its page',
  'stage.prev': 'Previous book',
  'stage.next': 'Next book',
  'stage.position': '{n} of {total}',
  'stage.show': 'Show {title}',
} as const;

export const ar: { [K in keyof typeof en]: string } = {
  'stage.home': 'اقتراحات من مواقعك',
  'stage.discover': 'جديد على {source}',
  'stage.open': 'افتح صفحته',
  'stage.prev': 'الكتاب السابق',
  'stage.next': 'الكتاب التالي',
  'stage.position': '{n} من {total}',
  'stage.show': 'اعرض {title}',
};
