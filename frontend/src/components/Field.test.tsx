import { screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { useState } from 'react';
import { renderWithProviders } from '../test';
import { axeViolations } from '../test/axe';
import { Field } from './Field';

const languages = ['ar', 'en'] as const;

function Controlled(props: { multiline?: boolean; error?: string | null; hint?: string }) {
  const [v, setV] = useState('');
  return <Field label="الاسم" value={v} onChange={setV} maxLength={60} {...props} />;
}

describe.each(languages)('Field (%s)', (language) => {
  it('is a labelled text input that types and passes axe', async () => {
    const { container } = renderWithProviders(<Controlled hint="حتى 60 حرفًا" />, { language });
    const input = screen.getByRole('textbox', { name: 'الاسم' });
    expect(input.tagName).toBe('INPUT');
    expect(input).toHaveAttribute('dir', 'auto');
    expect(input).toHaveAttribute('maxlength', '60');
    await userEvent.type(input, 'رفّ الصيف');
    expect(input).toHaveValue('رفّ الصيف');
    expect(input).toHaveAccessibleDescription('حتى 60 حرفًا');
    expect(await axeViolations(container)).toEqual([]);
  });

  it('is a textarea when multiline', () => {
    renderWithProviders(<Controlled multiline />, { language });
    expect(screen.getByRole('textbox', { name: 'الاسم' }).tagName).toBe('TEXTAREA');
  });

  it('shows an error as text, marks the control invalid and describes it', async () => {
    const { container } = renderWithProviders(<Controlled error="تستخدم هذا الاسم من قبل." />, {
      language,
    });
    const input = screen.getByRole('textbox', { name: 'الاسم' });
    expect(input).toHaveAttribute('aria-invalid', 'true');
    expect(input).toHaveAccessibleDescription('تستخدم هذا الاسم من قبل.');
    expect(await axeViolations(container)).toEqual([]);
  });

  it('is not invalid without an error', () => {
    renderWithProviders(<Controlled />, { language });
    expect(screen.getByRole('textbox')).not.toHaveAttribute('aria-invalid');
  });
});
