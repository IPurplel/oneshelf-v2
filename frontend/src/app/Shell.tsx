import { useQueryClient } from '@tanstack/react-query';
import { Bell, Compass, House, Library, Search, Settings } from 'lucide-react';
import { useEffect, useRef, useState } from 'react';
import { NavLink, Outlet, useLocation, useNavigate } from 'react-router';
import { api } from '../api/client';
import { useSession } from '../api/session';
import { Avatar } from '../components/Avatar';
import { Badge } from '../components/Badge';
import { useFollowSummary } from '../features/follows/useFollowSummary';
import { type StringKey, useT } from '../i18n';
import { cx } from '../lib/cx';
import LiveEvents from './LiveEvents';
import { ToastProvider } from './toast';
import { useScrollDirection } from './useScrollDirection';

const DESTINATIONS = [
  { to: '/', key: 'shell.nav.home', icon: House, end: true },
  { to: '/search', key: 'shell.nav.search', icon: Search, end: false },
  { to: '/discover', key: 'shell.nav.discover', icon: Compass, end: false },
  { to: '/shelf', key: 'shell.nav.shelf', icon: Library, end: false },
  { to: '/updates', key: 'shell.nav.updates', icon: Bell, end: false },
  { to: '/settings', key: 'shell.nav.settings', icon: Settings, end: false },
] as const;

const NAV_STYLE = { viewTransitionName: 'os-nav' } as const;

/** With View Transitions the root cross-fade is the one entrance (life.css); the fade is only the fallback. */
function supportsViewTransitions(): boolean {
  return typeof document !== 'undefined' && 'startViewTransition' in document;
}

/** Index of the destination the path belongs to, or -1 (e.g. a route outside the five). */
function activeIndex(pathname: string): number {
  return DESTINATIONS.findIndex(({ to, end }) =>
    end ? pathname === to : pathname === to || pathname.startsWith(`${to}/`),
  );
}

/** Key of the page wrapper: the first path segment only ('' + 'settings'), so /settings/a -> /settings/b keeps the tree mounted. */
function pageKey(pathname: string): string {
  return pathname.split('/').slice(0, 2).join('/');
}

/** «/» goes to the search field from any screen, on a Latin or an Arabic keyboard layout. */
function useSearchShortcut() {
  const navigate = useNavigate();
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (event.defaultPrevented || event.ctrlKey || event.metaKey || event.altKey || event.shiftKey) return;
      if (event.key !== '/' && event.code !== 'Slash') return;
      const target = event.target instanceof HTMLElement ? event.target : null;
      if (target?.isContentEditable || target?.closest('input, select, textarea')) return;
      if (document.querySelector('dialog[open]')) return;
      event.preventDefault();
      const field = document.querySelector<HTMLInputElement>('[data-search-field]');
      if (field) {
        field.focus();
        field.select();
      } else navigate('/search');
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [navigate]);
}

/** DESIGN §7, §7.1: bottom bar below 640 px, an 80 px rail from 640, a 232 px sidebar from 1024 px. Six destinations, always labelled; Updates carries the unread count. */
export default function Shell() {
  const { t, tn, dir } = useT();
  useSearchShortcut();
  const { pathname } = useLocation();
  const active = activeIndex(pathname);
  const sign = dir === 'rtl' ? '-' : '';
  const profile = useSession().data?.profile ?? null;
  const scrolling = useScrollDirection();
  const [focusIn, setFocusIn] = useState(false);
  const barHidden = scrolling === 'down' && !focusIn;
  const unread = useFollowSummary().data?.unread ?? 0;
  const label = (to: string, key: StringKey) =>
    to === '/updates' && unread > 0
      ? `${t(key)}${t('shell.nav.updates.sep')} ${tn('shell.nav.updates.count', unread)}`
      : undefined;
  return (
    <ToastProvider>
      <LiveEvents />
      <a
        href="#main"
        className="sr-only focus:not-sr-only focus:fixed focus:start-2 focus:top-2 focus:z-(--layer-toast) focus:rounded-control focus:bg-surface focus:px-4 focus:py-3"
      >
        {t('common.skipToContent')}
      </a>
      <div className="sm:grid sm:min-h-dvh sm:grid-cols-[80px_1fr] lg:grid-cols-[232px_1fr]">
        <aside
          style={NAV_STYLE}
          className="hidden border-e border-border bg-bg lg:sticky lg:top-0 lg:flex lg:h-dvh lg:flex-col lg:gap-6 lg:p-4"
        >
          <p className="px-3 pt-2 text-title-3 font-semibold">{t('shell.brand')}</p>
          <nav aria-label={t('shell.nav.side')} className="relative flex flex-col gap-1">
            <span
              aria-hidden="true"
              data-nav-indicator="side"
              style={{ transform: `translateY(calc(${active} * 3rem))`, opacity: active < 0 ? 0 : 1 }}
              className="pointer-events-none absolute start-0 top-0 h-11 w-0.5 bg-accent transition-transform duration-(--dur-moderate) ease-expressive"
            />
            {DESTINATIONS.map(({ to, key, icon: Icon, end }) => (
              <NavLink
                key={to}
                to={to}
                end={end}
                viewTransition
                aria-label={label(to, key)}
                className={({ isActive }) =>
                  cx(
                    'flex min-h-11 items-center gap-3 rounded-control px-3 text-body no-underline',
                    'transition-colors duration-(--dur-fast) ease-standard hover:bg-surface-sunk',
                    isActive ? 'font-medium text-accent' : 'text-text',
                  )
                }
              >
                <Icon aria-hidden="true" size={20} strokeWidth={1.75} />
                {t(key)}
                {to === '/updates' ? <Badge tone="count" count={unread} className="ms-auto" /> : null}
              </NavLink>
            ))}
          </nav>
          {profile ? <ProfileMenu /> : null}
        </aside>
        <div className="hidden border-e border-border bg-bg sm:sticky sm:top-0 sm:flex sm:h-dvh sm:w-20 sm:flex-col sm:items-center sm:justify-between sm:py-3 lg:hidden">
          <nav aria-label={t('shell.nav.rail')} style={NAV_STYLE} className="relative flex w-full flex-col">
            <span
              aria-hidden="true"
              data-nav-indicator="rail"
              style={{ transform: `translateY(calc(${active} * 4rem))`, opacity: active < 0 ? 0 : 1 }}
              className="pointer-events-none absolute start-0 top-0 h-16 w-0.5 bg-accent transition-transform duration-(--dur-moderate) ease-expressive"
            />
            {DESTINATIONS.map(({ to, key, icon: Icon, end }) => (
              <NavLink
                key={to}
                to={to}
                end={end}
                viewTransition
                aria-label={label(to, key)}
                className={({ isActive }) =>
                  cx(
                    'flex h-16 min-h-14 flex-col items-center justify-center gap-1 px-1 text-caption no-underline',
                    'transition-colors duration-(--dur-fast) ease-standard hover:bg-surface-sunk',
                    isActive ? 'font-medium text-accent' : 'text-text-muted',
                  )
                }
              >
                <span className="relative inline-flex">
                  <Icon aria-hidden="true" size={20} strokeWidth={1.75} />
                  {to === '/updates' ? (
                    <Badge tone="count" count={unread} className="absolute -end-2 -top-1" />
                  ) : null}
                </span>
                {t(key)}
              </NavLink>
            ))}
          </nav>
          {profile ? <ProfileMenu compact /> : null}
        </div>
        <main
          id="main"
          tabIndex={-1}
          className="min-w-0 pb-[calc(4rem+env(safe-area-inset-bottom))] outline-none sm:pb-0"
        >
          <div key={pageKey(pathname)} className={supportsViewTransitions() ? undefined : 'os-enter-fade'}>
            <Outlet />
          </div>
        </main>
      </div>
      <nav
        aria-label={t('shell.nav.label')}
        data-bottom-bar=""
        data-hidden={barHidden}
        onFocus={() => setFocusIn(true)}
        onBlur={(event) => {
          if (!event.currentTarget.contains(event.relatedTarget as Node | null)) setFocusIn(false);
        }}
        style={barHidden ? { ...NAV_STYLE, transform: 'translateY(100%)' } : NAV_STYLE}
        className="fixed inset-x-0 bottom-0 z-(--layer-nav) flex h-[calc(4rem+env(safe-area-inset-bottom))] border-t border-border bg-bg pb-[env(safe-area-inset-bottom)] transition-transform duration-(--dur-moderate) ease-standard sm:hidden"
      >
        <span
          aria-hidden="true"
          data-nav-indicator="bar"
          style={{ transform: `translateX(calc(${sign}${active} * 100%))`, opacity: active < 0 ? 0 : 1 }}
          className="pointer-events-none absolute start-0 top-0 flex h-0.5 w-1/6 transition-transform duration-(--dur-moderate) ease-expressive"
        >
          <span className="mx-4 flex-1 bg-accent" />
        </span>
        {DESTINATIONS.map(({ to, key, icon: Icon, end }) => (
          <NavLink
            key={to}
            to={to}
            end={end}
            viewTransition
            aria-label={label(to, key)}
            className={({ isActive }) =>
              cx(
                'relative flex flex-1 flex-col items-center justify-center gap-1 text-caption no-underline',
                isActive ? 'font-medium text-accent' : 'text-text-muted',
              )
            }
          >
            {() => (
              <>
                <span className="relative inline-flex">
                  <Icon aria-hidden="true" size={20} strokeWidth={1.75} />
                  {to === '/updates' ? (
                    <Badge tone="count" count={unread} className="absolute -end-2 -top-1" />
                  ) : null}
                </span>
                {t(key)}
              </>
            )}
          </NavLink>
        ))}
      </nav>
    </ToastProvider>
  );
}

/** Avatar + name at the foot of the sidebar; opens a menu with "Switch profile". */
function ProfileMenu({ compact = false }: { compact?: boolean }) {
  const { t } = useT();
  const profile = useSession().data?.profile;
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const [open, setOpen] = useState(false);
  const root = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!open) return;
    const onDown = (event: MouseEvent) => {
      if (!root.current?.contains(event.target as Node)) setOpen(false);
    };
    const onKey = (event: KeyboardEvent) => {
      if (event.key === 'Escape') setOpen(false);
    };
    document.addEventListener('mousedown', onDown);
    document.addEventListener('keydown', onKey);
    return () => {
      document.removeEventListener('mousedown', onDown);
      document.removeEventListener('keydown', onKey);
    };
  }, [open]);

  if (!profile) return null;
  const switchProfile = async () => {
    setOpen(false);
    try {
      await api.del('/api/session');
    } finally {
      queryClient.clear();
      navigate('/profiles');
    }
  };
  return (
    <div ref={root} className={cx('relative', compact ? 'px-2' : 'mt-auto')}>
      {open ? (
        <div
          role="menu"
          className={cx(
            'absolute bottom-full mb-2 rounded-control border border-border bg-surface p-1 shadow-overlay',
            compact ? 'start-2 w-48' : 'inset-x-0',
          )}
        >
          <button
            type="button"
            role="menuitem"
            onClick={switchProfile}
            className="flex min-h-11 w-full items-center rounded-control px-3 text-start hover:bg-surface-sunk"
          >
            {t('shell.profile.switch')}
          </button>
        </div>
      ) : null}
      <button
        type="button"
        aria-haspopup="menu"
        aria-expanded={open}
        aria-label={t('shell.profile.menu', { name: profile.name })}
        onClick={() => setOpen((v) => !v)}
        className={cx(
          'flex min-h-11 w-full items-center rounded-control py-2 text-start hover:bg-surface-sunk',
          compact ? 'justify-center' : 'gap-3 px-3',
        )}
      >
        <Avatar profile={profile} size="sm" />
        {compact ? null : (
          <span className="truncate text-body font-medium">
            <bdi>{profile.name}</bdi>
          </span>
        )}
      </button>
    </div>
  );
}
