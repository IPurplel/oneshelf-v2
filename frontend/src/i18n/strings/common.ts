export const en = {
  'common.loading': 'Loading',
  'common.retry': 'Try again',
  'common.cancel': 'Cancel',
  'common.close': 'Close',
  'common.save': 'Save',
  'common.skipToContent': 'Skip to content',
  'common.error.title': 'Something went wrong',
  'common.more': 'More',
  'common.less': 'Less',
  'common.row.prev': 'Back in {name}',
  'common.row.next': 'Next in {name}',
} as const;

export const ar: { [K in keyof typeof en]: string } = {
  'common.loading': 'جارٍ التحميل',
  'common.retry': 'أعد المحاولة',
  'common.cancel': 'إلغاء',
  'common.close': 'إغلاق',
  'common.save': 'حفظ',
  'common.skipToContent': 'تخطَّ إلى المحتوى',
  'common.error.title': 'لم يكتمل الطلب',
  'common.more': 'المزيد',
  'common.less': 'أقل',
  'common.row.prev': 'السابق في {name}',
  'common.row.next': 'التالي في {name}',
};
