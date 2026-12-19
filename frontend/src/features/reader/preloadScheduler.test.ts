import { describe, expect, it } from 'vitest';
import { PreloadScheduler } from './preloadScheduler';

function setup(count = 40, cfg = { ahead: 3, behind: 1, maxInflight: 3 }) {
  const started: string[] = [];
  const cancelled: string[] = [];
  const settlers = new Map<string, () => void>();
  const scheduler = new PreloadScheduler({
    ...cfg,
    load: (url, onSettle) => {
      started.push(url);
      settlers.set(url, onSettle);
      return { cancel: () => cancelled.push(url) };
    },
  });
  scheduler.setPages(Array.from({ length: count }, (_, i) => `/p/${i}?v=a`));
  return { scheduler, started, cancelled, settle: (url: string) => settlers.get(url)?.() };
}

describe('PreloadScheduler', () => {
  it('requests the current page with hint=view and issues no preload before it settles', () => {
    const { scheduler, started } = setup();
    scheduler.setCurrent(0);
    expect(scheduler.urlFor(0)).toBe('/p/0?v=a&hint=view');
    expect(started).toEqual([]);
  });

  it('after the current page settles preloads ahead then behind at hint=near', () => {
    const { scheduler, started } = setup();
    scheduler.setCurrent(5);
    scheduler.currentSettled(5);
    expect(started).toEqual(['/p/6?v=a&hint=near', '/p/7?v=a&hint=near', '/p/8?v=a&hint=near']);
  });

  it('never exceeds the in-flight limit and continues as requests settle', () => {
    const { scheduler, started, settle } = setup();
    scheduler.setCurrent(5);
    scheduler.currentSettled(5);
    expect(started).toHaveLength(3);
    settle('/p/6?v=a&hint=near');
    expect(started).toHaveLength(4);
    expect(started[3]).toBe('/p/4?v=a&hint=near');
  });

  it('opening a 40-page chapter at page 0 makes at most 1 + AHEAD + BEHIND requests', () => {
    const { scheduler, started, settle } = setup();
    scheduler.setCurrent(0);
    scheduler.currentSettled(0);
    for (const url of [...started]) settle(url);
    expect(started.length).toBeLessThanOrEqual(3 + 1);
    expect(started).toEqual(['/p/1?v=a&hint=near', '/p/2?v=a&hint=near', '/p/3?v=a&hint=near']);
  });

  it('jumping cancels preloads outside the new window and the new page goes first', () => {
    const { scheduler, started, cancelled } = setup();
    scheduler.setCurrent(2);
    scheduler.currentSettled(2);
    expect(started).toEqual(['/p/3?v=a&hint=near', '/p/4?v=a&hint=near', '/p/5?v=a&hint=near']);
    scheduler.setCurrent(15);
    expect(cancelled.sort()).toEqual(['/p/3?v=a&hint=near', '/p/4?v=a&hint=near', '/p/5?v=a&hint=near']);
    expect(scheduler.urlFor(15)).toBe('/p/15?v=a&hint=view');
    expect(started).toHaveLength(3); // nothing new until page 15 settles
    scheduler.currentSettled(15);
    expect(started[3]).toBe('/p/16?v=a&hint=near');
  });

  it('a preload in flight for the page that becomes current is cancelled and re-requested as view', () => {
    const { scheduler, cancelled } = setup();
    scheduler.setCurrent(0);
    scheduler.currentSettled(0);
    scheduler.setCurrent(1);
    expect(cancelled).toContain('/p/1?v=a&hint=near');
    expect(scheduler.urlFor(1)).toBe('/p/1?v=a&hint=view');
  });

  it('a page that finished preloading is shown from the same URL so the browser cache serves it', () => {
    const { scheduler, settle } = setup();
    scheduler.setCurrent(0);
    scheduler.currentSettled(0);
    settle('/p/1?v=a&hint=near');
    scheduler.setCurrent(1);
    expect(scheduler.urlFor(1)).toBe('/p/1?v=a&hint=near');
    expect(scheduler.isLoaded(1)).toBe(true);
  });

  it('does not preload outside the chapter', () => {
    const { scheduler, started } = setup(2);
    scheduler.setCurrent(1);
    scheduler.currentSettled(1);
    expect(started).toEqual(['/p/0?v=a&hint=near']);
  });

  it('dispose cancels everything', () => {
    const { scheduler, cancelled } = setup();
    scheduler.setCurrent(0);
    scheduler.currentSettled(0);
    scheduler.dispose();
    expect(cancelled).toHaveLength(3);
  });
});
