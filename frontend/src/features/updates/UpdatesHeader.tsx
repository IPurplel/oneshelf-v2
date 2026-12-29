import { Link } from 'react-router';
import { AccountMenu } from '../../app/AccountMenu';
import { useT } from '../../i18n';
import { cx } from '../../lib/cx';

const SECTIONS = [
  { to: '/updates', key: 'updates.title' },
  { to: '/following', key: 'following.title' },
] as const;

/** The title line of Updates and of Following, set as the shelf sets its sections (DESIGN §7): the open one is the
 * screen's title, the other stands beside it, so each is one tap from the other; on a phone the avatar ends the line. */
export function UpdatesHeader({ here }: { here: (typeof SECTIONS)[number]['to'] }) {
  const { t } = useT();
  return (
    <div className="flex min-h-11 items-center gap-2">
      {/* the screen's own name, for the heading; the sections are what aria-current says */}
      <h1 className="sr-only">{t(here === '/following' ? 'following.title' : 'updates.title')}</h1>
      <nav
        aria-label={t('updates.sections')}
        className="flex min-w-0 flex-wrap items-baseline gap-x-4 lg:gap-x-6"
      >
        {SECTIONS.map(({ to, key }) => {
          const open = to === here;
          return (
            <Link
              key={to}
              to={to}
              aria-current={open ? 'page' : undefined}
              className={cx(
                'inline-flex min-h-11 min-w-11 items-center justify-center whitespace-nowrap rounded-control no-underline',
                open
                  ? 'font-title text-title-2 font-semibold text-text large-text:text-title-3 lg:text-title-1'
                  : 'text-body text-text-muted hover:text-text lg:text-lead',
              )}
            >
              {t(key)}
            </Link>
          );
        })}
      </nav>
      <div className="ms-auto shrink-0 sm:hidden">
        <AccountMenu place="page" />
      </div>
    </div>
  );
}
