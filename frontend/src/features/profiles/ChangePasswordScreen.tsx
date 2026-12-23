import { useQuery } from '@tanstack/react-query';
import { api } from '../../api/client';
import { keys } from '../../api/keys';
import type { Person } from '../../api/types';
import { ErrorState } from '../../components/ErrorState';
import { Skeleton } from '../../components/Skeleton';
import { useT } from '../../i18n';
import { OwnAccountForm } from './OwnAccountForm';

/** After the first sign-in of someone who adds their own family: a password nobody else knows (ARCHITECTURE §4.6).
 * Saving re-reads the session, which lets RequireProfile show the app. */
export function ChangePasswordScreen() {
  const { t } = useT();
  const account = useQuery({
    queryKey: keys.myAccount,
    queryFn: ({ signal }) => api.get<Person>('/api/me/account', { signal }),
  });
  return (
    <main
      id="main"
      className="mx-auto flex min-h-dvh w-full max-w-105 flex-col justify-center gap-6 px-4 py-7"
    >
      <header className="flex flex-col gap-1">
        <h1 className="text-title-2 font-semibold">{t('accounts.change.title')}</h1>
        <p className="text-body text-text-muted">{t('accounts.change.body')}</p>
      </header>
      {account.isPending ? (
        <Skeleton className="h-40 w-full" />
      ) : account.isError ? (
        <ErrorState error={account.error} onRetry={() => account.refetch()} />
      ) : (
        <OwnAccountForm
          username={account.data.username}
          mustChange
          submitLabel={t('accounts.save')}
          onDone={() => {}}
        />
      )}
    </main>
  );
}
