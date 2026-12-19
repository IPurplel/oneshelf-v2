import { type FormEvent, useId, useState } from 'react';
import { ApiError } from '../../api/client';
import { Button } from '../../components/Button';
import { ErrorState } from '../../components/ErrorState';
import { useT } from '../../i18n';
import { errorText } from '../../i18n/errors';
import { isValidPin, normalizeDigits } from '../../lib/digits';
import { useChangePin } from './hooks';

function Field({
  label,
  value,
  onChange,
  autoComplete,
}: {
  label: string;
  value: string;
  onChange: (v: string) => void;
  autoComplete: string;
}) {
  const id = useId();
  return (
    <div className="flex flex-col gap-1">
      <label htmlFor={id} className="text-small font-medium">
        {label}
      </label>
      <input
        id={id}
        type="password"
        inputMode="numeric"
        autoComplete={autoComplete}
        maxLength={8}
        value={value}
        onChange={(event) => onChange(normalizeDigits(event.target.value).replace(/\D/g, '').slice(0, 8))}
        className="min-h-11 max-w-60 rounded-control border border-border-strong bg-surface-sunk px-3 tabular-nums"
      />
    </div>
  );
}

/** Owner-only: current PIN, new PIN, repeat (E40). The PIN lives only in these fields; they are cleared after submit. */
export function ChangePinSection() {
  const { t } = useT();
  const change = useChangePin();
  const [current, setCurrent] = useState('');
  const [next, setNext] = useState('');
  const [again, setAgain] = useState('');
  const [problem, setProblem] = useState<string | null>(null);
  const [done, setDone] = useState(false);
  const [failure, setFailure] = useState<unknown>(null);

  const submit = (event: FormEvent) => {
    event.preventDefault();
    setDone(false);
    if (!isValidPin(current) || !isValidPin(next)) {
      setProblem(t('profiles.pin.length'));
      return;
    }
    if (next !== again) {
      setProblem(t('settings.pin.mismatch'));
      return;
    }
    setProblem(null);
    const body = { current_pin: normalizeDigits(current), new_pin: normalizeDigits(next) };
    setCurrent('');
    setNext('');
    setAgain('');
    setFailure(null);
    change.mutate(body, {
      onSuccess: () => setDone(true),
      onError: (error) => {
        if (error instanceof ApiError && (error.code === 'PIN_INVALID' || error.code === 'PIN_LOCKED')) {
          setProblem(errorText(error, t));
        } else {
          setFailure(error);
        }
      },
      // the PINs are the mutation's variables: drop them from the mutation cache as soon as the call settles
      onSettled: () => change.reset(),
    });
  };

  return (
    <form onSubmit={submit} noValidate className="flex flex-col gap-4">
      <h3 className="text-lead font-medium">{t('settings.pin.title')}</h3>
      <Field
        label={t('settings.pin.current')}
        value={current}
        onChange={setCurrent}
        autoComplete="current-password"
      />
      <Field label={t('settings.pin.new')} value={next} onChange={setNext} autoComplete="new-password" />
      <Field
        label={t('settings.pin.confirm')}
        value={again}
        onChange={setAgain}
        autoComplete="new-password"
      />
      {problem ? (
        <p role="alert" className="text-small text-danger">
          {problem}
        </p>
      ) : null}
      {failure ? <ErrorState error={failure} /> : null}
      {done ? (
        <p role="status" className="text-small text-success">
          {t('settings.pin.done')}
        </p>
      ) : null}
      <Button type="submit" variant="secondary" loading={change.isPending} className="w-fit">
        {t('settings.pin.submit')}
      </Button>
    </form>
  );
}
