import { type FormEvent, useState } from 'react';
import { ApiError } from '../../api/client';
import type { Person, PersonAccountUpdate } from '../../api/types';
import { Button } from '../../components/Button';
import { Field } from '../../components/Field';
import { useT } from '../../i18n';
import { errorText } from '../../i18n/errors';
import { passwordProblem, usernameProblem } from '../profiles/accounts';
import { useUpdatePersonAccount } from './hooks';
import { Switch } from './Switch';

/** How someone the current profile added signs in: a new username or password, and (owner) adding their own family. */
export function PersonAccountForm({
  person,
  asOwner,
  onDone,
}: {
  person: Person;
  asOwner: boolean;
  onDone: () => void;
}) {
  const { t } = useT();
  const [username, setUsername] = useState(person.username ?? '');
  const [password, setPassword] = useState('');
  const [canAdd, setCanAdd] = useState(person.can_add_people === true);
  const [problem, setProblem] = useState<{ field: 'username' | 'password' | 'form'; text: string }>();
  const update = useUpdatePersonAccount();
  const at = (field: string) => (problem?.field === field ? problem.text : null);

  const submit = (event: FormEvent) => {
    event.preventDefault();
    if (update.isPending) return;
    const badName = usernameProblem(username);
    if (badName) return setProblem({ field: 'username', text: t(badName) });
    const badPassword = !person.has_password || password ? passwordProblem(password) : null;
    if (badPassword) return setProblem({ field: 'password', text: t(badPassword) });
    const body: PersonAccountUpdate = {};
    if (username.trim() !== person.username) body.username = username.trim();
    if (password) body.password = password;
    if (asOwner && canAdd !== (person.can_add_people === true)) body.can_add_people = canAdd;
    setPassword('');
    setProblem(undefined);
    if (Object.keys(body).length === 0) return onDone();
    update.mutate(
      { id: person.id, body },
      {
        onSuccess: onDone,
        onError: (failure) => {
          const taken = failure instanceof ApiError && failure.code === 'USERNAME_TAKEN';
          setProblem({ field: taken ? 'username' : 'form', text: errorText(failure, t) });
        },
        onSettled: () => update.reset(),
      },
    );
  };

  return (
    <form onSubmit={submit} noValidate className="flex flex-col gap-4">
      <Field
        label={t('accounts.username')}
        value={username}
        onChange={(v) => {
          setUsername(v);
          setProblem(undefined);
        }}
        error={at('username')}
        hint={t('accounts.usernameHint')}
        autoComplete="off"
        plain
        maxLength={30}
      />
      <Field
        label={t(person.has_password ? 'accounts.newOptional' : 'accounts.people.firstPassword')}
        value={password}
        onChange={(v) => {
          setPassword(v);
          setProblem(undefined);
        }}
        error={at('password')}
        hint={t(person.has_password ? 'accounts.people.resetNote' : 'accounts.people.firstPasswordHint')}
        password
        autoComplete="new-password"
        maxLength={128}
      />
      {asOwner ? (
        <Switch
          label={t('accounts.people.canAdd')}
          description={t('accounts.people.canAddHint')}
          checked={canAdd}
          onChange={setCanAdd}
        />
      ) : null}
      {at('form') ? (
        <p role="alert" className="text-small text-danger">
          {at('form')}
        </p>
      ) : null}
      <div className="flex justify-end gap-2">
        <Button variant="quiet" onClick={onDone}>
          {t('common.cancel')}
        </Button>
        <Button type="submit" variant="primary" loading={update.isPending}>
          {t('accounts.save')}
        </Button>
      </div>
    </form>
  );
}
