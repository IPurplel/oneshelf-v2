import { Check } from 'lucide-react';
import { type FormEvent, useEffect, useId, useState } from 'react';
import { ApiError } from '../../api/client';
import { Button } from '../../components/Button';
import { Dialog } from '../../components/Dialog';
import { ErrorState } from '../../components/ErrorState';
import { useT } from '../../i18n';
import { errorText } from '../../i18n/errors';
import { isValidPin, normalizeDigits } from '../../lib/digits';
import { useChangePin } from './hooks';
import { SettingRow } from './SettingRow';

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

const SUCCESS_MS = 5000;

type PinBody = { current_pin: string; new_pin: string };

/**
 * The three PIN fields (E40). The PIN lives only in these fields; the form is mounted only while the dialog is open,
 * so closing it (or a success) drops them.
 */
function PinForm({
  pending,
  problem: serverProblem,
  failure,
  onSubmit,
  onCancel,
}: {
  pending: boolean;
  problem: string | null;
  failure: unknown;
  onSubmit: (body: PinBody) => void;
  onCancel: () => void;
}) {
  const { t } = useT();
  const [current, setCurrent] = useState('');
  const [next, setNext] = useState('');
  const [again, setAgain] = useState('');
  const [problem, setProblem] = useState<string | null>(null);

  const submit = (event: FormEvent) => {
    event.preventDefault();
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
    onSubmit(body);
  };

  const shown = problem ?? serverProblem;
  return (
    <form onSubmit={submit} noValidate className="flex flex-col gap-4">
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
      {shown ? (
        <p role="alert" className="text-small text-danger">
          {shown}
        </p>
      ) : null}
      {failure ? <ErrorState error={failure} /> : null}
      <div className="flex justify-end gap-2">
        <Button variant="quiet" onClick={onCancel}>
          {t('common.cancel')}
        </Button>
        <Button type="submit" variant="primary" loading={pending}>
          {t('settings.pin.submit')}
        </Button>
      </div>
    </form>
  );
}

/** Owner-only: a row "Owner PIN" with a Change button; the three fields live in a Dialog (E40). */
export function ChangePinSection() {
  const { t } = useT();
  const change = useChangePin();
  const [open, setOpen] = useState(false);
  const [done, setDone] = useState(false);
  const [serverProblem, setServerProblem] = useState<string | null>(null);
  const [failure, setFailure] = useState<unknown>(null);

  useEffect(() => {
    if (!done) return;
    const timer = setTimeout(() => setDone(false), SUCCESS_MS);
    return () => clearTimeout(timer);
  }, [done]);

  const close = () => {
    setOpen(false);
    setServerProblem(null);
    setFailure(null);
  };

  const submit = (body: PinBody) => {
    setDone(false);
    setServerProblem(null);
    setFailure(null);
    change.mutate(body, {
      onSuccess: () => {
        close();
        setDone(true);
      },
      onError: (error) => {
        if (error instanceof ApiError && (error.code === 'PIN_INVALID' || error.code === 'PIN_LOCKED')) {
          setServerProblem(errorText(error, t));
        } else {
          setFailure(error);
        }
      },
      // the PINs are the mutation's variables: drop them from the mutation cache as soon as the call settles
      onSettled: () => change.reset(),
    });
  };

  return (
    <>
      <SettingRow label={t('settingsHousehold.pin.row')}>
        <div className="flex flex-wrap items-center gap-3">
          <span aria-live="polite" className="flex items-center gap-1 text-small text-success">
            {done ? (
              <>
                <Check aria-hidden="true" size={20} strokeWidth={1.75} />
                {t('settingsHousehold.pin.changed')}
              </>
            ) : null}
          </span>
          <Button variant="secondary" onClick={() => setOpen(true)}>
            {t('settingsHousehold.pin.change')}
          </Button>
        </div>
      </SettingRow>
      <Dialog open={open} onClose={close} title={t('settings.pin.title')}>
        {open ? (
          <PinForm
            pending={change.isPending}
            problem={serverProblem}
            failure={failure}
            onSubmit={submit}
            onCancel={close}
          />
        ) : null}
      </Dialog>
    </>
  );
}
