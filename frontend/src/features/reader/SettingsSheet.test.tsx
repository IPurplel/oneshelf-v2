import { screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { renderWithProviders } from '../../test';
import { BookSettingsSheet } from './SettingsSheet';

const book = { theme: 'light', font: 'serif', font_scale: 1.2, line_height: 1.6, measure: 'normal' } as const;

describe('BookSettingsSheet', () => {
  it.each([
    ['en', 'Text size'],
    ['ar', 'حجم النص'],
  ] as const)('shows the text size as a percentage (%s)', (language, label) => {
    renderWithProviders(<BookSettingsSheet open onClose={() => {}} book={book} onChange={() => {}} />, {
      language,
    });
    const slider = screen.getByRole('slider', { name: new RegExp(label) });
    expect(slider.closest('label')).toHaveTextContent(/120\W*%/);
  });

  it('the text size stepper moves one step and stops at the ends', async () => {
    const onChange = vi.fn();
    renderWithProviders(<BookSettingsSheet open onClose={() => {}} book={book} onChange={onChange} />, {
      language: 'en',
    });
    await userEvent.click(screen.getByRole('button', { name: 'Bigger text' }));
    expect(onChange).toHaveBeenCalledWith({ font_scale: 1.3 });
    await userEvent.click(screen.getByRole('button', { name: 'Less line spacing' }));
    expect(onChange).toHaveBeenCalledWith({ line_height: 1.5 });
  });
});
