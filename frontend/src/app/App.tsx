import { createBrowserRouter, RouterProvider } from 'react-router';
import { useTheme } from '../lib/theme';
import { Providers } from './providers';
import { routes } from './routes';

const router = createBrowserRouter(routes);

export default function App() {
  useTheme(); // applies data-theme (the inline script in index.html already did, before first paint)
  return (
    <Providers>
      <RouterProvider router={router} />
    </Providers>
  );
}
