// Collections (P5-7 owns; skeleton from P5-0). Voice: DESIGN.md §10.
export const en = {
  'collections.title': 'Collections',
} as const;

export const ar: { [K in keyof typeof en]: string } = {
  'collections.title': 'المجموعات',
};
