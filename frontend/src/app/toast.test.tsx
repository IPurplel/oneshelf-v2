import { act, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { renderWithProviders } from '../test';
import { axeViolations } from '../test/axe';
import { ToastProvider, useToast } from './toast';

function Trigger({ texts }: { texts: string[] }) {
  const { confirm } = useToast();
  return (
    <button
      type="button"
      onClick={() => {
        for (const x of texts) confirm(x);
      }}
    >
      go
    </button>
  );
}
const mount = (texts: string[]) =>
  renderWithProviders(
    <ToastProvider>
      <Trigger texts={texts} />
    </ToastProvider>,
  );

describe('Toast', () => {
  it('announces a confirmation in a polite status region', async () => {
    const { container } = mount(['Added to shelf']);
    expect(screen.getByRole('status')).toHaveAttribute('aria-live', 'polite');
    await userEvent.click(screen.getByRole('button', { name: 'go' }));
    expect(screen.getByRole('status')).toHaveTextContent('Added to shelf');
    expect(await axeViolations(container)).toEqual([]);
  });

  it('shows one toast at a time and never stacks', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    try {
      mount(['First', 'Second']);
      const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime });
      await user.click(screen.getByRole('button', { name: 'go' }));
      expect(screen.getByText('First')).toBeInTheDocument();
      expect(screen.queryByText('Second')).not.toBeInTheDocument();
      await act(async () => {
        vi.advanceTimersByTime(4100);
      });
      expect(screen.queryByText('First')).not.toBeInTheDocument();
      expect(screen.getByText('Second')).toBeInTheDocument();
    } finally {
      vi.useRealTimers();
    }
  });

  it('pauses while hovered and can be dismissed', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    try {
      mount(['Saved']);
      const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime });
      await user.click(screen.getByRole('button', { name: 'go' }));
      await user.hover(screen.getByText('Saved'));
      await act(async () => {
        vi.advanceTimersByTime(10_000);
      });
      expect(screen.getByText('Saved')).toBeInTheDocument();
      await user.click(screen.getByRole('button', { name: 'Dismiss' }));
      expect(screen.queryByText('Saved')).not.toBeInTheDocument();
    } finally {
      vi.useRealTimers();
    }
  });

  it('A6: from 640 px it sits beside the rail, not above a bottom bar', async () => {
    mount(['Saved']);
    await userEvent.click(screen.getByRole('button', { name: 'go' }));
    const cls = screen.getByRole('status').className;
    expect(cls).toContain('sm:start-24');
    expect(cls).toContain('sm:bottom-6');
    expect(cls).toContain('sm:inset-x-auto');
  });
});
