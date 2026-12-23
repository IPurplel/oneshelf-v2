import { cleanup, fireEvent, screen } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { renderWithProviders } from '../../test';
import type { PagedDirection } from './direction';
import { PagedView } from './PagedView';
import { pageList } from './readerFixtures';

const touch = { pointerType: 'touch', pointerId: 1 } as const;

function setup(
  over: {
    index?: number;
    dir?: PagedDirection;
    fit?: 'width' | 'height' | 'original';
    language?: 'en' | 'ar';
    pairWith?: readonly [number, number];
  } = {},
) {
  const onAction = vi.fn();
  const list = pageList(5);
  renderWithProviders(
    <PagedView
      source="3asq"
      pages={list.pages}
      index={over.index ?? 2}
      pairWith={over.pairWith ?? null}
      dir={over.dir ?? 'ltr'}
      fit={over.fit ?? 'width'}
      urlFor={(i) => `/p/${i}`}
      onSettled={() => {}}
      onRetry={() => {}}
      onAction={onAction}
      endCard={<div>end</div>}
      fallbackAspect={0.7}
      onNatural={() => {}}
    />,
    { language: over.language ?? 'en' },
  );
  const stage = screen.getByTestId('paged-stage');
  const slide = screen.getByTestId('paged-slide');
  return { onAction, stage, slide };
}

describe('PagedView follow-the-finger drag (DESIGN §7.1)', () => {
  let now = 0;
  beforeEach(() => {
    now = 1000;
    vi.spyOn(performance, 'now').mockImplementation(() => now);
  });
  afterEach(() => vi.restoreAllMocks());

  it('moves the page with a touch drag', () => {
    const { stage, slide } = setup();
    fireEvent.pointerDown(stage, { ...touch, clientX: 500, clientY: 300 });
    fireEvent.pointerMove(stage, { ...touch, clientX: 460, clientY: 302 });
    expect(slide.style.transform).toBe('translateX(-40px)');
  });

  it('commits a long drag: turns the page and resets the offset without a transition', () => {
    const { stage, slide, onAction } = setup();
    fireEvent.pointerDown(stage, { ...touch, clientX: 800, clientY: 300 });
    now += 400;
    fireEvent.pointerMove(stage, { ...touch, clientX: 400, clientY: 302 });
    fireEvent.pointerUp(stage, { ...touch, clientX: 400, clientY: 302 });
    expect(onAction).toHaveBeenCalledWith('next');
    expect(slide.style.transform).toBe('');
    expect(slide.classList.contains('reader-spring')).toBe(false);
  });

  it('commits a fast short flick', () => {
    const { stage, onAction } = setup();
    fireEvent.pointerDown(stage, { ...touch, clientX: 500, clientY: 300 });
    now += 40;
    fireEvent.pointerMove(stage, { ...touch, clientX: 450, clientY: 300 });
    now += 30;
    fireEvent.pointerUp(stage, { ...touch, clientX: 450, clientY: 300 });
    expect(onAction).toHaveBeenCalledWith('next');
  });

  it('springs back a short slow drag', () => {
    const { stage, slide, onAction } = setup();
    fireEvent.pointerDown(stage, { ...touch, clientX: 500, clientY: 300 });
    now += 600;
    fireEvent.pointerMove(stage, { ...touch, clientX: 440, clientY: 300 });
    fireEvent.pointerUp(stage, { ...touch, clientX: 440, clientY: 300 });
    expect(onAction).not.toHaveBeenCalled();
    expect(slide.style.transform).toBe('');
    expect(slide.classList.contains('reader-spring')).toBe(true);
  });

  it('a drag is not also a tap', () => {
    const { stage, onAction } = setup();
    fireEvent.pointerDown(stage, { ...touch, clientX: 500, clientY: 300 });
    now += 600;
    fireEvent.pointerMove(stage, { ...touch, clientX: 440, clientY: 300 });
    fireEvent.pointerUp(stage, { ...touch, clientX: 440, clientY: 300 });
    fireEvent.click(stage, { clientX: 440, clientY: 300 });
    expect(onAction).not.toHaveBeenCalled();
  });

  it('resists with a rubber band when there is no previous page', () => {
    const { stage, slide } = setup({ index: 0 });
    fireEvent.pointerDown(stage, { ...touch, clientX: 100, clientY: 300 });
    fireEvent.pointerMove(stage, { ...touch, clientX: 200, clientY: 300 });
    expect(slide.style.transform).toBe('translateX(35px)');
  });

  it('a touch swipe on the end card asks for the next chapter (DESIGN §11)', () => {
    const { stage, onAction } = setup({ index: 5 });
    fireEvent.pointerDown(stage, { ...touch, clientX: 800, clientY: 300 });
    now += 300;
    fireEvent.pointerMove(stage, { ...touch, clientX: 300, clientY: 300 });
    fireEvent.pointerUp(stage, { ...touch, clientX: 300, clientY: 300 });
    expect(onAction).toHaveBeenCalledWith('next');
  });

  it('follows the work direction on commit (RTL: rightward is next)', () => {
    const { stage, onAction } = setup({ dir: 'rtl' });
    fireEvent.pointerDown(stage, { ...touch, clientX: 100, clientY: 300 });
    now += 400;
    fireEvent.pointerMove(stage, { ...touch, clientX: 600, clientY: 300 });
    fireEvent.pointerUp(stage, { ...touch, clientX: 600, clientY: 300 });
    expect(onAction).toHaveBeenCalledWith('next');
  });

  it('never drags when vertical movement dominates', () => {
    const { stage, slide } = setup();
    fireEvent.pointerDown(stage, { ...touch, clientX: 500, clientY: 300 });
    fireEvent.pointerMove(stage, { ...touch, clientX: 490, clientY: 340 });
    fireEvent.pointerMove(stage, { ...touch, clientX: 300, clientY: 345 });
    expect(slide.style.transform).toBe('');
  });

  it('never drags at original size', () => {
    const { stage, slide } = setup({ fit: 'original' });
    fireEvent.pointerDown(stage, { ...touch, clientX: 500, clientY: 300 });
    fireEvent.pointerMove(stage, { ...touch, clientX: 400, clientY: 300 });
    expect(slide.style.transform).toBe('');
  });

  it('a second finger cancels the drag', () => {
    const { stage, slide, onAction } = setup();
    fireEvent.pointerDown(stage, { ...touch, clientX: 800, clientY: 300 });
    fireEvent.pointerMove(stage, { ...touch, clientX: 700, clientY: 300 });
    fireEvent.pointerDown(stage, { pointerType: 'touch', pointerId: 2, clientX: 200, clientY: 300 });
    expect(slide.style.transform).toBe('');
    fireEvent.pointerUp(stage, { ...touch, clientX: 300, clientY: 300 });
    expect(onAction).not.toHaveBeenCalled();
  });
});

describe('TapZoneHint in PagedView', () => {
  const coarse = (matches: boolean) => {
    window.matchMedia = ((query: string) => ({
      matches: matches && query.includes('coarse'),
      media: query,
      addEventListener() {},
      removeEventListener() {},
    })) as unknown as typeof window.matchMedia;
  };
  beforeEach(() => localStorage.clear());

  it('is not shown on a fine pointer', () => {
    coarse(false);
    setup();
    expect(screen.queryByRole('button', { name: /Got it/ })).toBeNull();
  });

  it('shows once on touch, names the zones for an LTR work, and never again after a tap', () => {
    coarse(true);
    const { onAction } = setup({ dir: 'ltr' });
    const hint = screen.getByRole('button', { name: /Got it/ });
    const cells = hint.querySelectorAll('[data-zone]');
    expect([...cells].map((c) => c.getAttribute('data-zone'))).toEqual(['prev', 'menu', 'next']);
    fireEvent.click(hint);
    expect(screen.queryByRole('button', { name: /Got it/ })).toBeNull();
    expect(onAction).not.toHaveBeenCalled();
    expect(localStorage.getItem('oneshelf.readerHint.v1')).toBe('1');
    cleanup();
    setup();
    expect(screen.queryByRole('button', { name: /Got it/ })).toBeNull();
  });

  it('puts next on the left for an RTL work, in Arabic', () => {
    coarse(true);
    setup({ dir: 'rtl', language: 'ar' });
    const hint = screen.getByRole('button', { name: /فهمت/ });
    const cells = [...hint.querySelectorAll('[data-zone]')];
    expect(cells.map((c) => c.getAttribute('data-zone'))).toEqual(['next', 'menu', 'prev']);
    expect(cells.map((c) => c.textContent)).toEqual(['التالي', 'القائمة', 'السابق']);
  });

  it('any key dismisses it', () => {
    coarse(true);
    setup();
    fireEvent.keyDown(document, { key: 'ArrowRight' });
    expect(screen.queryByRole('button', { name: /Got it/ })).toBeNull();
    expect(localStorage.getItem('oneshelf.readerHint.v1')).toBe('1');
  });
});

describe('two facing pages', () => {
  it('shows both in the reading direction of the work, each with its own name', () => {
    setup({ fit: 'height', index: 1, pairWith: [1, 2], dir: 'rtl' });
    expect(screen.getAllByRole('img').map((x) => x.getAttribute('alt'))).toEqual([
      'Page 2 of 5',
      'Page 3 of 5',
    ]);
    expect(screen.getByTestId('paged-pair')).toHaveAttribute('dir', 'rtl');
  });
});

describe('mouse wheel', () => {
  let now = 0;
  beforeEach(() => {
    now = 1000;
    vi.spyOn(performance, 'now').mockImplementation(() => now);
  });
  afterEach(() => vi.restoreAllMocks());

  it('turns one page per gesture when the whole page is on screen', () => {
    const { stage, onAction } = setup({ fit: 'height' });
    fireEvent.wheel(stage, { deltaY: 100 });
    now += 30;
    fireEvent.wheel(stage, { deltaY: 100 });
    expect(onAction.mock.calls).toEqual([['next']]);
    now += 400;
    fireEvent.wheel(stage, { deltaY: -100 });
    expect(onAction.mock.calls).toEqual([['next'], ['prev']]);
  });

  it('scrolls instead when the page is taller than the screen, and never leaves the chapter', () => {
    const tall = setup({ fit: 'width' });
    fireEvent.wheel(tall.stage, { deltaY: 100 });
    expect(tall.onAction).not.toHaveBeenCalled();
    cleanup();
    const end = setup({ fit: 'height', index: 5 });
    fireEvent.wheel(end.stage, { deltaY: 100 });
    expect(end.onAction).not.toHaveBeenCalled();
  });
});
