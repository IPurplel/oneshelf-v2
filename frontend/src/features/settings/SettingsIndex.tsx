import { ChevronRight } from 'lucide-react';
import { Link } from 'react-router';
import type { Profile } from '../../api/types';
import { Avatar } from '../../components/Avatar';
import { useT } from '../../i18n';
import { cx } from '../../lib/cx';
import { GROUPS, type SettingsSection, SHORTCUTS } from './sections';
import type { Summaries } from './useSettingsSummaries';

interface IndexProps {
  sections: readonly SettingsSection[];
  /** desktop: the open section; its row carries the accent rule and aria-current */
  currentId?: string;
  /** desktop hides the summary lines */
  showSummaries: boolean;
  summaries: Summaries;
  isOwner: boolean;
  /** phone: the hub starts with the person, as the way into My profile */
  person?: Profile | undefined;
}

const ROW =
  'relative flex items-center gap-3 text-body no-underline transition-colors duration-(--dur-fast) ease-standard hover:bg-fill';
const HEADING = 'px-2 text-small font-semibold text-text-muted';

/** The grouped list of settings sections. Phone: icon, name, the current value at the row's end, a chevron, 56 px.
 * Desktop: the index column of the two panes (DESIGN §7). */
export function SettingsIndex({
  sections,
  currentId,
  showSummaries,
  summaries,
  isOwner,
  person,
}: IndexProps) {
  const { t } = useT();
  // the phone hub is a list of rows with rules between them; the desktop index is a quiet column of names
  const list = cx('m-0 flex list-none flex-col p-0', showSummaries && 'divide-y divide-border');
  const row = cx(ROW, showSummaries ? 'min-h-14 px-2' : 'min-h-11 rounded-control px-3');
  const headed = person ? sections.filter((s) => s.id !== 'profile') : sections;
  return (
    <nav aria-label={t('settingsNav.nav')} className="flex flex-col gap-6">
      {person ? (
        <Link to="/settings/profile" viewTransition className={cx(ROW, 'gap-4 rounded-control px-2 py-2')}>
          <Avatar profile={person} size="lg" />
          <span className="flex min-w-0 flex-1 flex-col">
            {/* said first, shown under the name */}
            <span className="order-2 truncate text-small text-text-muted">{summaries.profile}</span>
            <bdi className="truncate font-read text-title-1 font-semibold">{person.name}</bdi>
          </span>
          <Chevron />
        </Link>
      ) : null}
      {GROUPS.map((group) => {
        const rows = headed.filter((s) => s.group === group.id);
        if (rows.length === 0) return null;
        return (
          <section key={group.id} className="flex flex-col gap-1">
            <h2 className={HEADING}>{t(group.titleKey)}</h2>
            <ul className={list}>
              {rows.map(({ id, icon: Icon, titleKey }) => {
                const current = id === currentId;
                const summary = showSummaries ? summaries[id] : undefined;
                return (
                  <li key={id}>
                    <Link
                      to={`/settings/${id}`}
                      viewTransition
                      aria-current={current ? 'page' : undefined}
                      className={cx(row, current && 'bg-fill')}
                    >
                      {current ? (
                        <span aria-hidden="true" className="absolute inset-y-2 start-0 w-0.5 bg-accent" />
                      ) : null}
                      <Icon
                        aria-hidden="true"
                        size={20}
                        strokeWidth={1.75}
                        className="shrink-0 text-text-muted"
                      />
                      <span
                        className={cx('min-w-0 flex-1 font-medium', current ? 'text-accent' : 'text-text')}
                      >
                        {t(titleKey)}
                      </span>
                      {summary ? (
                        <span
                          dir="auto"
                          className="os-title max-w-[50%] shrink-0 truncate text-small text-text-muted"
                        >
                          {summary}
                        </span>
                      ) : null}
                      {showSummaries ? <Chevron /> : null}
                    </Link>
                  </li>
                );
              })}
            </ul>
          </section>
        );
      })}
      <section className="flex flex-col gap-1">
        <h2 className={HEADING}>{t('settingsNav.group.shortcuts')}</h2>
        <ul className={list}>
          {SHORTCUTS.filter((s) => isOwner || !s.ownerOnly).map(({ to, icon: Icon, titleKey }) => (
            <li key={to}>
              <Link to={to} viewTransition className={row}>
                <Icon aria-hidden="true" size={20} strokeWidth={1.75} className="shrink-0 text-text-muted" />
                <span className="min-w-0 flex-1 font-medium">{t(titleKey)}</span>
                <Chevron />
              </Link>
            </li>
          ))}
        </ul>
      </section>
    </nav>
  );
}

/** Points to inline-end: right in LTR, mirrored to the left in RTL. */
function Chevron() {
  return (
    <ChevronRight
      aria-hidden="true"
      size={18}
      strokeWidth={1.75}
      className="shrink-0 text-text-muted rtl:-scale-x-100"
    />
  );
}
