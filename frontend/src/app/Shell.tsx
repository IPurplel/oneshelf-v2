import { useQueryClient } from '@tanstack/react-query';
import { Bell, House, Library, Search, Settings } from 'lucide-react';
import { useEffect, useRef, useState } from 'react';
import { NavLink, Outlet, useNavigate } from 'react-router';
import { api } from '../api/client';
import { useSession } from '../api/session';
import { Avatar } from '../components/Avatar';
import { useFollowSummary } from '../features/follows/useFollowSummary';
import { type StringKey, useT } from '../i18n';
import { cx } from '../lib/cx';
import LiveEvents from './LiveEvents';
import { ToastProvider } from './toast';

const DESTINATIONS = [
  { to: '/', key: 'shell.nav.home', icon: House, end: true },
  { to: '/search', key: 'shell.nav.search', icon: Search, end: false },
  { to: '/shelf', key: 'shell.nav.shelf', icon: Library, end: false },
  { to: '/updates', key: 'shell.nav.updates', icon: Bell, end: false },
  { to: '/settings', key: 'shell.nav.settings', icon: Settings, end: false },
] as const;

/** DESIGN §7: bottom bar below 1024 px, a 232 px sidebar from there. Five destinations, always labelled; Updates carries the unread count. */
export default function Shell() {
  const { t, tn } = useT();
  const profile = useSession().data?.profile ?? null;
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
      <div className="lg:grid lg:min-h-dvh lg:grid-cols-[232px_1fr]">
        <aside className="hidden border-e border-border bg-bg lg:sticky lg:top-0 lg:flex lg:h-dvh lg:flex-col lg:gap-6 lg:p-4">
          <p className="px-3 pt-2 text-title-3 font-semibold">{t('shell.brand')}</p>
          <nav aria-label={t('shell.nav.side')} className="flex flex-col gap-1">
            {DESTINATIONS.map(({ to, key, icon: Icon, end }) => (
              <NavLink
                key={to}
                to={to}
                end={end}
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
                {to === '/updates' ? <CountBadge count={unread} className="ms-auto" /> : null}
              </NavLink>
            ))}
          </nav>
          {profile ? <ProfileMenu /> : null}
        </aside>
        <main
          id="main"
          tabIndex={-1}
          className="min-w-0 pb-[calc(4rem+env(safe-area-inset-bottom))] outline-none lg:pb-0"
        >
          <Outlet />
        </main>
      </div>
      <nav
        aria-label={t('shell.nav.label')}
        className="fixed inset-x-0 bottom-0 z-(--layer-nav) flex h-[calc(4rem+env(safe-area-inset-bottom))] border-t border-border bg-bg pb-[env(safe-area-inset-bottom)] lg:hidden"
      >
        {DESTINATIONS.map(({ to, key, icon: Icon, end }) => (
          <NavLink
            key={to}
            to={to}
            end={end}
            aria-label={label(to, key)}
            className={({ isActive }) =>
              cx(
                'relative flex flex-1 flex-col items-center justify-center gap-1 text-caption no-underline',
                isActive ? 'font-medium text-accent' : 'text-text-muted',
              )
            }
          >
            {({ isActive }) => (
              <>
                {isActive ? (
                  <span aria-hidden="true" className="absolute inset-x-4 top-0 h-0.5 bg-accent" />
                ) : null}
                <Icon aria-hidden="true" size={20} strokeWidth={1.75} />
                {t(key)}
                {to === '/updates' ? <CountBadge count={unread} className="absolute top-1.5 ms-5" /> : null}
              </>
            )}
          </NavLink>
        ))}
      </nav>
    </ToastProvider>
  );
}

/** Small count on a nav destination (UX-NAV-006): hidden at 0, "99+" above 99; the link's own name carries the count. */
function CountBadge({ count, className }: { count: number; className?: string }) {
  const { formatNumber } = useT();
  if (count <= 0) return null;
  return (
    <span
      aria-hidden="true"
      className={cx(
        'inline-flex min-w-5 items-center justify-center rounded-control bg-text px-1 text-caption font-medium tabular-nums text-bg',
        className,
      )}
    >
      <bdi>{count > 99 ? `${formatNumber(99)}+` : formatNumber(count)}</bdi>
    </span>
  );
}

/** Avatar + name at the foot of the sidebar; opens a menu with "Switch profile". */
function ProfileMenu() {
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
    <div ref={root} className="relative mt-auto">
      {open ? (
        <div
          role="menu"
          className="absolute inset-x-0 bottom-full mb-2 rounded-control border border-border bg-surface p-1 shadow-overlay"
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
        className="flex min-h-11 w-full items-center gap-3 rounded-control px-3 py-2 text-start hover:bg-surface-sunk"
      >
        <Avatar profile={profile} size="sm" />
        <span className="truncate text-body font-medium">
          <bdi>{profile.name}</bdi>
        </span>
      </button>
    </div>
  );
}
