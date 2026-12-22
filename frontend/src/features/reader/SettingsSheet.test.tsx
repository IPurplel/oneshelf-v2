import { screen } from '@testing-library/react';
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
});
