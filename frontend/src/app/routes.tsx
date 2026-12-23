import type { ComponentType } from 'react';
import type { RouteObject } from 'react-router';
import { RequireProfile } from './RequireProfile';
import { NotFoundScreen, RouteError } from './RouteFallback';
import Shell from './Shell';

type Loader = () => Promise<{ default: ComponentType }>;
const page = (load: Loader) => async () => ({ Component: (await load()).default });
/** A route outside the shell that still needs a profile (the reader). */
const guarded = (load: Loader) => async () => {
  const Screen = (await load()).default;
  return {
    element: (
      <RequireProfile>
        <Screen />
      </RequireProfile>
    ),
  };
};

/** The screens one tap away. Fetched once the first screen is up and the browser is idle, so that opening them never
 * waits for code. */
export function preloadScreens(): void {
  const load = () => {
    for (const screen of [
      () => import('../features/home/HomeScreen'),
      () => import('../features/search/SearchScreen'),
      () => import('../features/work/WorkScreen'),
      () => import('../features/reader/ReaderRoute'),
      () => import('../features/shelf/ShelfScreen'),
      () => import('../features/discover/DiscoverScreen'),
    ])
      screen().catch(() => {}); // offline: the route asks again when it is opened
  };
  if ('requestIdleCallback' in window) requestIdleCallback(load, { timeout: 3000 });
  else setTimeout(load, 1000); // Safari
}

const screens: RouteObject[] = [
  { path: '/setup', lazy: page(() => import('../features/profiles/SetupScreen')) },
  { path: '/profiles', lazy: page(() => import('../features/profiles/ProfilePickerScreen')) },
  {
    element: (
      <RequireProfile>
        <Shell />
      </RequireProfile>
    ),
    children: [
      { index: true, lazy: page(() => import('../features/home/HomeScreen')) },
      { path: 'search', lazy: page(() => import('../features/search/SearchScreen')) },
      { path: 'discover', lazy: page(() => import('../features/discover/DiscoverScreen')) },
      { path: 'shelf', lazy: page(() => import('../features/shelf/ShelfScreen')) },
      { path: 'downloads', lazy: page(() => import('../features/downloads/DownloadsScreen')) },
      { path: 'works/:workId', lazy: page(() => import('../features/work/WorkScreen')) },
      // phase 5 (Organise): under /shelf and the work page, so the shell's four destinations stay as they are
      { path: 'shelf/collections', lazy: page(() => import('../features/collections/CollectionsScreen')) },
      {
        path: 'shelf/collections/:collectionId',
        lazy: page(() => import('../features/collections/CollectionScreen')),
      },
      { path: 'shelf/smart/:shelfId', lazy: page(() => import('../features/smart/SmartShelfScreen')) },
      { path: 'shelf/history', lazy: page(() => import('../features/history/HistoryScreen')) },
      {
        path: 'works/:workId/annotations',
        lazy: page(() => import('../features/annotations/WorkAnnotationsScreen')),
      },
      { path: 'works/:workId/note', lazy: page(() => import('../features/organise/NoteScreen')) },
      { path: 'settings', lazy: page(() => import('../features/settings/SettingsScreen')) },
      { path: 'settings/:section', lazy: page(() => import('../features/settings/SettingsScreen')) },
      // the owner's monitor (ARCHITECTURE §4.7): its own page, not a settings section; anyone else gets NotFound
      { path: 'monitor', lazy: page(() => import('../features/monitor/MonitorScreen')) },
      { path: 'updates', lazy: page(() => import('../features/updates/UpdatesScreen')) },
      { path: 'following', lazy: page(() => import('../features/following/FollowingScreen')) },
      { path: '*', element: <NotFoundScreen /> },
    ],
  },
  { path: '/read/:unitId', lazy: guarded(() => import('../features/reader/ReaderRoute')) },
  // Dev builds only: Vite replaces import.meta.env.DEV with false, so production drops the route and its chunk.
  ...(import.meta.env.DEV ? [{ path: '/dev/design', lazy: page(() => import('./dev/DesignPage')) }] : []),
];

export const routes: RouteObject[] = [{ errorElement: <RouteError />, children: screens }];
