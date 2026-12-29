import { act, fireEvent, render, screen } from '@testing-library/react';
import { Cover } from './Cover';

const img = () => document.querySelector('img');

describe('Cover', () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => {
    vi.useRealTimers();
    vi.unstubAllGlobals();
  });

  it('asks again for a cover the server is still fetching; the title stands in until it is there', () => {
    render(<Cover coverId="c1" title="ون بيس" size="md" />);
    fireEvent.error(img() as HTMLElement);
    expect(img()).toBeNull();
    expect(screen.getByRole('img', { name: 'ون بيس' })).toHaveTextContent('ون بيس');
    act(() => void vi.advanceTimersByTime(400));
    expect(img()).toHaveAttribute('src', '/api/covers/c1');
    expect(screen.getByText('ون بيس')).toBeInTheDocument();
    fireEvent.load(img() as HTMLElement);
    expect(screen.queryByText('ون بيس')).toBeNull();
  });

  it('gives up after about half a minute and keeps the title', () => {
    render(<Cover coverId="c1" title="T" size="md" />);
    let asked = 1;
    for (let i = 0; i < 20 && img(); i++) {
      fireEvent.error(img() as HTMLElement);
      act(() => void vi.advanceTimersByTime(60_000));
      if (img()) asked++;
    }
    expect(asked).toBe(9);
    expect(img()).toBeNull();
    expect(screen.getByRole('img', { name: 'T' })).toHaveTextContent('T');
  });

  it('another cover starts from scratch', () => {
    const { rerender } = render(<Cover coverId="c1" title="T" size="md" />);
    fireEvent.error(img() as HTMLElement);
    rerender(<Cover coverId="c2" title="T" size="md" />);
    expect(img()).toHaveAttribute('src', '/api/covers/c2');
  });

  it('a cover on screen from the start is asked for at once, but not before what the reader taps', () => {
    render(
      <>
        <Cover coverId="c1" title="In sight" size="lg" first />
        <Cover coverId="c2" title="Further on" size="lg" />
      </>,
    );
    const inSight = screen.getByRole('img', { name: 'In sight' });
    expect(inSight).toHaveAttribute('loading', 'eager');
    // a high priority would hold back the request of a tap (P-6)
    expect(inSight).not.toHaveAttribute('fetchpriority', 'high');
    expect(screen.getByRole('img', { name: 'Further on' })).toHaveAttribute('loading', 'lazy');
  });

  /** the waits before a cover is asked for again */
  const expectWaits = (waits: number[]) => {
    for (const wait of waits) {
      fireEvent.error(img() as HTMLElement);
      act(() => void vi.advanceTimersByTime(wait - 1));
      expect(img()).toBeNull();
      act(() => void vi.advanceTimersByTime(1));
      expect(img()).not.toBeNull();
    }
  };

  it('on a phone a cover on screen is asked for again sooner, twice, then as patiently as any other', () => {
    vi.stubGlobal('innerWidth', 639);
    render(<Cover coverId="c1" title="T" size="lg" first />);
    expectWaits([100, 100, 1000]);
  });

  it('not on a wider window: with many covers on screen the early ones would keep the others waiting', () => {
    vi.stubGlobal('innerWidth', 640);
    render(<Cover coverId="c1" title="T" size="lg" first />);
    expectWaits([400, 700, 1000]);
  });

  it('nor for a cover that is not on screen from the start', () => {
    vi.stubGlobal('innerWidth', 390);
    render(<Cover coverId="c1" title="T" size="lg" />);
    expectWaits([400, 700, 1000]);
  });

  it('a cover that is for later keeps its box and asks for nothing; one without a picture has its title at once', () => {
    const { container, rerender } = render(<Cover coverId="c1" title="T" size="lg" later />);
    expect(img()).toBeNull();
    expect(container.firstElementChild).toHaveClass('aspect-[2/3]', 'bg-surface-sunk');
    expect(container).toHaveTextContent('');
    rerender(<Cover coverId="c1" title="T" size="lg" />);
    expect(img()).toHaveAttribute('src', '/api/covers/c1');
    rerender(<Cover coverId={null} title="T" size="lg" later />);
    expect(screen.getByRole('img', { name: 'T' })).toHaveTextContent('T');
  });
});

describe('Cover stand-in', () => {
  const look = (title: string) => {
    const { container, unmount } = render(<Cover coverId={null} title={title} size="lg" />);
    const classes = container.querySelector('[role="img"] > div')?.className ?? '';
    unmount();
    return classes;
  };

  it('sets a title with a long word smaller, so the word is not broken', () => {
    expect(look('One Piece')).toContain('text-title-3');
    expect(look('Vagabond')).toContain('text-lead');
    expect(look('OnePieceM')).not.toMatch(/text-lead|text-title-3/);
    expect(look('المستكشفون في الأرض')).not.toMatch(/text-lead|text-title-3/);
  });
});
