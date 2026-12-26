import { useQuery } from '@tanstack/react-query';
import { api } from '../../api/client';
import { keys } from '../../api/keys';
import type { Person } from '../../api/types';
import { ErrorState } from '../../components/ErrorState';
import { Skeleton } from '../../components/Skeleton';
import { useT } from '../../i18n';
import { AuthShell } from './AuthShell';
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
    <AuthShell title={t('accounts.change.title')} note={t('accounts.change.body')}>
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
    </AuthShell>
  );
}
