import { Link, useLocation } from 'react-router';
import { useT } from '../../i18n';
import { cx } from '../../lib/cx';

/** `also`: a second path prefix that keeps the section current (smart shelves belong to Collections, DESIGN §7). */
const SECTIONS = [
  { to: '/shelf', key: 'shelfNav.shelf', exact: true, also: undefined },
  { to: '/shelf/collections', key: 'shelfNav.collections', exact: false, also: '/shelf/smart' },
  { to: '/shelf/history', key: 'shelfNav.history', exact: false, also: undefined },
] as const;

const under = (pathname: string, prefix: string) => pathname === prefix || pathname.startsWith(`${prefix}/`);

/** The open section is set as the screen's title, the others beside it. `quiet`: on the page of one collection or smart
 * shelf, whose own name is the title, all three are small and the open one is underlined in ink. */
const LOOK = {
  title: {
    nav: 'gap-x-4 max-[22.4375rem]:gap-x-1.5 lg:gap-x-6',
    open: 'font-title text-title-3 font-semibold text-text max-[22.4375rem]:text-lead sm:text-title-2 lg:text-title-1',
    other: 'text-body text-text-muted hover:text-text max-[22.4375rem]:text-small lg:text-lead',
  },
  quiet: {
    nav: 'gap-x-5',
    open: 'border-b-2 border-text text-body font-semibold text-text',
    other: 'border-b-2 border-transparent text-body text-text-muted hover:text-text',
  },
} as const;

/** P5-0: the three parts of the shelf area (DESIGN §7 "My shelf"): Shelf, Collections, History. */
export function ShelfSectionNav({ quiet = false }: { quiet?: boolean }) {
  const { t } = useT();
  const { pathname } = useLocation();
  const look = LOOK[quiet ? 'quiet' : 'title'];
  return (
    <nav aria-label={t('shelfNav.label')} className={cx('flex min-w-0 flex-wrap items-baseline', look.nav)}>
      {SECTIONS.map((s) => {
        const active =
          (s.exact ? pathname === s.to : under(pathname, s.to)) || (s.also ? under(pathname, s.also) : false);
        return (
          <Link
            key={s.to}
            to={s.to}
            aria-current={active ? 'page' : undefined}
            className={cx(
              'inline-flex min-h-11 min-w-11 large-text:min-w-0 items-center justify-center whitespace-nowrap no-underline',
              active ? look.open : look.other,
            )}
          >
            {t(s.key)}
          </Link>
        );
      })}
    </nav>
  );
}
