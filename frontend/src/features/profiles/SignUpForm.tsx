import { type FormEvent, useState } from 'react';
import { ApiError } from '../../api/client';
import type { SessionState, SignUp } from '../../api/types';
import { Button } from '../../components/Button';
import { Field } from '../../components/Field';
import { useT } from '../../i18n';
import { errorText } from '../../i18n/errors';
import { passwordProblem, usernameProblem, useSignUp } from './accounts';

type Problem = { field: 'name' | 'username' | 'password' | 'again' | 'form'; text: string };

/** Someone makes their own account (DESIGN §7 Sign-in): four fields and in. Picture and colour are chosen for them
 * and can be changed in Settings. Passwords are component state only and are cleared on every submit. */
export function SignUpForm({
  onSignedIn,
  onBack,
}: {
  onSignedIn: (state: SessionState) => void;
  onBack: () => void;
}) {
  const { t, lang } = useT();
  const [name, setName] = useState('');
  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [again, setAgain] = useState('');
  const [problem, setProblem] = useState<Problem>();
  const signUp = useSignUp(onSignedIn);
  const at = (field: Problem['field']) => (problem?.field === field ? problem.text : null);
  const edit = (set: (v: string) => void) => (v: string) => {
    set(v);
    setProblem(undefined);
  };

  const submit = (event: FormEvent) => {
    event.preventDefault();
    if (signUp.isPending) return;
    if (!name.trim()) return setProblem({ field: 'name', text: t('accounts.error.name') });
    const badName = usernameProblem(username);
    if (badName) return setProblem({ field: 'username', text: t(badName) });
    const badPassword = passwordProblem(password);
    if (badPassword) return setProblem({ field: 'password', text: t(badPassword) });
    if (password !== again) return setProblem({ field: 'again', text: t('accounts.error.mismatch') });
    const body: SignUp = { name: name.trim(), username: username.trim(), password, ui_language: lang };
    setProblem(undefined);
    signUp.mutate(body, {
      onError: (failure) => {
        // a taken username is the likely slip: the password they just typed twice stays for the next try
        const taken = failure instanceof ApiError && failure.code === 'USERNAME_TAKEN';
        if (!taken) {
          setPassword('');
          setAgain('');
        }
        setProblem({ field: taken ? 'username' : 'form', text: errorText(failure, t) });
      },
      onSettled: () => signUp.reset(),
    });
  };

  return (
    <form onSubmit={submit} noValidate className="flex w-full flex-col gap-4 lg:max-w-90">
      <Field
        label={t('accounts.signUp.name')}
        value={name}
        onChange={edit(setName)}
        error={at('name')}
        autoComplete="nickname"
        maxLength={40}
        autoFocus
      />
      <Field
        label={t('accounts.username')}
        value={username}
        onChange={edit(setUsername)}
        error={at('username')}
        hint={t('accounts.usernameHint')}
        name="username"
        autoComplete="username"
        plain
        maxLength={30}
      />
      <Field
        label={t('accounts.password')}
        value={password}
        onChange={edit(setPassword)}
        error={at('password')}
        hint={t('accounts.passwordHint')}
        password
        autoComplete="new-password"
        maxLength={128}
      />
      <Field
        label={t('accounts.repeat')}
        value={again}
        onChange={edit(setAgain)}
        error={at('again')}
        password
        autoComplete="new-password"
        maxLength={128}
      />
      <p className="text-small text-text-muted">{t('accounts.signUp.noEmail')}</p>
      {at('form') ? (
        <p role="alert" className="text-small text-danger">
          {at('form')}
        </p>
      ) : null}
      <Button type="submit" variant="primary" loading={signUp.isPending}>
        {t('accounts.signUp.submit')}
      </Button>
      <Button variant="quiet" onClick={onBack}>
        {t('accounts.signUp.back')}
      </Button>
    </form>
  );
}
