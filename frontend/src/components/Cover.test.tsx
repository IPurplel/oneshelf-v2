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
    const further = screen.getByRole('img', { name: 'Further on' });
    expect(further).toHaveAttribute('loading', 'lazy');
    const names = further.getAttributeNames();
    expect(names.indexOf('loading')).toBeLessThan(names.indexOf('src'));
  });

  it('a cover on screen is asked for again sooner, twice, then as patiently as any other', () => {
    render(<Cover coverId="c1" title="T" size="lg" first />);
    for (const wait of [100, 100, 1000]) {
      fireEvent.error(img() as HTMLElement);
      act(() => void vi.advanceTimersByTime(wait - 1));
      expect(img()).toBeNull();
      act(() => void vi.advanceTimersByTime(1));
      expect(img()).not.toBeNull();
    }
  });

  it('any other cover is left alone for the whole first wait', () => {
    render(<Cover coverId="c1" title="T" size="lg" />);
    fireEvent.error(img() as HTMLElement);
    act(() => void vi.advanceTimersByTime(399));
    expect(img()).toBeNull();
    act(() => void vi.advanceTimersByTime(1));
    expect(img()).not.toBeNull();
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
