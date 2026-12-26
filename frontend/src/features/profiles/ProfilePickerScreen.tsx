import { useQuery } from '@tanstack/react-query';
import { Lock } from 'lucide-react';
import { type KeyboardEvent, useRef, useState } from 'react';
import { Link, Navigate, useNavigate, useSearchParams } from 'react-router';
import { api } from '../../api/client';
import { keys } from '../../api/keys';
import { useSession } from '../../api/session';
import type { Profile, ProfileList } from '../../api/types';
import { Button } from '../../components/Button';
import { ErrorState } from '../../components/ErrorState';
import { Skeleton } from '../../components/Skeleton';
import { useT } from '../../i18n';
import { cx } from '../../lib/cx';
import { AuthShell } from './AuthShell';
import { PinDialog } from './PinDialog';
import { Board, ProfileBook } from './ProfileBook';
import { SignInForm } from './SignInForm';
import { SignUpForm } from './SignUpForm';
import { isGone, safeNext, useSelectProfile } from './useSelectProfile';

/** How wide a person's book is, so that 1 to 8 of them stand well: large for one or two, two by two for four,
 * otherwise three to a shelf on a phone. */
const bookWidth = (count: number): string => {
  if (count <= 2) return 'w-36 lg:w-44';
  if (count === 4) return 'w-32 lg:w-44';
  return cx('w-[min(7rem,calc((100%-var(--shelf-gap)*2)/3))]', count <= 5 ? 'lg:w-44' : 'lg:w-36');
};

/** "Who's reading?" (DESIGN §7): each person is a book standing on one board. The one screen where centring is the
 * content (S-7). */
export default function ProfilePickerScreen() {
  const { t, dir } = useT();
  const navigate = useNavigate();
  const [params] = useSearchParams();
  const session = useSession();
  const next = safeNext(params.get('next'));
  const profiles = useQuery({
    queryKey: keys.profiles,
    queryFn: ({ signal }) => api.get<ProfileList>('/api/profiles', { signal }),
  });
  const [picked, setPicked] = useState<string | null>(params.get('unlock'));
  const [dialogOpen, setDialogOpen] = useState(params.get('unlock') !== null);
  const [signingIn, setSigningIn] = useState(false);
  const [signingUp, setSigningUp] = useState(false);
  const listRef = useRef<HTMLUListElement>(null);
  const select = useSelectProfile(() => navigate(next, { replace: true }));

  if (session.data?.setup_required) return <Navigate to="/setup" replace />;

  const accountsOn = session.data?.accounts_on === true;
  const signUpOpen = session.data?.sign_up_open === true;
  const items = profiles.data?.items ?? [];
  const target = items.find((p) => p.id === picked) ?? null;

  const choose = (profile: Profile) => {
    if (profile.has_pin) {
      setPicked(profile.id);
      setDialogOpen(true);
    } else if (!select.isPending) {
      select.mutate({ profileId: profile.id });
    }
  };

  const onKeyDown = (event: KeyboardEvent) => {
    const buttons = Array.from(listRef.current?.querySelectorAll<HTMLButtonElement>('button') ?? []);
    const index = buttons.indexOf(document.activeElement as HTMLButtonElement);
    if (index < 0) return;
    // visual order: the row runs with the UI direction, so "right" is previous in RTL
    const sign = dir === 'rtl' ? -1 : 1;
    const step =
      event.key === 'ArrowRight'
        ? sign
        : event.key === 'ArrowLeft'
          ? -sign
          : event.key === 'ArrowDown'
            ? 1
            : event.key === 'ArrowUp'
              ? -1
              : 0;
    if (!step) return;
    event.preventDefault();
    buttons[(index + step + buttons.length) % buttons.length]?.focus();
  };

  const isOwnerSession = session.data?.profile?.is_owner === true;

  if (accountsOn && profiles.isSuccess && (signingIn || items.length === 0)) {
    return (
      <AuthShell title={t(signingUp ? 'accounts.signUp.title' : 'accounts.signIn.title')}>
        {signingUp ? (
          <SignUpForm
            onSignedIn={() => navigate(next, { replace: true })}
            onBack={() => setSigningUp(false)}
          />
        ) : (
          <SignInForm
            onSignedIn={() => navigate(next, { replace: true })}
            onBack={items.length > 0 ? () => setSigningIn(false) : undefined}
            onSignUp={signUpOpen ? () => setSigningUp(true) : undefined}
          />
        )}
      </AuthShell>
    );
  }

  const shelf =
    'm-0 flex w-full list-none flex-wrap items-start justify-center gap-x-3 gap-y-8 px-4 py-1 lg:gap-x-8';
  return (
    <main id="main" className="flex min-h-dvh w-full flex-col items-center justify-center gap-8 py-7">
      <h1 className="px-4 text-center text-title-1 font-semibold">{t('profiles.title')}</h1>
      {profiles.isPending ? (
        <div aria-hidden="true" className={cx(shelf, 'os-shelf')}>
          {[0, 1, 2].map((i) => (
            <div key={i} className={bookWidth(3)}>
              <Skeleton className="aspect-[2/3] w-full" />
              <Board />
            </div>
          ))}
        </div>
      ) : profiles.isError ? (
        <ErrorState error={profiles.error} onRetry={() => profiles.refetch()} className="px-4" />
      ) : (
        <ul ref={listRef} onKeyDown={onKeyDown} className={cx(shelf, 'os-shelf')}>
          {items.map((profile) => (
            <li key={profile.id} className={bookWidth(items.length)}>
              <button
                type="button"
                onClick={() => choose(profile)}
                disabled={select.isPending}
                className="group flex w-full flex-col rounded-cover text-center disabled:opacity-50"
              >
                <ProfileBook profile={profile} name={profile.name} className="os-lift os-press" />
                <Board />
                <span className="flex min-h-8 items-center justify-center gap-1 pt-2 text-small text-text-muted">
                  {profile.has_pin ? (
                    <>
                      <Lock aria-hidden="true" size={16} strokeWidth={1.75} />
                      {t('profiles.pinBadge')}
                    </>
                  ) : null}
                </span>
              </button>
            </li>
          ))}
        </ul>
      )}
      {select.isError && !dialogOpen && !isGone(select.error) ? (
        <ErrorState error={select.error} className="px-4" />
      ) : null}
      {accountsOn && profiles.isSuccess ? (
        <div className="flex max-w-prose flex-col items-center gap-2 px-4 text-center">
          <Button variant="secondary" onClick={() => setSigningIn(true)}>
            {t('accounts.picker.other')}
          </Button>
          <p className="text-small text-text-muted">{t('accounts.picker.note')}</p>
        </div>
      ) : null}
      {isOwnerSession ? (
        <Link
          to="/settings/profiles"
          className="inline-flex min-h-11 items-center px-4 text-small text-text-muted"
        >
          {t('profiles.manage')}
        </Link>
      ) : null}
      <PinDialog
        profile={dialogOpen ? target : null}
        onClose={() => setDialogOpen(false)}
        onUnlocked={() => navigate(next, { replace: true })}
      />
    </main>
  );
}
