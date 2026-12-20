// Reading history and stats (P5-11 owns; skeleton from P5-0).
export const en = {
  'history.title': 'Reading history',
} as const;

export const ar: { [K in keyof typeof en]: string } = {
  'history.title': 'سجل القراءة',
};
