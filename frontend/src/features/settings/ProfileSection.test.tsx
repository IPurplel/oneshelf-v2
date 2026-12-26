import { screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { member, mockApi, renderWithProviders, sessionFor } from '../../test';
import { ProfileSection } from './ProfileSection';

function mount(language: 'ar' | 'en' = 'en') {
  return renderWithProviders(<ProfileSection profile={member} />, {
    path: '/settings',
    route: '/settings',
    language,
    session: sessionFor(member),
  });
}

describe('ProfileSection (settings layout)', () => {
  it('groups the identity controls as rows', async () => {
    mockApi([]);
    mount();
    // the section's own title says it: no second heading over the fields
    expect(screen.queryByRole('heading')).not.toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Change' })).toBeInTheDocument();
    expect(screen.getByRole('radiogroup', { name: 'Colour' })).toBeInTheDocument();
    expect(screen.getByRole('radiogroup', { name: 'Language' })).toBeInTheDocument();
    // the 24-emoji grid is not on the page until "Change" is pressed
    expect(screen.queryByRole('button', { name: /^Choose / })).not.toBeInTheDocument();
  });

  it('the avatar sheet opens and choosing an emoji updates the preview in the row', async () => {
    mockApi([]);
    mount();
    await userEvent.click(screen.getByRole('button', { name: 'Change' }));
    const sheet = await screen.findByRole('dialog', { name: 'Choose an avatar' });
    await userEvent.click(within(sheet).getByRole('button', { name: 'Choose 🦊' }));
    await userEvent.click(within(sheet).getByRole('button', { name: 'Done' }));
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    expect(screen.getByText('🦊')).toBeInTheDocument();
  });

  it('colour swatches move with the arrow keys and keep one tab stop', async () => {
    mockApi([]);
    mount();
    const group = screen.getByRole('radiogroup', { name: 'Colour' });
    const radios = within(group).getAllByRole('radio');
    const checked = radios.findIndex((r) => r.getAttribute('aria-checked') === 'true');
    expect(radios.filter((r) => r.tabIndex === 0)).toHaveLength(1);
    radios[checked]?.focus();
    await userEvent.keyboard('{ArrowRight}');
    const after = within(group)
      .getAllByRole('radio')
      .findIndex((r) => r.getAttribute('aria-checked') === 'true');
    expect(after).toBe((checked + 1) % radios.length);
    expect(radios[after]).toHaveFocus();
  });

  it('saving shows the Button success state (check + Saved, live region inside the button), then clears it', async () => {
    mockApi([{ method: 'PATCH', path: '/api/me', body: member }]);
    mount();
    const button = screen.getByRole('button', { name: 'Save changes' });
    const live = button.querySelector('[aria-live="polite"]') as HTMLElement;
    expect(live).toBeInTheDocument();
    expect(live).toBeEmptyDOMElement();
    await userEvent.click(button);
    await vi.waitFor(() => expect(live).toHaveTextContent('Saved'));
    // no second, hand-rolled live span beside the button
    expect(document.querySelectorAll('[aria-live="polite"]')).toHaveLength(1);
    await vi.waitFor(() => expect(live).toBeEmptyDOMElement(), { timeout: 3000 });
  });

  it('the switch-profile row is named for the action, not the screen', async () => {
    mockApi([]);
    mount('ar');
    expect(screen.getByText('تبديل الملف')).toBeInTheDocument();
    expect(screen.queryByText('قائمة الملفات')).not.toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'تبديل الملف' })).toHaveTextContent('تبديل');
  });

  it('the English switch row says Switch profile with a short Switch button', async () => {
    mockApi([]);
    mount();
    expect(screen.queryByText('Profile picker')).not.toBeInTheDocument();
    const button = screen.getByRole('button', { name: 'Switch profile' });
    expect(button).toHaveTextContent(/^Switch$/);
  });
});
