import { type FormEvent, useState } from 'react';
import type { SessionState } from '../../api/types';
import { Button } from '../../components/Button';
import { Field } from '../../components/Field';
import { useT } from '../../i18n';
import { errorText } from '../../i18n/errors';
import { useSignIn } from './accounts';

const RESET_COMMAND = 'python -m oneshelf.cli reset-owner-password';

/** Username and password (DESIGN §7 Sign-in). The password is component state only and is cleared on every submit. */
export function SignInForm({
  onSignedIn,
  onBack,
  onSignUp,
}: {
  onSignedIn: (state: SessionState) => void;
  onBack?: (() => void) | undefined;
  /** absent while the owner keeps sign-up closed */
  onSignUp?: (() => void) | undefined;
}) {
  const { t } = useT();
  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [error, setError] = useState<string | null>(null);
  const signIn = useSignIn(onSignedIn);

  const submit = (event: FormEvent) => {
    event.preventDefault();
    if (signIn.isPending) return;
    if (!username.trim() || !password) {
      setError(t('errors.SIGN_IN_FAILED'));
      return;
    }
    const body = { username: username.trim(), password };
    setPassword('');
    setError(null);
    // the password is a variable of the mutation: reset drops it from the mutation cache once the call settles
    signIn.mutate(body, {
      onError: (failure) => setError(errorText(failure, t)),
      onSettled: () => signIn.reset(),
    });
  };

  return (
    <form onSubmit={submit} noValidate className="flex w-full flex-col gap-4 lg:max-w-90">
      <Field
        label={t('accounts.username')}
        value={username}
        onChange={(v) => {
          setUsername(v);
          setError(null);
        }}
        name="username"
        autoComplete="username"
        plain
        maxLength={80}
        autoFocus
      />
      <Field
        label={t('accounts.password')}
        value={password}
        onChange={(v) => {
          setPassword(v);
          setError(null);
        }}
        name="password"
        password
        autoComplete="current-password"
        maxLength={128}
      />
      {error ? (
        <p role="alert" className="text-small text-danger">
          {error}
        </p>
      ) : null}
      <Button type="submit" variant="primary" loading={signIn.isPending}>
        {t('accounts.signIn.submit')}
      </Button>
      {onSignUp ? (
        <Button variant="secondary" onClick={onSignUp}>
          {t('accounts.signUp.open')}
        </Button>
      ) : null}
      {onBack ? (
        <Button variant="quiet" onClick={onBack}>
          {t('accounts.signIn.back')}
        </Button>
      ) : null}
      <details className="text-small">
        <summary className="min-h-11 cursor-pointer py-2 text-text-muted">
          {t('accounts.signIn.forgot')}
        </summary>
        <p className="mb-3">{t('accounts.signIn.forgotBody')}</p>
        <p className="mb-2 text-text-muted">{t('accounts.signIn.forgotOwner')}</p>
        <code dir="ltr" className="block select-all rounded-control bg-surface-sunk p-3 text-small">
          {RESET_COMMAND}
        </code>
      </details>
    </form>
  );
}
