import { screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import {
  mockApi,
  otherPin,
  owner,
  problem,
  randomPin,
  renderWithProviders,
  sessionFor,
  toArabicIndic,
} from '../../test';
import { axeViolations } from '../../test/axe';
import { ChangePinSection } from './ChangePinSection';

const mount = (language: 'ar' | 'en' = 'en') =>
  renderWithProviders(<ChangePinSection />, { language, session: sessionFor(owner) });

const openDialog = async (name = 'Change') => {
  await userEvent.click(screen.getByRole('button', { name }));
  return screen.findByRole('dialog');
};

async function fill(current: string, next: string, again: string) {
  await openDialog();
  await userEvent.type(screen.getByLabelText('Current PIN'), current);
  await userEvent.type(screen.getByLabelText('New PIN (4 to 8 digits)'), next);
  await userEvent.type(screen.getByLabelText('Repeat the new PIN'), again);
  await userEvent.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Change PIN' }));
}

describe('ChangePinSection', () => {
  it('shows the row with a Change button and no fields until opened', () => {
    mockApi([]);
    mount();
    expect(screen.getByText('Owner PIN')).toBeInTheDocument();
    expect(screen.queryByLabelText('Current PIN')).not.toBeInTheDocument();
  });

  it('a mismatch blocks the request', async () => {
    const api = mockApi([]);
    mount();
    const [current, next] = [randomPin(), randomPin()];
    await fill(current, next, otherPin(next));
    expect(screen.getByText("The two new PINs don't match.")).toBeInTheDocument();
    expect(api.calls).toHaveLength(0);
  });

  it('a PIN of the wrong length blocks the request', async () => {
    const api = mockApi([]);
    mount();
    const short = randomPin(3);
    await fill(randomPin(), short, short);
    expect(screen.getByText('The PIN has 4 to 8 digits.')).toBeInTheDocument();
    expect(api.calls).toHaveLength(0);
  });

  it('sends {current_pin, new_pin} normalised, clears the fields and confirms', async () => {
    const [current, next] = [randomPin(), randomPin()];
    const api = mockApi([{ method: 'PUT', path: '/api/me/pin', status: 204 }]);
    mount('ar');
    await openDialog('تغيير');
    await userEvent.type(screen.getByLabelText('الرمز الحالي'), toArabicIndic(current));
    await userEvent.type(screen.getByLabelText('الرمز الجديد (من 4 إلى 8 أرقام)'), next);
    await userEvent.type(screen.getByLabelText('أعد كتابة الرمز الجديد'), next);
    await userEvent.click(screen.getByRole('button', { name: 'غيّر الرمز' }));
    expect(await screen.findByText('غُيّر الرمز')).toBeInTheDocument();
    // the confirmation lives inside the Change button, in the same muted style as every save
    expect(screen.getByText('غُيّر الرمز').closest('button')).not.toBeNull();
    expect(api.calls[0]?.body).toEqual({ current_pin: current, new_pin: next });
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    expect(screen.queryByLabelText('الرمز الحالي')).not.toBeInTheDocument();
  });

  it('PIN_INVALID shows the tries left', async () => {
    mockApi([
      {
        method: 'PUT',
        path: '/api/me/pin',
        status: 401,
        body: problem('PIN_INVALID', 401, { profile_id: owner.id, attempts_left: 3 }),
      },
    ]);
    const view = mount();
    const [current, next] = [randomPin(), randomPin()];
    await fill(current, next, next);
    expect(await screen.findByText('Wrong PIN. 3 tries left.')).toBeInTheDocument();
    expect(screen.getByRole('dialog')).toBeInTheDocument();
    const cached = JSON.stringify(
      view.queryClient
        .getMutationCache()
        .getAll()
        .map((m) => [m.state.variables, m.state.error]),
    );
    expect(cached).not.toContain(current);
    expect(cached).not.toContain(next);
  });

  it('PIN_LOCKED shows the wait', async () => {
    mockApi([
      {
        method: 'PUT',
        path: '/api/me/pin',
        status: 429,
        body: problem('PIN_LOCKED', 429, { retry_after: 600 }),
      },
    ]);
    mount();
    const next = randomPin();
    await fill(randomPin(), next, next);
    expect(await screen.findByText('Too many wrong tries. Try again in 10 min.')).toBeInTheDocument();
  });

  it.each(['ar', 'en'] as const)('passes axe (%s)', async (language) => {
    const { container } = mount(language);
    expect(await axeViolations(container)).toEqual([]);
    await openDialog(language === 'ar' ? 'تغيير' : 'Change');
    expect(await axeViolations(container)).toEqual([]);
  });
});
