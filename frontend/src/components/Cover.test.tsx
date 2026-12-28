import { act, fireEvent, render, screen } from '@testing-library/react';
import { Cover } from './Cover';

const img = () => document.querySelector('img');

describe('Cover', () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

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
