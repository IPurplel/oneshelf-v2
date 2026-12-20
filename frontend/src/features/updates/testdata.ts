import type { Notification, NotificationPage } from '../../api/types';

const unit = (id: string, number: string) => ({ unit_id: id, number, title: null });

/** "Now" in the tests is 2026-12-20 12:00 UTC. */
export const NOW = '2026-12-20T12:00:00Z';

export const vagabond: Notification = {
  id: 'n-3',
  kind: 'release',
  work_id: 'w-vg',
  work_title: 'Vagabond',
  cover_id: null,
  track_id: 't-vg',
  source_id: 'mangadex',
  language: 'en',
  unit_count: 3,
  units: [unit('u-1', '326'), unit('u-2', '327'), unit('u-3', '328')],
  created_at: '2026-12-20T09:00:00Z',
  read: false,
};
export const solo: Notification = {
  id: 'n-2',
  kind: 'release',
  work_id: 'w-solo',
  work_title: 'أرض الأحلام',
  cover_id: null,
  track_id: 't-solo',
  source_id: '3asq',
  language: 'ar',
  unit_count: 1,
  units: [unit('u-9', '45')],
  created_at: '2026-12-19T10:00:00Z',
  read: true,
};
export const older: Notification = {
  id: 'n-1',
  kind: 'release',
  work_id: 'w-old',
  work_title: 'Frieren',
  cover_id: null,
  track_id: 't-old',
  source_id: 'mangadex',
  language: 'en',
  unit_count: 8,
  units: [unit('u-20', '100'), unit('u-21', '101'), unit('u-22', '102'), unit('u-23', '103')],
  created_at: '2026-12-10T10:00:00Z',
  read: true,
};

export const page = (
  items: Notification[],
  unread = items.filter((n) => !n.read).length,
  next_before: string | null = null,
): NotificationPage => ({ items, unread, next_before });
