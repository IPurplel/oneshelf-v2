import { useMutation, useQueryClient } from '@tanstack/react-query';
import { ChevronDown } from 'lucide-react';
import { useState } from 'react';
import { useNavigate } from 'react-router';
import { ApiError, api } from '../../api/client';
import { keys } from '../../api/keys';
import type { ProfileColor, SessionState, SetupRequest, UiLanguage } from '../../api/types';
import { Avatar } from '../../components/Avatar';
import { Button } from '../../components/Button';
import { ErrorState } from '../../components/ErrorState';
import { Field } from '../../components/Field';
import { Segmented } from '../../components/Segmented';
import { I18nProvider, useT } from '../../i18n';
import { isValidPin, normalizeDigits } from '../../lib/digits';
import { AuthShell } from './AuthShell';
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
    <AuthShell
      title={t(step === 1 ? 'profiles.setup.title' : 'profiles.setup.pinTitle')}
      note={
        <>
          {t('profiles.setup.step', { step: step === 1 ? '1' : '2', total: '2' })}
          {step === 1 ? <span className="mt-1 block">{t('profiles.setup.intro')}</span> : null}
        </>
      }
    >
      {step === 1 ? (
        <form
          className="flex flex-col gap-5"
          onSubmit={(event) => {
            event.preventDefault();
            toStepTwo();
          }}
          noValidate
        >
          <Field
            label={t('profiles.setup.name')}
            value={name}
            maxLength={40}
            autoComplete="off"
            error={nameError && !name.trim() ? t('profiles.setup.name.required') : null}
            onChange={(v) => {
              setName(v);
              setNameError(false);
            }}
          />

          {/* a name is enough to go on: the picture and the colour wait behind one line that shows them */}
          <details className="group rounded-control border border-border">
            <summary className="flex min-h-14 cursor-pointer list-none items-center gap-3 rounded-control px-3 py-2 hover:bg-fill [&::-webkit-details-marker]:hidden">
              <Avatar profile={{ avatar, color }} size="sm" />
              <span className="min-w-0 flex-1 text-body">{t('profiles.setup.look')}</span>
              <ChevronDown
                aria-hidden="true"
                size={20}
                strokeWidth={1.75}
                className="shrink-0 text-text-muted group-open:rotate-180"
              />
            </summary>
            <div className="flex flex-col gap-5 px-3 pt-2 pb-3">
              <AvatarField value={avatar} color={color} onChange={setAvatar} preview={false} />
              <ColorField value={color} onChange={setColor} />
            </div>
          </details>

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
          className="flex flex-col gap-4"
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
            active={active === 'pin'}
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
            active={active === 'confirm'}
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
          {failure ? <ErrorState error={failure} /> : null}
          <div className="flex flex-col gap-2">
            <Button type="submit" variant="primary" loading={create.isPending}>
              {t('profiles.setup.create')}
            </Button>
            <Button variant="quiet" onClick={() => setStep(1)}>
              {t('profiles.setup.back')}
            </Button>
          </div>
          <div className="flex flex-col gap-2">
            <p className="text-small text-text-muted">{t('profiles.setup.pinReset')}</p>
            <code dir="ltr" className="block select-all rounded-control bg-fill p-3 text-caption">
              {RESET_COMMAND}
            </code>
          </div>
        </form>
      )}
    </AuthShell>
  );
}
