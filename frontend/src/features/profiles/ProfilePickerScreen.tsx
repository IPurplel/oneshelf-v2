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
import { SWATCH } from './pickers';
import { SignInForm } from './SignInForm';
import { SignUpForm } from './SignUpForm';
import { isGone, safeNext, useSelectProfile } from './useSelectProfile';

/** How wide one person is, so that 1 to 8 of them stand well: large for one, two by two for four, otherwise three to a
 * row on a phone. A cell there grows to hold the longest word of a name, so an Arabic word is not broken (up to the
 * max width); the disc keeps one size for everyone. From a desktop up everyone shares one row. */
const personWidth = (count: number): string =>
  cx(
    'lg:min-w-0 lg:shrink lg:basis-44',
    count === 1 && 'basis-44',
    (count === 2 || count === 4) && 'basis-36 max-w-44',
    (count === 3 || count > 4) && 'basis-[calc((100%-1.5rem)/3)] max-w-36 lg:max-w-44',
  );

const discWidth = (count: number): string =>
  cx(count === 1 ? 'max-w-44' : count === 2 || count === 4 ? 'max-w-36' : 'max-w-28', 'lg:max-w-none');

/** "Who's reading?" (DESIGN §7): the people, large, each in their colour. The one screen where centring is the content
 * (S-7). The ribbon hangs over whoever this device is on now. */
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

  const here = session.data?.profile?.id;
  const people = cx(
    'm-0 flex w-full list-none flex-wrap items-start justify-center gap-x-3 gap-y-5 px-4 py-1 lg:flex-nowrap lg:gap-x-6 lg:px-8',
    // four stay two by two until there is a row for all of them
    items.length === 4 && 'max-w-88 lg:max-w-none',
  );
  return (
    <main id="main" className="flex min-h-dvh w-full flex-col items-center justify-center gap-7 py-7">
      <h1 className="px-4 text-center text-title-1 font-semibold">{t('profiles.title')}</h1>
      {profiles.isPending ? (
        <div aria-hidden="true" className={people}>
          {[0, 1, 2].map((i) => (
            <div key={i} className={cx(personWidth(3), 'pt-5')}>
              <Skeleton className="aspect-square w-full rounded-round" />
            </div>
          ))}
        </div>
      ) : profiles.isError ? (
        <ErrorState error={profiles.error} onRetry={() => profiles.refetch()} className="px-4" />
      ) : (
        <ul ref={listRef} onKeyDown={onKeyDown} className={people}>
          {items.map((profile) => (
            <li key={profile.id} className={personWidth(items.length)}>
              <Person
                profile={profile}
                here={profile.id === here}
                count={items.length}
                disabled={select.isPending}
                onChoose={() => choose(profile)}
              />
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

/** One of the household: their picture on their colour, their name, and in words what stands between you and it. */
function Person({
  profile,
  here,
  count,
  disabled,
  onChoose,
}: {
  profile: Profile;
  here: boolean;
  /** how many share the screen: it sets the disc and, in a crowded row, the name */
  count: number;
  disabled: boolean;
  onChoose: () => void;
}) {
  const { t } = useT();
  return (
    <button
      type="button"
      onClick={onChoose}
      disabled={disabled}
      aria-current={here ? 'true' : undefined}
      className="os-press relative flex w-full flex-col items-center gap-2 rounded-control pt-5 pb-1 text-center disabled:opacity-50"
    >
      {here ? <span aria-hidden="true" className="os-ribbon absolute inset-x-0 top-0 mx-auto" /> : null}
      <span className={cx('@container block w-full', discWidth(count))}>
        <span
          aria-hidden="true"
          className={cx(
            'os-lift grid aspect-square w-full select-none place-items-center rounded-round font-title text-title-1 text-on-profile @min-[8rem]:text-display',
            SWATCH[profile.color],
          )}
        >
          {profile.avatar}
        </span>
      </span>
      <span
        dir="auto"
        className={cx(
          'line-clamp-2 w-full break-words font-title text-title-3 font-semibold',
          // many in a narrow desktop row: the names step down so that a word still fits under its disc
          count > 6 ? 'lg:max-xl:font-ui lg:max-xl:text-lead' : 'xl:text-title-2',
        )}
      >
        {profile.name}
      </span>
      {here ? <span className="text-small font-medium">{t('profiles.here')}</span> : null}
      {profile.has_pin ? (
        <span className="flex items-center justify-center gap-1 text-small text-text-muted">
          <Lock aria-hidden="true" size={16} strokeWidth={1.75} className="shrink-0" />
          {t('profiles.pinBadge')}
        </span>
      ) : null}
    </button>
  );
}
