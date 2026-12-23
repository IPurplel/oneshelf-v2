import { type FormEvent, useState } from 'react';
import { Button } from '../../components/Button';
import { Field } from '../../components/Field';
import { useT } from '../../i18n';
import { errorText } from '../../i18n/errors';
import { useVerifyPassword } from '../profiles/accounts';

/** A device may be shared with the very people being managed: the password opens their controls for a while. */
export function VerifyPassword() {
  const { t } = useT();
  const [password, setPassword] = useState('');
  const [error, setError] = useState<string | null>(null);
  const verify = useVerifyPassword();
  const submit = (event: FormEvent) => {
    event.preventDefault();
    if (verify.isPending) return;
    if (!password) return setError(t('accounts.error.current'));
    const sent = password;
    setPassword('');
    setError(null);
    verify.mutate(sent, {
      onError: (failure) => setError(errorText(failure, t)),
      onSettled: () => verify.reset(),
    });
  };
  return (
    <form onSubmit={submit} noValidate className="flex max-w-90 flex-col gap-4">
      <p className="text-body">{t('accounts.verify.body')}</p>
      <Field
        label={t('accounts.password')}
        value={password}
        onChange={(v) => {
          setPassword(v);
          setError(null);
        }}
        error={error}
        password
        autoComplete="current-password"
        maxLength={128}
      />
      <Button type="submit" variant="primary" className="w-fit" loading={verify.isPending}>
        {t('accounts.verify.submit')}
      </Button>
    </form>
  );
}
