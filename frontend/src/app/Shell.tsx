import { Bell, Compass, House, Library, Search, Settings } from 'lucide-react';
import { type ComponentProps, useEffect, useLayoutEffect, useRef, useState } from 'react';
import { Link, NavLink, Outlet, useLocation, useNavigate } from 'react-router';
import { useSession } from '../api/session';
import { Badge } from '../components/Badge';
import { useFollowSummary } from '../features/follows/useFollowSummary';
import { type StringKey, useT } from '../i18n';
import { cx } from '../lib/cx';
import { AccountMenu } from './AccountMenu';
import LiveEvents from './LiveEvents';
import { ToastProvider } from './toast';
import { useScrollDirection } from './useScrollDirection';

/** `also`: a page that belongs to the destination though its path does not say so (Following is a part of Updates). */
const DESTINATIONS = [
  { to: '/', key: 'shell.nav.home', icon: House, end: true, also: undefined },
  { to: '/discover', key: 'shell.nav.discover', icon: Compass, end: false, also: undefined },
  { to: '/search', key: 'shell.nav.search', icon: Search, end: false, also: undefined },
  { to: '/shelf', key: 'shell.nav.shelf', icon: Library, end: false, also: undefined },
  { to: '/updates', key: 'shell.nav.updates', icon: Bell, end: false, also: '/following' },
] as const;

const NAV_STYLE = { viewTransitionName: 'os-nav' } as const;

/** With View Transitions the root cross-fade is the one entrance (life.css); the fade is only the fallback. */
function supportsViewTransitions(): boolean {
  return typeof document !== 'undefined' && 'startViewTransition' in document;
}

/** Index of the destination the path belongs to, or -1 (e.g. a route outside them). */
function activeIndex(pathname: string): number {
  return DESTINATIONS.findIndex(
    ({ to, end, also }) => pathname === to || (!end && pathname.startsWith(`${to}/`)) || pathname === also,
  );
}

/** A link to a destination. `aria-current` says page on its own pages and true on a page that only belongs to it. */
function Place({
  to,
  active,
  className,
  ...rest
}: { active: boolean; className: (active: boolean) => string } & Omit<
  ComponentProps<typeof Link>,
  'className'
>) {
  const { pathname } = useLocation();
  const own = pathname === to || pathname.startsWith(`${to}/`);
  return (
    <Link
      to={to}
      viewTransition
      aria-current={active ? (own ? 'page' : 'true') : undefined}
      className={className(active)}
      {...rest}
    />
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

/** DESIGN §7, §7.1: bottom bar below 640 px, an 80 px rail from 640, a top bar on a desktop. Five
 * destinations, always labelled; the ribbon hangs at the open one, and Updates carries the unread count.
 * Settings and what else belongs to the person are behind the avatar (AccountMenu; PageHeader on phones). */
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
        <div className="hidden border-e border-border bg-bg sm:sticky sm:top-0 sm:z-(--layer-nav) sm:flex sm:h-dvh sm:w-20 sm:flex-col sm:items-center sm:justify-between sm:py-3 lg:hidden">
          <nav aria-label={t('shell.nav.rail')} style={NAV_STYLE} className="relative flex w-full flex-col">
            <span
              aria-hidden="true"
              data-nav-indicator="rail"
              style={{ transform: `translateY(calc(${active} * 4rem))`, opacity: active < 0 ? 0 : 1 }}
              className="pointer-events-none absolute start-0 top-0 flex h-16 items-center transition-transform duration-(--dur-slow) ease-expressive"
            >
              <span className="os-ribbon-side" />
            </span>
            {DESTINATIONS.map(({ to, key, icon: Icon }, i) => (
              <Place
                key={to}
                to={to}
                active={i === active}
                aria-label={label(to, key)}
                className={(isActive) =>
                  cx(
                    'flex h-16 min-h-14 flex-col items-center justify-center gap-1 px-1 text-caption font-medium no-underline',
                    'transition-colors duration-(--dur-fast) ease-standard hover:bg-fill',
                    isActive ? 'text-text' : 'text-text-muted',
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
              </Place>
            ))}
          </nav>
          {profile ? <AccountMenu place="rail" /> : null}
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
          className="pointer-events-none absolute start-0 top-0 flex w-1/5 justify-center transition-transform duration-(--dur-slow) ease-expressive"
        >
          <span className="os-ribbon" />
        </span>
        {DESTINATIONS.map(({ to, key, icon: Icon }, i) => (
          <Place
            key={to}
            to={to}
            active={i === active}
            aria-label={label(to, key)}
            className={(isActive) =>
              cx(
                'relative flex flex-1 flex-col items-center justify-end gap-0.5 pb-1.5 text-caption font-medium no-underline',
                isActive ? 'text-text' : 'text-text-muted',
              )
            }
          >
            <span className="relative inline-flex">
              <Icon aria-hidden="true" size={20} strokeWidth={1.75} />
              {to === '/updates' ? (
                <Badge tone="count" count={unread} className="absolute -end-2 -top-1" />
              ) : null}
            </span>
            <span className="os-bar-label">{t(key)}</span>
          </Place>
        ))}
      </nav>
    </ToastProvider>
  );
}

const BAR_LINKS = DESTINATIONS.filter(({ to }) => to !== '/search');
const BAR_ITEM =
  'flex min-h-11 items-center rounded-control no-underline transition-colors duration-(--dur-fast) ease-standard hover:bg-fill';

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
  const open = DESTINATIONS[activeIndex(pathname)]?.to;
  const nav = useRef<HTMLElement>(null);
  const [mark, setMark] = useState<{ x: number; width: number } | null>(null);
  // the words have different widths, so the ribbon over the open one is measured (again when a font arrives)
  // biome-ignore lint/correctness/useExhaustiveDependencies: a new path, language or count moves the words
  useLayoutEffect(() => {
    const el = nav.current;
    if (!el) return;
    const measure = () => {
      const link = el.querySelector<HTMLElement>('a[aria-current][data-bar-link]');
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
        <p className="me-5 font-title text-title-2 font-bold">
          <bdi>{t('shell.brand')}</bdi>
        </p>
        {BAR_LINKS.map(({ to, key }) => (
          <Place
            key={to}
            to={to}
            active={to === open}
            data-bar-link=""
            aria-label={label(to, key)}
            className={(isActive) =>
              cx(
                BAR_ITEM,
                'gap-2 whitespace-nowrap px-3 text-body font-medium',
                isActive ? 'text-text' : 'text-text-muted hover:text-text',
              )
            }
          >
            {t(key)}
            {to === '/updates' ? <Badge tone="count" count={unread} /> : null}
          </Place>
        ))}
        <NavLink
          to="/search"
          viewTransition
          aria-label={t('shell.nav.search')}
          className={({ isActive }) =>
            cx(
              'ms-auto flex min-h-11 w-80 min-w-0 shrink items-center gap-3 rounded-control bg-fill px-3 text-small no-underline',
              isActive ? 'invisible' : 'text-text-muted hover:bg-fill-strong',
            )
          }
        >
          <Search aria-hidden="true" size={20} strokeWidth={1.75} className="shrink-0" />
          {/* the long hint only where it fits whole */}
          <span className="truncate xl:hidden">{t('shell.nav.search')}</span>
          <span className="hidden truncate xl:block">{t('shell.nav.search.field')}</span>
        </NavLink>
        <NavLink
          to="/settings"
          viewTransition
          aria-label={t('shell.nav.settings')}
          title={t('shell.nav.settings')}
          className={({ isActive }) =>
            cx(BAR_ITEM, 'w-11 shrink-0 justify-center', isActive ? 'bg-fill-strong text-text' : 'text-text')
          }
        >
          <Settings aria-hidden="true" size={20} strokeWidth={1.75} />
        </NavLink>
        {hasProfile ? <AccountMenu place="top" /> : null}
        <span
          aria-hidden="true"
          data-nav-indicator="top"
          style={{
            transform: `translateX(${mark?.x ?? 0}px)`,
            width: mark?.width ?? 0,
            opacity: mark ? 1 : 0,
          }}
          // offsetLeft counts from the physical left edge in both directions
          className="pointer-events-none absolute top-0 flex justify-center [--ribbon-h:20px] [--ribbon-w:16px] transition-transform duration-(--dur-slow) ease-expressive start-0 rtl:start-auto rtl:end-0"
        >
          <span className="os-ribbon" />
        </span>
      </nav>
    </header>
  );
}
