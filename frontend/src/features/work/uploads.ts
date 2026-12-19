import type { Unit } from '../../api/types';

/** A chapter number can be uploaded by several scanlation groups: one row per number, the other uploads behind it. */
export interface UploadRow {
  rep: Unit;
  others: Unit[];
}

const readable = (u: Unit): boolean =>
  u.availability !== 'unavailable' && u.availability !== 'external' && !u.missing;

/** Distinct group names of a track's units, most uploads first (ties: first seen). Same rule as E44's `groups`. */
export function groupNames(units: Unit[]): string[] {
  const count = new Map<string, number>();
  for (const u of units) for (const g of u.groups) count.set(g, (count.get(g) ?? 0) + 1);
  return [...count.keys()]
    .map((name, i) => ({ name, i }))
    .sort((a, b) => (count.get(b.name) ?? 0) - (count.get(a.name) ?? 0) || a.i - b.i)
    .map((x) => x.name);
}

/** Groups the units by chapter number (units without one never merge). The representative is a readable upload
 * first, then the first preferred group in the order the owner of the profile gave them, then source order. The
 * result is in reading order. Mirrors `reader/navigation.neighbours` on the server. */
export function collapseUploads(units: Unit[], preferred: readonly string[]): UploadRow[] {
  const ordered = [...units].sort((a, b) => a.order - b.order);
  const byNumber = new Map<string, Unit[]>();
  const rows: Unit[][] = [];
  for (const u of ordered) {
    if (u.number === null) {
      rows.push([u]);
      continue;
    }
    const same = byNumber.get(u.number);
    if (same) same.push(u);
    else {
      const list = [u];
      byNumber.set(u.number, list);
      rows.push(list);
    }
  }
  const rank = (u: Unit): number => {
    const i = preferred.findIndex((g) => u.groups.includes(g));
    return i < 0 ? preferred.length : i;
  };
  return rows.map((list) => {
    const sorted = [...list].sort(
      (a, b) => Number(readable(b)) - Number(readable(a)) || rank(a) - rank(b) || a.order - b.order,
    );
    const [rep, ...others] = sorted as [Unit, ...Unit[]];
    return { rep, others: others.sort((a, b) => a.order - b.order) };
  });
}
