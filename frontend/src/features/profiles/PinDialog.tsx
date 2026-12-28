import { Lock } from 'lucide-react';
import { useEffect, useRef, useState } from 'react';
import { ApiError } from '../../api/client';
import type { Profile, SessionState } from '../../api/types';
import { Button } from '../../components/Button';
import { Sheet } from '../../components/Sheet';
import { useT } from '../../i18n';
import { errorText } from '../../i18n/errors';
import { isValidPin } from '../../lib/digits';
import PinPad from './PinPad';
import { useSelectProfile } from './useSelectProfile';

interface PinDialogProps {
  profile: Profile | null;
  onClose: () => void;
  onUnlocked: (state: SessionState) => void;
}

const RESET_COMMAND = 'python -m oneshelf.cli reset-owner-pin';

/** The PIN sheet (phone) / dialog (desktop). The PIN is component state only: cleared after every submit
 * and on unmount, never in a URL, a cache, storage or a log (plan P4, ARCHITECTURE §4.4). */
export function PinDialog({ profile, onClose, onUnlocked }: PinDialogProps) {
  const { t, tn, formatNumber } = useT();
  const [pin, setPin] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [lockedUntil, setLockedUntil] = useState<number | null>(null);
  const [now, setNow] = useState(() => Date.now());
  const select = useSelectProfile(onUnlocked);
  const forgotRef = useRef<HTMLDetailsElement>(null);

  // A different profile, or a re-opened dialog, starts empty.
  // biome-ignore lint/correctness/useExhaustiveDependencies: reset keyed on the profile only
  useEffect(() => {
    setPin('');
    setError(null);
    setLockedUntil(null);
  }, [profile?.id]);
  useEffect(() => () => setPin(''), []);

  const remaining = lockedUntil === null ? 0 : Math.max(0, Math.ceil((lockedUntil - now) / 1000));
  const locked = lockedUntil !== null && remaining > 0;
  useEffect(() => {
    if (lockedUntil === null) return;
    const id = setInterval(() => {
      setNow(Date.now());
    }, 1000);
    return () => clearInterval(id);
  }, [lockedUntil]);
  useEffect(() => {
    if (lockedUntil !== null && remaining === 0) {
      setLockedUntil(null);
      setError(null);
    }
  }, [lockedUntil, remaining]);

  const clock = `${formatNumber(Math.floor(remaining / 60))}:${String(remaining % 60).padStart(2, '0')}`;
  const lockedText = t('profiles.pin.locked', { time: clock });

  const submit = () => {
    if (!profile || locked || select.isPending) return;
    if (!isValidPin(pin)) {
      setError(t('profiles.pin.length'));
      return;
    }
    const sent = pin;
    setPin('');
    setError(null);
    select.mutate(
      { profileId: profile.id, pin: sent },
      {
        onError: (failure) => {
          if (failure instanceof ApiError && failure.code === 'PIN_INVALID') {
            const left = failure.body?.attempts_left ?? 0;
            setError(tn('profiles.pin.wrong', left));
          } else if (failure instanceof ApiError && failure.code === 'PIN_LOCKED') {
            setNow(Date.now());
            setLockedUntil(Date.now() + (failure.body?.retry_after ?? 60) * 1000);
          } else {
            setError(errorText(failure, t));
          }
        },
      },
    );
  };

  return (
    <Sheet
      open={profile !== null}
      onClose={onClose}
      title={profile ? t('profiles.pin.title', { name: profile.name }) : ''}
    >
      <PinPad
        label={t('profiles.pin.field')}
        value={pin}
        onChange={(next) => {
          setPin(next);
          if (error) setError(null);
        }}
        onSubmit={submit}
        disabled={locked}
        error={locked ? null : error}
        autoFocus
        note={
          // always there, so the countdown is announced when it appears
          <div aria-live="polite" className={locked ? 'text-body text-danger' : 'sr-only'}>
            {locked ? (
              <p className="flex items-start gap-2">
                <Lock aria-hidden="true" size={20} strokeWidth={1.75} className="mt-0.5 shrink-0" />
                <span className="tabular-nums">{lockedText}</span>
              </p>
            ) : null}
          </div>
        }
      />
      <Button variant="primary" onClick={submit} loading={select.isPending} disabled={locked}>
        {t('profiles.pin.submit')}
      </Button>
      <details ref={forgotRef} className="text-small">
        <summary className="min-h-11 cursor-pointer py-2 text-text-muted">{t('profiles.pin.forgot')}</summary>
        <p className="mb-2 text-text-muted">{t('profiles.pin.forgotBody')}</p>
        <code dir="ltr" className="block select-all rounded-control bg-fill p-3 text-caption">
          {RESET_COMMAND}
        </code>
      </details>
      <Button variant="quiet" onClick={onClose}>
        {t('profiles.pin.switch')}
      </Button>
    </Sheet>
  );
}

export default PinDialog;
