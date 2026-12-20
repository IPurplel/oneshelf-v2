// Work organise panel, note screen, correction editor (P5-8 owns; skeleton from P5-0).
// The `shelfNav.*` keys belong to ShelfSectionNav (P5-0): keep them as they are.
export const en = {
  'shelfNav.label': 'Shelf sections',
  'shelfNav.shelf': 'Shelf',
  'shelfNav.collections': 'Collections',
  'shelfNav.history': 'History',
  'note.title': 'Note',
} as const;

export const ar: { [K in keyof typeof en]: string } = {
  'shelfNav.label': 'أقسام الرف',
  'shelfNav.shelf': 'الرف',
  'shelfNav.collections': 'المجموعات',
  'shelfNav.history': 'السجل',
  'note.title': 'ملاحظة',
};
