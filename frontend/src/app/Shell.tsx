import { useQueryClient } from '@tanstack/react-query';
import { Bell, Compass, House, Library, Search, Settings } from 'lucide-react';
import { useEffect, useLayoutEffect, useRef, useState } from 'react';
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

/** DESIGN §7, §7.1: bottom bar below 640 px, an 80 px rail from 640, a top bar from 1024 px. Six
 * destinations, always labelled; Updates carries the unread count. */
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
      <div className="sm:grid sm:min-h-dvh sm:grid-cols-[80px_1fr] lg:block">
        <TopBar label={label} unread={unread} hasProfile={profile !== null} />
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
          {profile ? <ProfileMenu place="rail" /> : null}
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

const BAR_LINKS = DESTINATIONS.filter(({ to }) => to !== '/search' && to !== '/settings');
const BAR_ITEM =
  'flex min-h-11 items-center rounded-control no-underline transition-colors duration-(--dur-fast) ease-standard hover:bg-surface-sunk';

/** The desktop navigation: the places as words, search as the field it opens, settings and the profile at the end. It takes
 * the colour of the stage when the page has one (life.css .os-stage-head). */
function TopBar({
  label,
  unread,
  hasProfile,
}: {
  label: (to: string, key: StringKey) => string | undefined;
  unread: number;
  hasProfile: boolean;
}) {
  const { t, lang } = useT();
  const { pathname } = useLocation();
  const nav = useRef<HTMLElement>(null);
  const [mark, setMark] = useState<{ x: number; width: number } | null>(null);
  // the words have different widths, so the line under the open one is measured (again when a font arrives)
  // biome-ignore lint/correctness/useExhaustiveDependencies: a new path, language or count moves the words
  useLayoutEffect(() => {
    const el = nav.current;
    if (!el) return;
    const measure = () => {
      const link = el.querySelector<HTMLElement>('a[aria-current="page"][data-bar-link]');
      setMark(link ? { x: link.offsetLeft, width: link.offsetWidth } : null);
    };
    measure();
    const observer = new ResizeObserver(measure);
    observer.observe(el);
    return () => observer.disconnect();
  }, [pathname, lang, unread]);
  return (
    <header
      style={NAV_STYLE}
      className="os-stage-head sticky top-0 z-(--layer-nav) hidden h-(--header-h) border-b border-border bg-bg lg:block"
    >
      <nav
        ref={nav}
        aria-label={t('shell.nav.top')}
        className="relative mx-auto flex h-full max-w-(--page-max) items-center gap-2 px-8"
      >
        <p className="me-4 text-title-3 font-semibold">
          <bdi>{t('shell.brand')}</bdi>
        </p>
        {BAR_LINKS.map(({ to, key, end }) => (
          <NavLink
            key={to}
            to={to}
            end={end}
            viewTransition
            data-bar-link=""
            aria-label={label(to, key)}
            className={({ isActive }) =>
              cx(
                BAR_ITEM,
                'gap-2 whitespace-nowrap px-3 text-body',
                isActive ? 'font-medium text-accent' : 'text-text',
              )
            }
          >
            {t(key)}
            {to === '/updates' ? <Badge tone="count" count={unread} /> : null}
          </NavLink>
        ))}
        <NavLink
          to="/search"
          viewTransition
          aria-label={t('shell.nav.search')}
          className={({ isActive }) =>
            cx(
              'ms-auto flex min-h-11 w-80 min-w-0 shrink items-center gap-3 rounded-control border bg-surface-sunk px-3 text-small no-underline',
              isActive ? 'invisible' : 'border-transparent text-text-muted hover:border-border-strong',
            )
          }
        >
          <Search aria-hidden="true" size={20} strokeWidth={1.75} className="shrink-0" />
          <span className="truncate">{t('shell.nav.search.field')}</span>
        </NavLink>
        <NavLink
          to="/settings"
          viewTransition
          aria-label={t('shell.nav.settings')}
          title={t('shell.nav.settings')}
          className={({ isActive }) =>
            cx(
              BAR_ITEM,
              'w-11 shrink-0 justify-center',
              isActive ? 'bg-surface-sunk text-accent' : 'text-text',
            )
          }
        >
          <Settings aria-hidden="true" size={20} strokeWidth={1.75} />
        </NavLink>
        {hasProfile ? <ProfileMenu place="top" /> : null}
        <span
          aria-hidden="true"
          data-nav-indicator="top"
          style={{
            transform: `translateX(${mark?.x ?? 0}px)`,
            width: mark?.width ?? 0,
            opacity: mark ? 1 : 0,
          }}
          // offsetLeft counts from the physical left edge in both directions
          className="pointer-events-none absolute bottom-0 h-0.5 bg-accent transition-transform duration-(--dur-moderate) ease-expressive start-0 rtl:start-auto rtl:end-0"
        />
      </nav>
    </header>
  );
}

/** The profile's avatar, at the foot of the rail or the end of the top bar; opens a menu with "Switch profile". */
function ProfileMenu({ place }: { place: 'rail' | 'top' }) {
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
    <div ref={root} className={cx('relative shrink-0', place === 'rail' && 'px-2')}>
      {open ? (
        <div
          role="menu"
          className={cx(
            'absolute w-48 rounded-control border border-border bg-surface p-1 shadow-overlay',
            place === 'rail' ? 'start-2 bottom-full mb-2' : 'end-0 top-full mt-2',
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
        className="flex min-h-11 w-full min-w-11 items-center justify-center rounded-control hover:bg-surface-sunk"
      >
        <Avatar profile={profile} size="sm" />
      </button>
    </div>
  );
}
