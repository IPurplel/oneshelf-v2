import { useQuery } from '@tanstack/react-query';
import { Lock } from 'lucide-react';
import { type KeyboardEvent, useRef, useState } from 'react';
import { Link, Navigate, useNavigate, useSearchParams } from 'react-router';
import { api } from '../../api/client';
import { keys } from '../../api/keys';
import { useSession } from '../../api/session';
import type { Profile, ProfileList } from '../../api/types';
import { Avatar } from '../../components/Avatar';
import { Button } from '../../components/Button';
import { ErrorState } from '../../components/ErrorState';
import { Skeleton } from '../../components/Skeleton';
import { useT } from '../../i18n';
import { PinDialog } from './PinDialog';
import { SignInForm } from './SignInForm';
import { SignUpForm } from './SignUpForm';
import { isGone, safeNext, useSelectProfile } from './useSelectProfile';

/** "Who's reading?" (DESIGN §7). Phone: a list of 64 px rows. Desktop: one centred row of 96 px avatars,
 * the one screen where centring is the content (S-7). */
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
      <main
        id="main"
        className="mx-auto flex min-h-dvh w-full max-w-105 flex-col justify-center gap-6 px-4 py-7 lg:max-w-90"
      >
        <h1 className="text-title-2 font-semibold">
          {t(signingUp ? 'accounts.signUp.title' : 'accounts.signIn.title')}
        </h1>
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
      </main>
    );
  }

  return (
    <main className="mx-auto flex min-h-dvh w-full max-w-105 flex-col justify-center gap-6 px-4 py-7 lg:max-w-4xl lg:items-center">
      <h1 className="text-title-2 font-semibold lg:text-center">{t('profiles.title')}</h1>
      {profiles.isPending ? (
        <div aria-hidden="true" className="flex w-full flex-col gap-2 lg:flex-row lg:justify-center">
          <Skeleton className="h-16 w-full lg:size-24" />
          <Skeleton className="h-16 w-full lg:size-24" />
        </div>
      ) : profiles.isError ? (
        <ErrorState error={profiles.error} onRetry={() => profiles.refetch()} />
      ) : (
        <ul
          ref={listRef}
          onKeyDown={onKeyDown}
          className="m-0 flex w-full list-none flex-col gap-2 p-0 lg:flex-row lg:flex-wrap lg:justify-center lg:gap-6"
        >
          {items.map((profile) => (
            <li key={profile.id} className="lg:w-32">
              <button
                type="button"
                onClick={() => choose(profile)}
                disabled={select.isPending}
                className="flex min-h-16 w-full items-center gap-4 rounded-control border border-border bg-surface px-3 py-2 text-start transition-colors duration-(--dur-fast) ease-standard hover:bg-surface-sunk lg:flex-col lg:border-0 lg:bg-transparent lg:px-0 lg:text-center"
              >
                <Avatar profile={profile} size="md" className="lg:size-24 lg:text-title-1" />
                <span className="flex min-w-0 flex-1 flex-col lg:flex-none lg:items-center">
                  <span className="truncate text-lead font-medium">
                    <bdi>{profile.name}</bdi>
                  </span>
                  {profile.has_pin ? (
                    <span className="flex items-center gap-1 text-caption text-text-muted">
                      <Lock aria-hidden="true" size={16} strokeWidth={1.75} />
                      {t('profiles.pinBadge')}
                    </span>
                  ) : null}
                </span>
              </button>
            </li>
          ))}
        </ul>
      )}
      {select.isError && !dialogOpen && !isGone(select.error) ? <ErrorState error={select.error} /> : null}
      {accountsOn && profiles.isSuccess ? (
        <div className="flex flex-col gap-2 lg:items-center">
          <Button variant="secondary" onClick={() => setSigningIn(true)}>
            {t('accounts.picker.other')}
          </Button>
          <p className="text-small text-text-muted">{t('accounts.picker.note')}</p>
        </div>
      ) : null}
      {isOwnerSession ? (
        <Link
          to="/settings/profiles"
          className="inline-flex min-h-11 items-center text-small text-text-muted lg:justify-center"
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
