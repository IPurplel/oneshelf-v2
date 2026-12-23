import type { MonitorAccount, MonitorDefaults } from '../../api/types';
import { normalizeDigits } from '../../lib/digits';

export const GIB = 1024 ** 3;
/** Keep in step with defaults.ACCOUNT_LIMIT_MAX. */
const LIMIT_MAX = 100_000;

/** What a limit field holds: a whole number, null for empty, or undefined when it is neither. */
export function parseLimit(raw: string): number | null | undefined {
  const text = normalizeDigits(raw.trim());
  if (text === '') return null;
  const n = Number(text);
  return /^\d+$/.test(text) && n <= LIMIT_MAX ? n : undefined;
}

export const spaceLimit = (a: MonitorAccount, d: MonitorDefaults): number =>
  (a.storage_gib ?? d.storage_gib) * GIB;
export const dailyLimit = (a: MonitorAccount, d: MonitorDefaults): number =>
  a.downloads_per_day ?? d.downloads_per_day;

export type AccountState = 'suspended' | 'blocked' | 'space' | 'daily';

/** The one thing worth saying about an account, the owner's own decisions first. */
export function accountState(a: MonitorAccount, d: MonitorDefaults): AccountState | null {
  if (a.is_owner) return null;
  if (a.suspended) return 'suspended';
  if (a.downloads_blocked) return 'blocked';
  if (a.used_bytes >= spaceLimit(a, d)) return 'space';
  if (a.downloads_24h >= dailyLimit(a, d)) return 'daily';
  return null;
}
