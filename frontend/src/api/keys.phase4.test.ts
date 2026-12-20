import { describe, expect, it } from 'vitest';
import { keys } from './keys';

describe('phase-4 query keys', () => {
  it('every follow key sits under one prefix so one invalidation refreshes them all', () => {
    expect(keys.follows.all).toEqual(['follows']);
    expect(keys.follows.list.slice(0, 1)).toEqual(keys.follows.all);
    expect(keys.follows.summary.slice(0, 1)).toEqual(keys.follows.all);
    expect(keys.follows.work('w1')).toEqual(['follows', 'work', 'w1']);
  });

  it('notification pages sit under one prefix', () => {
    expect(keys.notifications.all).toEqual(['notifications']);
    expect(keys.notifications.list.slice(0, 1)).toEqual(keys.notifications.all);
  });
});
