import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { createMemoryRouter, RouterProvider } from 'react-router';
import { member, mockApi, sessionFor } from '../test';
import { Providers } from './providers';
import { RouteError } from './RouteFallback';
import { routes } from './routes';

beforeEach(() => {
  sessionStorage.clear();
  vi.spyOn(console, 'error').mockImplementation(() => {});
});
afterEach(() => vi.restoreAllMocks());

const session = [
  { method: 'GET' as const, path: '/api/session', body: sessionFor(member) },
  { method: 'GET' as const, path: '/api/follows/summary', body: { unread: 0, works: [] } },
];
const crash = (message: string, reload: () => void) => {
  mockApi(session);
  const router = createMemoryRouter([
    {
      path: '/',
      errorElement: <RouteError reload={reload} />,
      lazy: () => Promise.reject(new TypeError(message)),
    },
  ]);
  render(
    <Providers>
      <RouterProvider router={router} />
    </Providers>,
  );
};

it('an unknown address says so inside the app, with a way home', async () => {
  mockApi(session);
  render(
    <Providers>
      <RouterProvider router={createMemoryRouter(routes, { initialEntries: ['/nowhere'] })} />
    </Providers>,
  );
  expect(await screen.findByText(/This page does not exist|هذه الصفحة غير موجودة/)).toBeInTheDocument();
  expect(screen.queryByText(/Unexpected Application Error/)).toBeNull();
});

it('a screen whose code is gone after an update reloads by itself, once', async () => {
  const reload = vi.fn();
  crash('Failed to fetch dynamically imported module: /assets/x.js', reload);
  await vi.waitFor(() => expect(reload).toHaveBeenCalledTimes(1));
  crash('Failed to fetch dynamically imported module: /assets/x.js', reload);
  await new Promise((r) => setTimeout(r, 30));
  expect(reload).toHaveBeenCalledTimes(1);
});

it('any other crash shows the reload button and no technical text', async () => {
  const reload = vi.fn();
  crash('secret internals', reload);
  const button = await screen.findByRole('button', { name: /Reload|أعد تحميل/ });
  expect(reload).not.toHaveBeenCalled();
  expect(screen.queryByText(/secret internals/)).toBeNull();
  await userEvent.click(button);
  expect(reload).toHaveBeenCalledTimes(1);
});
