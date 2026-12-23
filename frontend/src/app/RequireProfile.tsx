import { useQueryClient } from '@tanstack/react-query';
import { type ReactNode, useEffect } from 'react';
import { Navigate, useLocation, useNavigate } from 'react-router';
import { ApiError } from '../api/client';
import { keys } from '../api/keys';
import { useSession } from '../api/session';
import { ErrorState } from '../components/ErrorState';
import { Spinner } from '../components/Spinner';
import { ChangePasswordScreen } from '../features/profiles/ChangePasswordScreen';

const enc = encodeURIComponent;

/**
 * Guards every route that needs a profile (plan §5.5). Redirects:
 *   setup_required            -> /setup
 *   locked_profile_id         -> /profiles?unlock=<id>&next=<path>
 *   no profile                -> /profiles?next=<path>
 * a person who adds their own family and still has a password someone else chose gets that one screen instead;
 * and, while mounted, any query or mutation failing with PROFILE_REQUIRED / SETUP_REQUIRED / PIN_REQUIRED
 * redirects the same way. Not for the session query itself, and not for mutations with a ['session', ...]
 * mutationKey (the profile-select call E5, whose PIN errors the PIN dialog handles).
 */
export function RequireProfile({ children }: { children: ReactNode }) {
  const session = useSession();
  const location = useLocation();
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const next = `${location.pathname}${location.search}`;

  useEffect(() => {
    const handle = (error: unknown) => {
      if (!(error instanceof ApiError)) return;
      if (error.code === 'SETUP_REQUIRED') navigate('/setup', { replace: true });
      else if (error.code === 'PROFILE_REQUIRED') navigate(`/profiles?next=${enc(next)}`, { replace: true });
      else if (error.code === 'PIN_REQUIRED') {
        const id = error.body?.profile_id;
        navigate(id ? `/profiles?unlock=${enc(id)}&next=${enc(next)}` : `/profiles?next=${enc(next)}`, {
          replace: true,
        });
      }
    };
    const offQueries = queryClient.getQueryCache().subscribe((event) => {
      if (event.type !== 'updated' || event.action.type !== 'error') return;
      if (event.query.queryKey[0] === keys.session[0]) return;
      handle(event.action.error);
    });
    const offMutations = queryClient.getMutationCache().subscribe((event) => {
      if (event.type !== 'updated' || event.action.type !== 'error') return;
      if (event.mutation.options.mutationKey?.[0] === 'session') return;
      handle(event.action.error);
    });
    return () => {
      offQueries();
      offMutations();
    };
  }, [queryClient, navigate, next]);

  if (session.isPending) {
    return (
      <div className="grid min-h-dvh place-items-center">
        <Spinner />
      </div>
    );
  }
  if (session.isError) {
    return (
      <div className="mx-auto max-w-md p-6">
        <ErrorState error={session.error} onRetry={() => session.refetch()} />
      </div>
    );
  }
  const state = session.data;
  if (state.setup_required) return <Navigate to="/setup" replace />;
  if (state.locked_profile_id) {
    return <Navigate to={`/profiles?unlock=${enc(state.locked_profile_id)}&next=${enc(next)}`} replace />;
  }
  if (!state.profile) return <Navigate to={`/profiles?next=${enc(next)}`} replace />;
  if (state.password_change_required) return <ChangePasswordScreen />;
  return <>{children}</>;
}
