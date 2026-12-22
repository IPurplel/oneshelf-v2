import { fireEvent, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { useRef, useState } from 'react';
import { renderWithProviders } from '../test';
import { axeViolations } from '../test/axe';
import { Button } from './Button';
import { Dialog } from './Dialog';
import { Sheet } from './Sheet';

function Harness({
  Component = Dialog,
  withInitial = false,
}: {
  Component?: typeof Dialog;
  withInitial?: boolean;
}) {
  const [open, setOpen] = useState(false);
  const second = useRef<HTMLButtonElement>(null);
  return (
    <>
      <Button onClick={() => setOpen(true)}>Open</Button>
      <Component
        open={open}
        onClose={() => setOpen(false)}
        title="Enter Omar's PIN"
        description="Four to eight digits."
        initialFocus={withInitial ? second : undefined}
      >
        <Button>First</Button>
        <Button ref={second}>Second</Button>
      </Component>
    </>
  );
}

describe.each(['ar', 'en'] as const)('Dialog (%s)', (language) => {
  it('opens as a labelled, described modal and passes axe', async () => {
    const { container } = renderWithProviders(<Harness />, { language });
    expect(screen.queryByRole('dialog')).toBeNull();
    await userEvent.click(screen.getByRole('button', { name: 'Open' }));
    const dialog = screen.getByRole('dialog', { name: "Enter Omar's PIN" });
    expect(dialog).toHaveAccessibleDescription('Four to eight digits.');
    expect(await axeViolations(container)).toEqual([]);
  });

  it('moves focus inside on open', async () => {
    renderWithProviders(<Harness />, { language });
    await userEvent.click(screen.getByRole('button', { name: 'Open' }));
    expect(screen.getByRole('dialog').contains(document.activeElement)).toBe(true);
  });

  it('honours initialFocus', async () => {
    renderWithProviders(<Harness withInitial />, { language });
    await userEvent.click(screen.getByRole('button', { name: 'Open' }));
    expect(screen.getByRole('button', { name: 'Second' })).toHaveFocus();
  });

  it('closes on Escape and restores focus to the opener', async () => {
    renderWithProviders(<Harness />, { language });
    const opener = screen.getByRole('button', { name: 'Open' });
    await userEvent.click(opener);
    await userEvent.keyboard('{Escape}');
    expect(screen.queryByRole('dialog')).toBeNull();
    expect(opener).toHaveFocus();
  });
});

describe('Sheet', () => {
  it('has the same API and behaviour as Dialog', async () => {
    const { container } = renderWithProviders(<Harness Component={Sheet} />, { language: 'ar' });
    const opener = screen.getByRole('button', { name: 'Open' });
    await userEvent.click(opener);
    expect(screen.getByRole('dialog', { name: "Enter Omar's PIN" })).toBeInTheDocument();
    expect(await axeViolations(container)).toEqual([]);
    await userEvent.keyboard('{Escape}');
    expect(screen.queryByRole('dialog')).toBeNull();
    expect(opener).toHaveFocus();
  });
});

describe('backdrop dismissal', () => {
  it('a press inside released on the backdrop keeps the dialog', async () => {
    renderWithProviders(<Harness />);
    await userEvent.click(screen.getByRole('button', { name: 'Open' }));
    const dialog = screen.getByRole('dialog');
    fireEvent.pointerDown(screen.getByRole('button', { name: 'First' }));
    fireEvent.click(dialog);
    expect(screen.getByRole('dialog')).toBeInTheDocument();
  });

  it('a press and release on the backdrop closes it', async () => {
    renderWithProviders(<Harness />);
    await userEvent.click(screen.getByRole('button', { name: 'Open' }));
    await userEvent.click(screen.getByRole('dialog'));
    expect(screen.queryByRole('dialog')).toBeNull();
  });
});
