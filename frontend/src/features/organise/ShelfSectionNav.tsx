import { NavLink } from 'react-router';
import { useT } from '../../i18n';
import { cx } from '../../lib/cx';

const SECTIONS = [
  { to: '/shelf', key: 'shelfNav.shelf', end: true },
  { to: '/shelf/collections', key: 'shelfNav.collections', end: false },
  { to: '/shelf/history', key: 'shelfNav.history', end: false },
] as const;

/** P5-0: text tabs at the top of the shelf area (DESIGN §7 "Shelf"): Shelf · Collections · History. */
export function ShelfSectionNav() {
  const { t } = useT();
  return (
    <nav aria-label={t('shelfNav.label')} className="-mx-1 flex gap-1 overflow-x-auto border-b border-border">
      {SECTIONS.map((s) => (
        <NavLink
          key={s.to}
          to={s.to}
          end={s.end}
          className={({ isActive }) =>
            cx(
              'inline-flex min-h-11 items-center whitespace-nowrap border-b-2 px-3 no-underline',
              isActive ? 'border-text font-medium text-text' : 'border-transparent text-text-muted',
            )
          }
        >
          {t(s.key)}
        </NavLink>
      ))}
    </nav>
  );
}
