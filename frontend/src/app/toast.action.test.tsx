import { act, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { renderWithProviders } from '../test';
import { ToastProvider, useToast } from './toast';

function Trigger({ onUndo }: { onUndo: () => void }) {
  const { confirm } = useToast();
  return (
    <button
      type="button"
      onClick={() => confirm('Unfollowed', { action: { label: 'Undo', onClick: onUndo } })}
    >
      go
    </button>
  );
}

describe('Toast with an action (phase 4: unfollow undo)', () => {
  it('shows the action button and runs it once, closing the toast', async () => {
    const onUndo = vi.fn();
    renderWithProviders(
      <ToastProvider>
        <Trigger onUndo={onUndo} />
      </ToastProvider>,
    );
    await userEvent.click(screen.getByRole('button', { name: 'go' }));
    await userEvent.click(screen.getByRole('button', { name: 'Undo' }));
    expect(onUndo).toHaveBeenCalledTimes(1);
    expect(screen.queryByText('Unfollowed')).not.toBeInTheDocument();
  });

  it('gives the action a 44 px target on phones (DESIGN §12; sm is desktop-only)', async () => {
    renderWithProviders(
      <ToastProvider>
        <Trigger onUndo={() => {}} />
      </ToastProvider>,
    );
    await userEvent.click(screen.getByRole('button', { name: 'go' }));
    expect(screen.getByRole('button', { name: 'Undo' })).toHaveClass('min-h-11');
  });

  it('stays longer than a plain confirmation so the action can be reached', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    try {
      renderWithProviders(
        <ToastProvider>
          <Trigger onUndo={() => {}} />
        </ToastProvider>,
      );
      const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime });
      await user.click(screen.getByRole('button', { name: 'go' }));
      await act(async () => {
        vi.advanceTimersByTime(4100);
      });
      expect(screen.getByText('Unfollowed')).toBeInTheDocument();
      await act(async () => {
        vi.advanceTimersByTime(6000);
      });
      expect(screen.queryByText('Unfollowed')).not.toBeInTheDocument();
    } finally {
      vi.useRealTimers();
    }
  });
});
