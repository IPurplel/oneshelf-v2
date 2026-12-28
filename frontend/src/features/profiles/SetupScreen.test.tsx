import { screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { keys } from '../../api/keys';
import {
  mockApi,
  otherPin,
  owner,
  problem,
  randomPin,
  renderWithProviders,
  sessionFor,
  sessionSetup,
  toArabicIndic,
} from '../../test';
import { axeViolations } from '../../test/axe';
import SetupScreen from './SetupScreen';

function mount(language: 'ar' | 'en' = 'en') {
  return renderWithProviders(<SetupScreen />, {
    route: '/setup',
    path: '/setup',
    language,
    session: sessionSetup,
    routes: [
      { path: '/', element: <p>home reached</p> },
      { path: '/profiles', element: <p>picker reached</p> },
    ],
  });
}

async function fillStepOne(name = 'Sara') {
  await userEvent.type(screen.getByLabelText('Name'), name);
  await userEvent.click(screen.getByRole('button', { name: 'Continue' }));
}

describe('SetupScreen', () => {
  it('shows step 1 of 2 and blocks an empty name with an inline message', async () => {
    mount();
    expect(screen.getByText('Step 1 of 2')).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: 'Continue' }));
    expect(screen.getByText('Enter a name for the profile.')).toBeInTheDocument();
    expect(screen.getByText('Step 1 of 2')).toBeInTheDocument();
  });

  it('creates the owner with the chosen PIN and goes home', async () => {
    const pin = randomPin();
    const api = mockApi([{ method: 'POST', path: '/api/setup', status: 201, body: sessionFor(owner) }]);
    const view = mount();
    view.queryClient.setQueryData(['shelf'], 'stale');
    await userEvent.type(screen.getByLabelText('Name'), 'Sara');
    await userEvent.click(screen.getByRole('radio', { name: 'Clay' }));
    await userEvent.click(screen.getByRole('button', { name: 'Choose 🌿' }));
    await userEvent.click(screen.getByRole('button', { name: 'Continue' }));
    expect(screen.getByText('Step 2 of 2')).toBeInTheDocument();
    await userEvent.type(screen.getByLabelText('PIN (4 to 8 digits)'), pin);
    await userEvent.type(screen.getByLabelText('Repeat the PIN'), pin);
    await userEvent.click(screen.getByRole('button', { name: 'Create profile and start' }));
    await screen.findByText('home reached');
    expect(api.calls[0]?.body).toEqual({
      name: 'Sara',
      avatar: '🌿',
      color: 'clay',
      ui_language: 'en',
      pin,
    });
    expect(view.queryClient.getQueryData(['shelf'])).toBeUndefined();
    expect(view.queryClient.getQueryData(keys.session)).toEqual(sessionFor(owner));
  });

  it('a mismatch blocks submit and says so', async () => {
    const api = mockApi([]);
    mount();
    await fillStepOne();
    const pin = randomPin();
    await userEvent.type(screen.getByLabelText('PIN (4 to 8 digits)'), pin);
    await userEvent.type(screen.getByLabelText('Repeat the PIN'), otherPin(pin));
    await userEvent.click(screen.getByRole('button', { name: 'Create profile and start' }));
    expect(screen.getByText("The two PINs don't match.")).toBeInTheDocument();
    expect(api.calls).toHaveLength(0);
  });

  it('a PIN of the wrong length blocks submit', async () => {
    const pin = randomPin(3);
    const api = mockApi([]);
    mount();
    await fillStepOne();
    const field = screen.getByLabelText('PIN (4 to 8 digits)');
    await userEvent.type(field, pin);
    await userEvent.type(screen.getByLabelText('Repeat the PIN'), pin);
    await userEvent.click(screen.getByRole('button', { name: 'Create profile and start' }));
    expect(screen.getByText('The PIN has 4 to 8 digits.')).toBeInTheDocument();
    expect(api.calls).toHaveLength(0);
  });

  it('never holds more than 8 digits', async () => {
    mockApi([]);
    mount();
    await fillStepOne();
    const field = screen.getByLabelText('PIN (4 to 8 digits)');
    const nine = randomPin(9);
    await userEvent.type(field, nine);
    expect(field).toHaveValue(nine.slice(0, 8));
  });

  it('sends Arabic-Indic digits normalised and uses the chosen language', async () => {
    const api = mockApi([{ method: 'POST', path: '/api/setup', status: 201, body: sessionFor(owner) }]);
    const pin = randomPin();
    mount('ar');
    await userEvent.type(screen.getByLabelText('الاسم'), 'سارة');
    await userEvent.click(screen.getByRole('button', { name: 'متابعة' }));
    expect(screen.getByText('2 من 2')).toBeInTheDocument();
    await userEvent.type(screen.getByLabelText('الرمز (من 4 إلى 8 أرقام)'), toArabicIndic(pin));
    await userEvent.type(screen.getByLabelText('أعد كتابة الرمز'), toArabicIndic(pin));
    await userEvent.click(screen.getByRole('button', { name: 'أنشئ الملف وابدأ' }));
    await screen.findByText('home reached');
    expect(api.calls[0]?.body).toMatchObject({ pin, ui_language: 'ar', name: 'سارة' });
  });

  it('the language choice switches the screen at once', async () => {
    mount('en');
    await userEvent.click(screen.getByRole('radio', { name: 'العربية' }));
    expect(screen.getByLabelText('الاسم')).toBeInTheDocument();
  });

  it('a second setup attempt sends the user to the picker', async () => {
    mockApi([{ method: 'POST', path: '/api/setup', status: 409, body: problem('SETUP_ALREADY_DONE', 409) }]);
    mount();
    await fillStepOne();
    const pin = randomPin();
    await userEvent.type(screen.getByLabelText('PIN (4 to 8 digits)'), pin);
    await userEvent.type(screen.getByLabelText('Repeat the PIN'), pin);
    await userEvent.click(screen.getByRole('button', { name: 'Create profile and start' }));
    await screen.findByText('picker reached');
  });

  it.each(['ar', 'en'] as const)('step 1 and the PIN step pass axe (%s)', async (language) => {
    const { container } = mount(language);
    expect(await axeViolations(container)).toEqual([]);
    await userEvent.type(screen.getByLabelText(language === 'ar' ? 'الاسم' : 'Name'), 'Sara');
    await userEvent.click(screen.getByRole('button', { name: language === 'ar' ? 'متابعة' : 'Continue' }));
    expect(await axeViolations(container)).toEqual([]);
  });

  it('leads with the name and keeps every picture and colour behind one line', async () => {
    mount();
    const fold = screen.getByText('Picture and colour').closest('details');
    expect(fold).not.toHaveAttribute('open');
    await userEvent.click(screen.getByText('Picture and colour'));
    expect(fold).toHaveAttribute('open');
    expect(fold).toContainElement(screen.getByRole('button', { name: 'Choose 🌿' }));
    expect(fold).toContainElement(screen.getByRole('radio', { name: 'Clay' }));
  });
});
