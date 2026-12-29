import { type FormEvent, useState } from 'react';
import { ApiError } from '../../api/client';
import { Button } from '../../components/Button';
import { useT } from '../../i18n';
import { errorText } from '../../i18n/errors';
import { isValidPin } from '../../lib/digits';
import PinPad from '../profiles/PinPad';
import { useUnlockMonitor } from './hooks';

/** The owner's PIN again, whatever the session already proved. It is component state only, cleared on every submit. */
export function UnlockForm() {
  const { t, tn } = useT();
  const [pin, setPin] = useState('');
  const [error, setError] = useState<string | null>(null);
  const unlock = useUnlockMonitor();

  const submit = (event?: FormEvent) => {
    event?.preventDefault();
    if (unlock.isPending) return;
    if (!isValidPin(pin)) {
      setError(t('profiles.pin.length'));
      return;
    }
    const sent = pin;
    setPin('');
    setError(null);
    unlock.mutate(sent, {
      onError: (failure) =>
        setError(
          failure instanceof ApiError && failure.code === 'PIN_INVALID'
            ? tn('profiles.pin.wrong', failure.body?.attempts_left ?? 0)
            : errorText(failure, t),
        ),
      onSettled: () => unlock.reset(), // drops the PIN from the mutation cache
    });
  };

  return (
    <form onSubmit={submit} noValidate className="flex w-full flex-col gap-4">
      <p className="text-balance text-center text-body text-text-muted">{t('monitor.locked')}</p>
      <PinPad
        label={t('monitor.pin')}
        value={pin}
        onChange={(next) => {
          setPin(next);
          if (error) setError(null);
        }}
        onSubmit={submit}
        error={error}
        autoFocus
      />
      <Button type="submit" variant="primary" loading={unlock.isPending}>
        {t('monitor.open')}
      </Button>
    </form>
  );
}
