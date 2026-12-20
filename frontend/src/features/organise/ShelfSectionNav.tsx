import { Link, useLocation } from 'react-router';
import { useT } from '../../i18n';
import { cx } from '../../lib/cx';

/** `also`: a second path prefix that keeps the tab current (smart shelves belong to Collections, DESIGN §7). */
const SECTIONS = [
  { to: '/shelf', key: 'shelfNav.shelf', exact: true, also: undefined },
  { to: '/shelf/collections', key: 'shelfNav.collections', exact: false, also: '/shelf/smart' },
  { to: '/shelf/history', key: 'shelfNav.history', exact: false, also: undefined },
] as const;

const under = (pathname: string, prefix: string) => pathname === prefix || pathname.startsWith(`${prefix}/`);

/** P5-0: text tabs at the top of the shelf area (DESIGN §7 "Shelf"): Shelf · Collections · History. */
export function ShelfSectionNav() {
  const { t } = useT();
  const { pathname } = useLocation();
  return (
    <nav aria-label={t('shelfNav.label')} className="-mx-1 flex gap-1 overflow-x-auto border-b border-border">
      {SECTIONS.map((s) => {
        const active =
          (s.exact ? pathname === s.to : under(pathname, s.to)) || (s.also ? under(pathname, s.also) : false);
        return (
          <Link
            key={s.to}
            to={s.to}
            aria-current={active ? 'page' : undefined}
            className={cx(
              'inline-flex min-h-11 items-center whitespace-nowrap border-b-2 px-3 no-underline',
              active ? 'border-text font-medium text-text' : 'border-transparent text-text-muted',
            )}
          >
            {t(s.key)}
          </Link>
        );
      })}
    </nav>
  );
}
