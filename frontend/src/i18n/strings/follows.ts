// Following a work and its new-chapter badges (phase 4: P4-0 skeleton; P4-10 owns this file, P4-11 reads the badge keys).
export const en = {
  'follows.action.follow': 'Follow',
  'follows.action.following': 'Following',
  'follows.badge.new.one': '{n} new chapter',
  'follows.badge.new.two': '{n} new chapters',
  'follows.badge.new.few': '{n} new chapters',
  'follows.badge.new.many': '{n} new chapters',
  'follows.badge.new.other': '{n} new chapters',
  'follows.toast.followed': 'You will be told about new chapters',
  'follows.toast.unfollowed': 'No longer following',
  'follows.toast.undo': 'Undo',
} as const;

export const ar: { [K in keyof typeof en]: string } = {
  'follows.action.follow': 'متابعة',
  'follows.action.following': 'تتابعه',
  'follows.badge.new.one': 'فصل جديد',
  'follows.badge.new.two': 'فصلان جديدان',
  'follows.badge.new.few': '{n} فصول جديدة',
  'follows.badge.new.many': '{n} فصلًا جديدًا',
  'follows.badge.new.other': '{n} فصل جديد',
  'follows.toast.followed': 'سنخبرك بالفصول الجديدة',
  'follows.toast.unfollowed': 'أُلغيت المتابعة',
  'follows.toast.undo': 'تراجع',
};
