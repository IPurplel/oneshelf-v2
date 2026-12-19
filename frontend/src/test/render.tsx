import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { type RenderResult, render } from '@testing-library/react';
import type { ReactElement } from 'react';
import { createMemoryRouter, type RouteObject, RouterProvider } from 'react-router';
import { keys } from '../api/keys';
import type { SessionState, UiLanguage } from '../api/types';
import { I18nProvider } from '../i18n';

export interface RenderOptions {
  route?: string;
  /** route pattern the UI is mounted at (default '*') */
  path?: string;
  language?: UiLanguage;
  /** pre-seeded session query data */
  session?: SessionState;
  /** extra sibling routes, e.g. to observe redirects */
  routes?: RouteObject[];
}

export function renderWithProviders(ui: ReactElement, options: RenderOptions = {}) {
  const { route = '/', path = '*', language = 'en', session, routes = [] } = options;
  const queryClient = new QueryClient({
    defaultOptions: {
      queries: { retry: false, gcTime: Number.POSITIVE_INFINITY },
      mutations: { retry: false },
    },
  });
  if (session) queryClient.setQueryData(keys.session, session);
  const router = createMemoryRouter([{ path, element: ui }, ...routes], { initialEntries: [route] });
  const result: RenderResult = render(
    <QueryClientProvider client={queryClient}>
      <I18nProvider language={language}>
        <RouterProvider router={router} />
      </I18nProvider>
    </QueryClientProvider>,
  );
  return { ...result, queryClient, router };
}
