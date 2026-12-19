import { useMutation, useQueryClient } from '@tanstack/react-query';
import { useId, useState } from 'react';
import { useNavigate } from 'react-router';
import { ApiError, api } from '../../api/client';
import { keys } from '../../api/keys';
import type { ProfileColor, SessionState, SetupRequest, UiLanguage } from '../../api/types';
import { Button } from '../../components/Button';
import { ErrorState } from '../../components/ErrorState';
import { Segmented } from '../../components/Segmented';
import { I18nProvider, useT } from '../../i18n';
import { isValidPin, normalizeDigits } from '../../lib/digits';
import { AVATARS } from './avatars';
import { Keypad, PinField } from './PinPad';
import { AvatarField, ColorField } from './pickers';

const RESET_COMMAND = 'python -m oneshelf.cli reset-owner-pin';

/** First run, the one stepped flow (DESIGN §7): who you are, then the owner PIN. No default PIN, no skip. */
export default function SetupScreen() {
  const initial = useT().lang;
  const [language, setLanguage] = useState<UiLanguage>(initial);
  // The chosen language applies to this screen at once, so the PIN step is read in it.
  return (
    <I18nProvider language={language}>
      <SetupForm language={language} onLanguage={setLanguage} />
    </I18nProvider>
  );
}

function SetupForm({ language, onLanguage }: { language: UiLanguage; onLanguage: (l: UiLanguage) => void }) {
  const { t } = useT();
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const nameId = useId();
  const [step, setStep] = useState<1 | 2>(1);
  const [name, setName] = useState('');
  const [avatar, setAvatar] = useState(AVATARS[0] ?? '');
  const [color, setColor] = useState<ProfileColor>('forest');
  const [nameError, setNameError] = useState(false);
  const [pin, setPin] = useState('');
  const [confirm, setConfirm] = useState('');
  const [active, setActive] = useState<'pin' | 'confirm'>('pin');
  const [pinError, setPinError] = useState<string | null>(null);
  const [mismatch, setMismatch] = useState(false);
  const [failure, setFailure] = useState<unknown>(null);

  const create = useMutation({
    // E3: the PIN dialog-style error handling lives here, not in RequireProfile (review A2)
    mutationKey: ['session', 'setup'],
    mutationFn: (body: SetupRequest) => api.post<SessionState>('/api/setup', body),
    gcTime: 0,
    onSuccess: (state) => {
      queryClient.clear();
      queryClient.setQueryData(keys.session, state);
      navigate('/', { replace: true });
    },
    onError: (error) => {
      if (error instanceof ApiError && error.code === 'SETUP_ALREADY_DONE') {
        queryClient.removeQueries({ queryKey: keys.session });
        navigate('/profiles', { replace: true });
      } else {
        setFailure(error);
      }
    },
  });

  const toStepTwo = () => {
    if (!name.trim()) {
      setNameError(true);
      return;
    }
    setStep(2);
  };

  const submit = () => {
    if (!isValidPin(pin)) {
      setPinError(t('profiles.pin.length'));
      return;
    }
    if (pin !== confirm) {
      setPinError(null);
      setMismatch(true);
      return;
    }
    setMismatch(false);
    setPinError(null);
    const body: SetupRequest = {
      name: name.trim(),
      avatar,
      color,
      ui_language: language,
      pin: normalizeDigits(pin),
    };
    setPin('');
    setConfirm('');
    setFailure(null);
    // the PIN is a variable of the mutation: reset drops it from the mutation cache once the call settles
    create.mutate(body, { onSettled: () => create.reset() });
  };

  return (
    <main
      id="main"
      className="mx-auto flex min-h-dvh w-full max-w-105 flex-col justify-center gap-6 px-4 py-7"
    >
      <header className="flex flex-col gap-1">
        <p className="text-small text-text-muted">
          {t('profiles.setup.step', { step: step === 1 ? '1' : '2', total: '2' })}
        </p>
        <h1 className="text-title-2 font-semibold">
          {t(step === 1 ? 'profiles.setup.title' : 'profiles.setup.pinTitle')}
        </h1>
        {step === 1 ? <p className="text-body text-text-muted">{t('profiles.setup.intro')}</p> : null}
      </header>

      {step === 1 ? (
        <form
          className="flex flex-col gap-5"
          onSubmit={(event) => {
            event.preventDefault();
            toStepTwo();
          }}
          noValidate
        >
          <div className="flex flex-col gap-2">
            <label htmlFor={nameId} className="text-small font-medium">
              {t('profiles.setup.name')}
            </label>
            <input
              id={nameId}
              value={name}
              maxLength={40}
              autoComplete="off"
              aria-invalid={nameError && !name.trim() ? true : undefined}
              aria-describedby={nameError && !name.trim() ? `${nameId}-err` : undefined}
              onChange={(event) => {
                setName(event.target.value);
                setNameError(false);
              }}
              className="min-h-11 rounded-control border border-border-strong bg-surface-sunk px-3"
            />
            {nameError && !name.trim() ? (
              <p id={`${nameId}-err`} role="alert" className="text-small text-danger">
                {t('profiles.setup.name.required')}
              </p>
            ) : null}
          </div>

          <AvatarField value={avatar} color={color} onChange={setAvatar} />
          <ColorField value={color} onChange={setColor} />

          <Segmented<UiLanguage>
            label={t('profiles.setup.language')}
            value={language}
            onChange={onLanguage}
            options={[
              { value: 'ar', label: 'العربية' },
              { value: 'en', label: 'English' },
            ]}
          />

          <Button type="submit" variant="primary">
            {t('profiles.setup.next')}
          </Button>
        </form>
      ) : (
        <form
          className="flex flex-col gap-5"
          onSubmit={(event) => {
            event.preventDefault();
            submit();
          }}
          noValidate
        >
          <p className="text-body">{t('profiles.setup.pinWhat')}</p>
          <PinField
            label={t('profiles.setup.pin')}
            value={pin}
            onChange={(v) => {
              setPin(v);
              setPinError(null);
              setMismatch(false);
            }}
            onFocus={() => setActive('pin')}
            hint={t('profiles.setup.pinHint')}
            error={pinError}
            autoFocus
          />
          <PinField
            label={t('profiles.setup.pinConfirm')}
            value={confirm}
            onChange={(v) => {
              setConfirm(v);
              setMismatch(false);
            }}
            onFocus={() => setActive('confirm')}
            error={mismatch ? t('profiles.setup.mismatch') : null}
          />
          <Keypad
            value={active === 'pin' ? pin : confirm}
            onChange={(v) => {
              if (active === 'pin') {
                setPin(v);
                setPinError(null);
              } else setConfirm(v);
              setMismatch(false);
            }}
          />
          <p className="text-small text-text-muted">{t('profiles.setup.pinReset')}</p>
          <code dir="ltr" className="block select-all rounded-control bg-surface-sunk p-3 text-small">
            {RESET_COMMAND}
          </code>
          {failure ? <ErrorState error={failure} /> : null}
          <div className="flex gap-3">
            <Button variant="quiet" onClick={() => setStep(1)}>
              {t('profiles.setup.back')}
            </Button>
            <Button type="submit" variant="primary" loading={create.isPending} className="flex-1">
              {t('profiles.setup.create')}
            </Button>
          </div>
        </form>
      )}
    </main>
  );
}
