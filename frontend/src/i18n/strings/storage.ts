// Skeleton for Settings > Storage & backup (phase 3). P3-7 extends it; keys added here are fixed contract.
export const en = {
  'storage.title': 'Storage and backup',
  'storage.root.data': 'Database',
  'storage.root.cache': 'Cache',
  'storage.root.content': 'Saved files',
  'storage.root.backup': 'Backups',
  'storage.state.ok': 'Working',
  'storage.state.unavailable': 'Not reachable',
  'storage.state.unadopted': 'Needs to be confirmed by the owner',
  'storage.backup.title': 'Backups',
  'storage.backup.empty': 'No backups yet.',
  'storage.backup.verified': 'Checked',
  'storage.backup.unverified': 'Not checked',
} as const;

export const ar: { [K in keyof typeof en]: string } = {
  'storage.title': 'التخزين والنسخ الاحتياطي',
  'storage.root.data': 'قاعدة البيانات',
  'storage.root.cache': 'الذاكرة المؤقتة',
  'storage.root.content': 'الملفات المحفوظة',
  'storage.root.backup': 'النسخ الاحتياطية',
  'storage.state.ok': 'يعمل',
  'storage.state.unavailable': 'لا يمكن الوصول إليه',
  'storage.state.unadopted': 'يحتاج إلى تأكيد المالك',
  'storage.backup.title': 'النسخ الاحتياطية',
  'storage.backup.empty': 'لا نسخ احتياطية بعد.',
  'storage.backup.verified': 'تم الفحص',
  'storage.backup.unverified': 'لم يُفحص',
};
