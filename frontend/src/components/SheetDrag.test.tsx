import { fireEvent, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { Search } from 'lucide-react';
import { useState } from 'react';
import { renderWithProviders } from '../test';
import { Button } from './Button';
import { Chip } from './Chip';
import { IconButton } from './IconButton';
import { Menu } from './Menu';
import { Segmented } from './Segmented';
import { Sheet } from './Sheet';

function Harness({ onClose }: { onClose?: () => void }) {
  const [open, setOpen] = useState(false);
  return (
    <>
      <Button onClick={() => setOpen(true)}>Open</Button>
      <Sheet
        open={open}
        onClose={() => {
          onClose?.();
          setOpen(false);
        }}
        title="Sheet title"
      >
        <Button>Inside</Button>
      </Sheet>
    </>
  );
}

async function openSheet(onClose?: () => void) {
  renderWithProviders(<Harness onClose={onClose} />, { language: 'en' });
  const opener = screen.getByRole('button', { name: 'Open' });
  await userEvent.click(opener);
  const dialog = screen.getByRole('dialog');
  Object.defineProperty(dialog, 'offsetHeight', { configurable: true, value: 400 });
  const grab = dialog.querySelector<HTMLElement>('[data-sheet-grab]');
  return { opener, dialog, grab };
}

const touch = (clientY: number) => ({ pointerType: 'touch', pointerId: 1, isPrimary: true, clientY });

describe('Sheet drag to close', () => {
  let clock = 0;
  beforeEach(() => {
    clock = 0;
    vi.spyOn(performance, 'now').mockImplementation(() => clock);
  });
  afterEach(() => vi.restoreAllMocks());

  it('renders a hidden-from-AT grab handle (36 x 4, 44 px area)', async () => {
    const { grab } = await openSheet();
    expect(grab).not.toBeNull();
    expect(grab).toHaveAttribute('aria-hidden', 'true');
    expect(grab?.className).toContain('h-11');
    const handle = grab?.firstElementChild as HTMLElement;
    expect(handle.className).toContain('w-9');
    expect(handle.className).toContain('h-1');
    expect(handle.className).toContain('bg-border-strong');
  });

  it('follows the finger and closes past 30 % of the height, restoring focus', async () => {
    const onClose = vi.fn();
    const { opener, dialog, grab } = await openSheet(onClose);
    fireEvent.pointerDown(grab as HTMLElement, touch(100));
    clock = 600;
    fireEvent.pointerMove(grab as HTMLElement, touch(250));
    expect(dialog.style.transform).toBe('translateY(150px)');
    fireEvent.pointerUp(grab as HTMLElement, touch(250)); // 150 > 120
    expect(onClose).toHaveBeenCalledTimes(1);
    expect(screen.queryByRole('dialog')).toBeNull();
    expect(opener).toHaveFocus();
  });

  it('springs back below the threshold with a transform transition', async () => {
    const onClose = vi.fn();
    const { dialog, grab } = await openSheet(onClose);
    fireEvent.pointerDown(grab as HTMLElement, touch(100));
    clock = 1000;
    fireEvent.pointerMove(grab as HTMLElement, touch(180));
    fireEvent.pointerUp(grab as HTMLElement, touch(180)); // 80 < 120, slow
    expect(onClose).not.toHaveBeenCalled();
    expect(dialog.style.transform).toBe('');
    expect(dialog.style.transition).toContain('transform');
    expect(dialog.style.transition).toContain('--dur-moderate');
  });

  it('closes on a fast downward flick even when short', async () => {
    const onClose = vi.fn();
    const { grab } = await openSheet(onClose);
    fireEvent.pointerDown(grab as HTMLElement, touch(100));
    clock = 50;
    fireEvent.pointerMove(grab as HTMLElement, touch(160)); // 1.2 px/ms
    fireEvent.pointerUp(grab as HTMLElement, touch(160));
    expect(onClose).toHaveBeenCalledTimes(1);
  });

  it('resists upward drags', async () => {
    const { dialog, grab } = await openSheet();
    fireEvent.pointerDown(grab as HTMLElement, touch(300));
    clock = 500;
    fireEvent.pointerMove(grab as HTMLElement, touch(100));
    const y = Number(/translateY\((-?[\d.]+)px\)/.exec(dialog.style.transform)?.[1]);
    expect(y).toBeLessThan(0);
    expect(y).toBeGreaterThan(-100);
  });

  it('D1: keeps the dragged transform after closing, clears it on reopen', async () => {
    const { opener, dialog, grab } = await openSheet();
    fireEvent.pointerDown(grab as HTMLElement, touch(100));
    clock = 600;
    fireEvent.pointerMove(grab as HTMLElement, touch(250));
    fireEvent.pointerUp(grab as HTMLElement, touch(250));
    expect(screen.queryByRole('dialog')).toBeNull();
    expect(dialog.style.transform).toBe('translateY(150px)');
    await userEvent.click(opener);
    expect(dialog.style.transform).toBe('');
  });

  it('D2: a pause before lifting is not a flick', async () => {
    const onClose = vi.fn();
    const { dialog, grab } = await openSheet(onClose);
    fireEvent.pointerDown(grab as HTMLElement, touch(100));
    clock = 20;
    fireEvent.pointerMove(grab as HTMLElement, touch(160)); // 3 px/ms
    clock = 400; // held still
    fireEvent.pointerUp(grab as HTMLElement, touch(160));
    expect(onClose).not.toHaveBeenCalled();
    expect(dialog.style.transform).toBe('');
  });

  it('D3: no header drag where the sheet is a dialog (a desktop)', async () => {
    const original = window.matchMedia;
    window.matchMedia = ((q: string) =>
      ({ matches: q.includes('1024px'), media: q }) as MediaQueryList) as typeof window.matchMedia;
    try {
      const { dialog } = await openSheet();
      const header = screen.getByRole('heading', { name: 'Sheet title' }).parentElement as HTMLElement;
      fireEvent.pointerDown(header, touch(100));
      clock = 500;
      fireEvent.pointerMove(header, touch(300));
      expect(dialog.style.transform).toBe('');
    } finally {
      window.matchMedia = original;
    }
  });

  it('has a visible close button in the sheet header (gesture alternative)', async () => {
    const onClose = vi.fn();
    await openSheet(onClose);
    await userEvent.click(screen.getByRole('button', { name: 'Close' }));
    expect(onClose).toHaveBeenCalledTimes(1);
  });

  it('ignores mouse pointers', async () => {
    const { dialog, grab } = await openSheet();
    fireEvent.pointerDown(grab as HTMLElement, { pointerType: 'mouse', pointerId: 1, clientY: 100 });
    fireEvent.pointerMove(grab as HTMLElement, { pointerType: 'mouse', pointerId: 1, clientY: 300 });
    expect(dialog.style.transform).toBe('');
  });
});

describe('Coarse pointer sizing', () => {
  it('IconButton, Chip, Segmented and Button sm carry pointer-coarse 44 px classes', () => {
    renderWithProviders(
      <>
        <IconButton label="Find" icon={Search} />
        <Chip label="Tag" selected={false} onToggle={() => {}} />
        <Segmented
          label="Mode"
          value="a"
          onChange={() => {}}
          options={[
            { value: 'a', label: 'A' },
            { value: 'b', label: 'B' },
          ]}
        />
        <Button size="sm">Small</Button>
      </>,
      { language: 'en' },
    );
    expect(screen.getByRole('button', { name: 'Find' }).className).toContain('pointer-coarse:min-h-11');
    expect(screen.getByRole('button', { name: 'Tag' }).className).toContain('pointer-coarse:min-h-11');
    expect(screen.getByRole('radio', { name: 'A' }).className).toContain('pointer-coarse:min-w-11');
    const sm = screen.getByRole('button', { name: 'Small' }).className;
    expect(sm).toContain('pointer-coarse:min-h-11');
    expect(sm).toContain('pointer-coarse:px-4');
  });

  it('Menu items are at least 44 px on coarse pointers', async () => {
    renderWithProviders(
      <Menu
        items={[{ key: 'x', label: 'Do it', onSelect: () => {} }]}
        trigger={(p) => <IconButton label="More" icon={Search} {...p} />}
      />,
      { language: 'en' },
    );
    await userEvent.click(screen.getByRole('button', { name: 'More' }));
    expect(screen.getByRole('menuitem').className).toContain('pointer-coarse:min-h-11');
  });
});
