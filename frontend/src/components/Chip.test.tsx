import { screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { useState } from 'react';
import { renderWithProviders } from '../test';
import { axeViolations } from '../test/axe';
import { Chip } from './Chip';

const languages = ['ar', 'en'] as const;

function Toggle() {
  const [on, setOn] = useState(false);
  return <Chip label="مانغا" selected={on} onToggle={() => setOn(!on)} />;
}

describe.each(languages)('Chip (%s)', (language) => {
  it('as a toggle is a pressed/unpressed button that passes axe', async () => {
    const { container } = renderWithProviders(<Toggle />, { language });
    const chip = screen.getByRole('button', { name: 'مانغا' });
    expect(chip).toHaveAttribute('aria-pressed', 'false');
    await userEvent.click(chip);
    expect(chip).toHaveAttribute('aria-pressed', 'true');
    expect(await axeViolations(container)).toEqual([]);
  });

  it('with onRemove has a labelled remove button and no toggle', async () => {
    const onRemove = vi.fn();
    const { container } = renderWithProviders(
      <Chip label="Isekai" onRemove={onRemove} removeLabel="Remove Isekai" />,
      { language },
    );
    expect(screen.queryByRole('button', { name: 'Isekai' })).toBeNull();
    await userEvent.click(screen.getByRole('button', { name: 'Remove Isekai' }));
    expect(onRemove).toHaveBeenCalledTimes(1);
    expect(await axeViolations(container)).toEqual([]);
  });

  it('isolates the label (user text in either script) and uses only tokens', () => {
    renderWithProviders(<Chip label="One Piece" selected onToggle={() => {}} />, { language });
    const chip = screen.getByRole('button', { name: 'One Piece' });
    expect(chip.querySelector('bdi')).not.toBeNull();
    expect(chip.className).toContain('bg-text');
    expect(chip.className).toContain('min-h-11');
  });
});
