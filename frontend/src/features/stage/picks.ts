import type { Listing } from '../../api/types';

/** How many works the stage steps through. */
export const STAGE_LIMIT = 12;

/** Testimony of war and abuse, with quotes from it on the covers. */
const NOT_ON_HOME = new Set(['positivenegatives']);

/** Home is the first screen anyone in the house sees, so its large book is never one the source rates above "safe", nor
 * from a site about violence. Both stay in the rows, on Discover and in search. */
export const suitsHome = (item: Listing) =>
  (item.content_rating === null || item.content_rating === 'safe') && !NOT_ON_HOME.has(item.source_id);

const idOf = (item: Listing) => `${item.source_id}:${item.source_key}`;

/**
 * The works on the stage, from the first page of each site's "new" list (undefined = not here yet). Sites take turns, so
 * one with a long list cannot fill it. What is shown never moves: sites answer at different times, and a book that jumps
 * under the pointer is worse than a less even mix. Until every site has answered each gives one work at most.
 */
export function mergePicks(
  shown: Listing[],
  lists: readonly (Listing[] | undefined)[],
  settled: boolean,
  limit = STAGE_LIMIT,
): Listing[] {
  const covered = lists.map((list) => (list ?? []).filter((item) => item.cover_id));
  const none = covered.every((list) => list.length === 0) && shown.length === 0;
  const pools = none && settled ? lists.map((list) => list ?? []) : covered;
  const out = [...shown];
  const seen = new Set(out.map(idOf));
  const taken = new Map<string, number>();
  for (const item of out) taken.set(item.source_id, (taken.get(item.source_id) ?? 0) + 1);
  const rounds = settled ? limit : 1;
  for (let round = 1; round <= rounds && out.length < limit; round += 1) {
    for (const pool of pools) {
      if (out.length >= limit) break;
      const item = pool.find((candidate) => !seen.has(idOf(candidate)));
      if (!item || (taken.get(item.source_id) ?? 0) >= round) continue;
      seen.add(idOf(item));
      taken.set(item.source_id, (taken.get(item.source_id) ?? 0) + 1);
      out.push(item);
    }
  }
  return out;
}
