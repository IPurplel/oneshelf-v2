import { type FormEvent, useState } from 'react';
import { ApiError } from '../../api/client';
import type { OwnAccountUpdate } from '../../api/types';
import { Button } from '../../components/Button';
import { Field } from '../../components/Field';
import { useT } from '../../i18n';
import { errorText } from '../../i18n/errors';
import { passwordProblem, usernameProblem, useUpdateOwnAccount } from './accounts';

interface Props {
  /** null: no username yet, so a username and a first password are both needed */
  username: string | null;
  /** the current password must be replaced, not only confirmed */
  mustChange?: boolean;
  submitLabel: string;
  onDone: () => void;
  onCancel?: () => void;
}

/** One's own username and password. Passwords are component state only and are cleared on every submit. */
export function OwnAccountForm({ username, mustChange = false, submitLabel, onDone, onCancel }: Props) {
  const { t } = useT();
  const first = username === null;
  const [name, setName] = useState(username ?? '');
  const [current, setCurrent] = useState('');
  const [next, setNext] = useState('');
  const [again, setAgain] = useState('');
  const [problem, setProblem] = useState<{
    field: 'name' | 'current' | 'next' | 'again' | 'form';
    text: string;
  }>();
  const update = useUpdateOwnAccount();
  const at = (field: string) => (problem?.field === field ? problem.text : null);
  const edit = (set: (v: string) => void) => (v: string) => {
    set(v);
    setProblem(undefined);
  };

  const submit = (event: FormEvent) => {
    event.preventDefault();
    if (update.isPending) return;
    const badName = usernameProblem(name);
    if (badName) return setProblem({ field: 'name', text: t(badName) });
    if (!first && !current) return setProblem({ field: 'current', text: t('accounts.error.current') });
    const setsPassword = first || mustChange || next !== '';
    if (setsPassword) {
      const bad = passwordProblem(next);
      if (bad) return setProblem({ field: 'next', text: t(bad) });
      if (next !== again) return setProblem({ field: 'again', text: t('accounts.error.mismatch') });
    }
    const body: OwnAccountUpdate = {};
    if (name.trim() !== username) body.username = name.trim();
    if (!first) body.current_password = current;
    if (setsPassword) body.new_password = next;
    setCurrent('');
    setNext('');
    setAgain('');
    setProblem(undefined);
    update.mutate(body, {
      onSuccess: onDone,
      onError: (failure) => {
        const code = failure instanceof ApiError ? failure.code : null;
        const field = code === 'USERNAME_TAKEN' ? 'name' : code === 'PASSWORD_INVALID' ? 'current' : 'form';
        setProblem({ field, text: errorText(failure, t) });
      },
      onSettled: () => update.reset(),
    });
  };

  return (
    <form onSubmit={submit} noValidate className="flex flex-col gap-4">
      <Field
        label={t('accounts.username')}
        value={name}
        onChange={edit(setName)}
        error={at('name')}
        hint={t('accounts.usernameHint')}
        name="username"
        autoComplete="username"
        plain
        maxLength={30}
      />
      {first ? null : (
        <Field
          label={t('accounts.current')}
          value={current}
          onChange={edit(setCurrent)}
          error={at('current')}
          password
          autoComplete="current-password"
          maxLength={128}
        />
      )}
      <Field
        label={t(first ? 'accounts.password' : mustChange ? 'accounts.new' : 'accounts.newOptional')}
        value={next}
        onChange={edit(setNext)}
        error={at('next')}
        hint={t('accounts.passwordHint')}
        password
        autoComplete="new-password"
        maxLength={128}
      />
      {first || mustChange || next ? (
        <Field
          label={t('accounts.repeat')}
          value={again}
          onChange={edit(setAgain)}
          error={at('again')}
          password
          autoComplete="new-password"
          maxLength={128}
        />
      ) : null}
      {first ? null : <p className="text-small text-text-muted">{t('accounts.own.signOutNote')}</p>}
      {at('form') ? (
        <p role="alert" className="text-small text-danger">
          {at('form')}
        </p>
      ) : null}
      {/* with nothing to cancel it is the screen's one action: full width, as on the other sign-in screens */}
      <div className={onCancel ? 'flex justify-end gap-2' : 'flex flex-col'}>
        {onCancel ? (
          <Button variant="quiet" onClick={onCancel}>
            {t('common.cancel')}
          </Button>
        ) : null}
        <Button type="submit" variant="primary" loading={update.isPending}>
          {submitLabel}
        </Button>
      </div>
    </form>
  );
}
