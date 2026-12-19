import { MutationCache, QueryCache, QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { type ReactNode, useEffect, useState } from 'react';
import { ApiError } from '../api/client';
import { useSession } from '../api/session';
import { I18nProvider, initialLanguage, rememberLanguage } from '../i18n';

export function createQueryClient(): QueryClient {
  return new QueryClient({
    queryCache: new QueryCache(),
    mutationCache: new MutationCache(),
    defaultOptions: {
      queries: {
        staleTime: 30_000,
        refetchOnWindowFocus: false,
        // 4xx answers are final; only a dropped connection is worth one more try
        retry: (count, error) => error instanceof ApiError && error.code === 'NETWORK' && count < 1,
      },
    },
  });
}

/** UI language = the active profile's, else the stored one, else the browser's (plan §5.4). */
function Language({ children }: { children: ReactNode }) {
  const session = useSession();
  const profileLanguage = session.data?.profile?.ui_language;
  const [fallback] = useState(initialLanguage);
  useEffect(() => {
    if (profileLanguage) rememberLanguage(profileLanguage);
  }, [profileLanguage]);
  return <I18nProvider language={profileLanguage ?? fallback}>{children}</I18nProvider>;
}

export function Providers({ children }: { children: ReactNode }) {
  const [client] = useState(createQueryClient);
  return (
    <QueryClientProvider client={client}>
      <Language>{children}</Language>
    </QueryClientProvider>
  );
}
