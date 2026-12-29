import { act, fireEvent, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { Search } from 'lucide-react';
import type { ReactNode } from 'react';
import { useState } from 'react';
import { Switch } from '../features/settings/Switch';
import { renderWithProviders } from '../test';
import { Badge } from './Badge';
import { Button } from './Button';
import { Chip } from './Chip';
import { IconButton } from './IconButton';
import { Menu } from './Menu';
import { ProgressLine } from './ProgressLine';
import { Segmented } from './Segmented';
import { Skeleton } from './Skeleton';

/** renderWithProviders cannot rerender through its providers; a harness swaps the child instead. */
let swap: (next: ReactNode) => void = () => {};
function Harness({ first }: { first: ReactNode }) {
  const [node, setNode] = useState(first);
  swap = setNode;
  return <>{node}</>;
}
function mountSwappable(first: ReactNode) {
  renderWithProviders(<Harness first={first} />);
  return (next: ReactNode) => act(() => swap(next));
}

describe('motion vocabulary (DESIGN 6.1)', () => {
  it('buttons and chips press', () => {
    renderWithProviders(
      <>
        <Button>a</Button>
        <IconButton icon={Search} label="s" />
        <Chip label="c" onToggle={() => {}} />
        <Switch label="sw" checked={false} onChange={() => {}} />
      </>,
    );
    for (const el of [
      screen.getByRole('button', { name: 'a' }),
      screen.getByRole('button', { name: 's' }),
      screen.getByRole('button', { name: 'c' }),
      screen.getByRole('switch'),
    ])
      expect(el.className).toContain('os-press');
  });

  it('skeleton breathes and the progress fill fills once', () => {
    const { container } = renderWithProviders(
      <>
        <Skeleton data-testid="sk" />
        <ProgressLine value={0.5} label="p" animate />
      </>,
    );
    expect(screen.getByTestId('sk').className).toContain('os-breathe');
    expect(container.querySelector('[role=progressbar] > div')?.className).toContain('os-fill');
  });

  it('menu panel opens out of its button', async () => {
    renderWithProviders(
      <Menu
        items={[{ key: 'a', label: 'A', onSelect: () => {} }]}
        trigger={(p) => (
          <button type="button" {...p}>
            open
          </button>
        )}
      />,
    );
    await userEvent.click(screen.getByRole('button', { name: 'open' }));
    expect(screen.getByRole('menu').className).toContain('os-menu');
  });

  it('Button success state shows the success label, announces it and keeps both labels in the layout', () => {
    const rerender = mountSwappable(<Button successLabel="Saved">Save</Button>);
    expect(screen.queryByText('Saved', { selector: '[aria-live] *, [aria-live]' })).toBeNull();
    rerender(
      <Button success successLabel="Saved">
        Save
      </Button>,
    );
    const live = screen.getByText('Saved', { selector: '[aria-live="polite"]' });
    expect(live).toBeInTheDocument();
    expect(screen.getByRole('button').querySelector('svg')).not.toBeNull();
    // the idle label stays rendered (hidden) so the width does not jump
    expect(screen.getByText('Save', { ignore: '[aria-live]' })).toBeInTheDocument();
  });

  it('Badge pops only when the count rises', () => {
    const rerender = mountSwappable(<Badge tone="count" count={3} />);
    const chip = () => screen.getByText(/^\d+$/);
    expect(chip().className).not.toContain('os-pop');
    rerender(<Badge tone="count" count={4} />);
    expect(chip().className).toContain('os-pop');
    fireEvent.animationEnd(chip());
    expect(chip().className).not.toContain('os-pop');
    rerender(<Badge tone="count" count={2} />);
    expect(chip().className).not.toContain('os-pop');
  });

  it('Segmented puts its thumb on the row the chosen segment is on', () => {
    const box = (
      prop: 'offsetLeft' | 'offsetTop' | 'offsetWidth' | 'offsetHeight',
      b: number,
      rest: number,
    ) =>
      vi.spyOn(HTMLElement.prototype, prop, 'get').mockImplementation(function (this: HTMLElement) {
        return this.textContent === 'B' ? b : rest;
      });
    const spies = [box('offsetLeft', 0, 0), box('offsetTop', 44, 0), box('offsetWidth', 80, 90)];
    spies.push(box('offsetHeight', 44, 44));
    const { container } = renderWithProviders(
      <Segmented
        label="L"
        value="b"
        onChange={() => {}}
        options={[
          { value: 'a', label: 'A' },
          { value: 'b', label: 'B' },
        ]}
      />,
    );
    const thumb = container.querySelector('[data-segmented-thumb]') as HTMLElement;
    expect(thumb.style.transform).toBe('translate(0px, 44px) scale(80, 44)');
    for (const spy of spies) spy.mockRestore();
  });

  it('Segmented keeps its name when the label is not drawn', () => {
    renderWithProviders(
      <Segmented
        hideLabel
        label="Theme"
        value="a"
        onChange={() => {}}
        options={[{ value: 'a', label: 'A' }]}
      />,
    );
    expect(screen.getByRole('radiogroup', { name: 'Theme' })).toBeInTheDocument();
    expect(screen.getByText('Theme')).toHaveClass('sr-only');
  });

  it('Segmented has a thumb element and still selects with keys', async () => {
    const onChange = vi.fn();
    const { container } = renderWithProviders(
      <Segmented
        label="L"
        value="a"
        onChange={onChange}
        options={[
          { value: 'a', label: 'A' },
          { value: 'b', label: 'B' },
        ]}
      />,
    );
    expect(container.querySelector('[data-segmented-thumb]')).not.toBeNull();
    await userEvent.tab();
    await userEvent.keyboard('{ArrowDown}');
    expect(onChange).toHaveBeenLastCalledWith('b');
  });
});
