import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { Button } from './Button';
import { Menu, type MenuItem } from './Menu';

function mount(items: MenuItem[]) {
  return render(
    <div>
      <Menu
        label="Actions"
        items={items}
        trigger={(props) => (
          <Button variant="secondary" {...props}>
            Open
          </Button>
        )}
      />
      <button type="button">after</button>
    </div>,
  );
}

const base = (over: Partial<MenuItem> = {}): MenuItem[] => [
  { key: 'a', label: 'Alpha', onSelect: () => {}, ...over },
  { key: 'b', label: 'Beta', onSelect: () => {} },
  { key: 'c', label: 'Gamma', onSelect: () => {}, danger: true },
];

describe('Menu', () => {
  it('arrows move focus with wrap, Home/End jump, Tab closes, Escape returns focus', async () => {
    const user = userEvent.setup();
    mount(base());
    const trigger = screen.getByRole('button', { name: 'Open' });
    await user.click(trigger);
    expect(screen.getByRole('menuitem', { name: 'Alpha' })).toHaveFocus();
    await user.keyboard('{ArrowDown}');
    expect(screen.getByRole('menuitem', { name: 'Beta' })).toHaveFocus();
    await user.keyboard('{ArrowUp}{ArrowUp}');
    expect(screen.getByRole('menuitem', { name: 'Gamma' })).toHaveFocus();
    await user.keyboard('{ArrowDown}');
    expect(screen.getByRole('menuitem', { name: 'Alpha' })).toHaveFocus();
    await user.keyboard('{End}');
    expect(screen.getByRole('menuitem', { name: 'Gamma' })).toHaveFocus();
    await user.keyboard('{Home}');
    expect(screen.getByRole('menuitem', { name: 'Alpha' })).toHaveFocus();

    await user.keyboard('{Escape}');
    expect(screen.queryByRole('menu')).toBeNull();
    expect(trigger).toHaveFocus();

    await user.keyboard('{Enter}');
    expect(screen.getByRole('menu', { name: 'Actions' })).toBeInTheDocument();
    await user.tab();
    expect(screen.queryByRole('menu')).toBeNull();
    expect(screen.getByRole('button', { name: 'after' })).toHaveFocus();
  });

  it('ArrowDown on the trigger opens the menu', async () => {
    const user = userEvent.setup();
    mount(base());
    screen.getByRole('button', { name: 'Open' }).focus();
    await user.keyboard('{ArrowDown}');
    expect(screen.getByRole('menuitem', { name: 'Alpha' })).toHaveFocus();
  });

  it('checkbox items keep the menu open and report aria-checked', async () => {
    const user = userEvent.setup();
    const onSelect = vi.fn();
    mount(base({ checked: true, onSelect }));
    await user.click(screen.getByRole('button', { name: 'Open' }));
    const box = screen.getByRole('menuitemcheckbox', { name: 'Alpha' });
    expect(box).toHaveAttribute('aria-checked', 'true');
    await user.click(box);
    expect(onSelect).toHaveBeenCalledTimes(1);
    expect(screen.getByRole('menu')).toBeInTheDocument();
  });

  it('a plain item closes the menu, returns focus and runs its action', async () => {
    const user = userEvent.setup();
    const onSelect = vi.fn();
    mount(base({ onSelect }));
    const trigger = screen.getByRole('button', { name: 'Open' });
    await user.click(trigger);
    await user.click(screen.getByRole('menuitem', { name: 'Alpha' }));
    expect(onSelect).toHaveBeenCalledTimes(1);
    expect(screen.queryByRole('menu')).toBeNull();
    expect(trigger).toHaveFocus();
  });

  it('an outside press closes it', async () => {
    const user = userEvent.setup();
    mount(base());
    await user.click(screen.getByRole('button', { name: 'Open' }));
    await user.click(screen.getByRole('button', { name: 'after' }));
    expect(screen.queryByRole('menu')).toBeNull();
  });

  it('opens upwards where the bottom bar would cover it', async () => {
    const bar = document.createElement('nav');
    bar.dataset.bottomBar = '';
    document.body.append(bar);
    const rect = (top: number, height: number) => new DOMRect(0, top, 100, height);
    vi.spyOn(Element.prototype, 'getBoundingClientRect').mockImplementation(function (this: Element) {
      if (this === bar) return rect(700, 68);
      return this.getAttribute('role') === 'menu' ? rect(674, 180) : rect(630, 44);
    });
    render(
      <Menu
        items={[{ key: 'a', label: 'Delete', onSelect: vi.fn() }]}
        trigger={(p) => (
          <button type="button" {...p}>
            More
          </button>
        )}
      />,
    );
    await userEvent.click(screen.getByRole('button', { name: 'More' }));
    // 630 (the trigger's top) - 4 - 180
    expect(screen.getByRole('menu').style.top).toBe('446px');
    bar.remove();
    vi.restoreAllMocks();
  });

  it.each([
    ['at the start edge of a small phone', 10, 'end', 'ltr', '10px'],
    ['at the end edge', 306, 'start', 'ltr', '126px'],
    ['where neither side has room', 150, 'end', 'ltr', '8px'],
    ['with room, lined up with its end', 300, 'end', 'ltr', '120px'],
    ['with room, in Arabic', 20, 'end', 'rtl', '20px'],
  ] as const)('stays on the screen: %s', async (_, left, align, dir, expected) => {
    vi.spyOn(document.documentElement, 'clientWidth', 'get').mockReturnValue(360);
    vi.spyOn(Element.prototype, 'getBoundingClientRect').mockImplementation(function (this: Element) {
      return this.getAttribute('role') === 'menu'
        ? new DOMRect(0, 0, 224, 100)
        : new DOMRect(left, 50, 44, 44);
    });
    render(
      <div style={{ direction: dir }}>
        <Menu
          align={align}
          items={base()}
          trigger={(p) => (
            <button type="button" {...p}>
              More
            </button>
          )}
        />
      </div>,
    );
    await userEvent.click(screen.getByRole('button', { name: 'More' }));
    expect(screen.getByRole('menu').style.left).toBe(expected);
    vi.restoreAllMocks();
  });
});
