import { useEffect } from 'react';
import { Link, useRouteError } from 'react-router';
import { Button } from '../components/Button';
import { EmptyState } from '../components/EmptyState';
import { useT } from '../i18n';

const RELOADED_AT = 'oneshelf:reloaded-at';

/** An open tab from before a server update asks for code files that no longer exist. */
const isMissingCode = (error: unknown): boolean =>
  error instanceof Error &&
  /dynamically imported module|importing a module script failed|unable to preload/i.test(error.message);

/** True once per half minute, so a page that is really broken is not reloaded for ever. */
function mayReload(): boolean {
  try {
    const last = Number(sessionStorage.getItem(RELOADED_AT) ?? 0);
    if (Date.now() - last < 30_000) return false;
    sessionStorage.setItem(RELOADED_AT, String(Date.now()));
    return true;
  } catch {
    return false;
  }
}

/** An address that leads nowhere: said inside the shell, with the way back. */
export function NotFoundScreen() {
  const { t } = useT();
  return (
    <div className="mx-auto w-full max-w-(--page-max) px-4 py-6 md:px-5 lg:px-8 lg:py-7">
      <EmptyState
        title={t('shell.notFound.title')}
        body={t('shell.notFound.body')}
        action={<Link to="/">{t('shell.notFound.home')}</Link>}
      />
    </div>
  );
}

/** A screen that crashed or could not load. Never the router's own error page or a stack trace. */
export function RouteError({ reload = () => window.location.reload() }: { reload?: () => void }) {
  const { t } = useT();
  const error = useRouteError();
  // biome-ignore lint/correctness/useExhaustiveDependencies: once per error
  useEffect(() => {
    if (isMissingCode(error) && navigator.onLine && mayReload()) reload();
  }, [error]);
  return (
    <main className="mx-auto w-full max-w-(--page-max) px-4 py-6 md:px-5 lg:px-8 lg:py-7">
      <EmptyState
        title={t('shell.crash.title')}
        body={t('shell.crash.body')}
        action={
          <div className="flex flex-wrap items-center gap-4">
            <Button variant="primary" onClick={reload}>
              {t('shell.crash.reload')}
            </Button>
            <a href="/">{t('shell.notFound.home')}</a>
          </div>
        }
      />
    </main>
  );
}
