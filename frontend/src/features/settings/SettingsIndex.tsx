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
  /** desktop: the open section; its row carries the ribbon and aria-current */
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
/** small text is Plex, not the title face the element would take */
const HEADING = 'font-ui text-small font-semibold text-text-muted [font-feature-settings:normal]';

/** The grouped list of settings sections. Phone: the person, then icon, name, the current value at the row's end and a
 * chevron, 56 px. Desktop: the index column of the two panes; the ribbon marks the open section (DESIGN §1, §7). */
export function SettingsIndex({
  sections,
  currentId,
  showSummaries,
  summaries,
  isOwner,
  person,
}: IndexProps) {
  const { t } = useT();
  // the phone hub is a list of rows with rules between them; the desktop index is a quiet column of names whose rows
  // reach into the page's margin, so the ribbon has its room and the icons keep to the title's edge
  const list = cx('m-0 flex list-none flex-col p-0', showSummaries && 'divide-y divide-border');
  const row = cx(
    ROW,
    showSummaries ? 'min-h-14 large-text:flex-wrap large-text:py-2' : '-mx-4 min-h-11 rounded-control px-4',
  );
  const headed = person ? sections.filter((s) => s.id !== 'profile') : sections;
  return (
    <nav aria-label={t('settingsNav.nav')} className="flex flex-col gap-6">
      {person ? (
        <Link
          to="/settings/profile"
          viewTransition
          className={cx(ROW, 'flex-wrap gap-4 rounded-control py-2')}
        >
          <Avatar profile={person} size="lg" />
          {/* under the picture when the screen is too narrow to hold a name beside it without breaking words */}
          <span className="flex min-w-[min(12rem,100%)] flex-1 flex-col">
            {/* said first, shown under the name */}
            <span className="order-2 truncate text-small text-text-muted">{summaries.profile}</span>
            <span dir="auto" className="os-title font-title text-title-2 font-semibold">
              {person.name}
            </span>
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
                const quiet = !showSummaries && !current;
                return (
                  <li key={id}>
                    <Link
                      to={`/settings/${id}`}
                      viewTransition
                      aria-current={current ? 'page' : undefined}
                      className={cx(row, quiet && 'text-text-muted hover:text-text')}
                    >
                      {current ? (
                        <span
                          aria-hidden="true"
                          className="os-ribbon-side absolute inset-y-0 start-0 my-auto"
                        />
                      ) : null}
                      <Icon
                        aria-hidden="true"
                        size={20}
                        strokeWidth={1.75}
                        className={cx('shrink-0', current ? 'text-text' : 'text-text-muted')}
                      />
                      <span className="min-w-0 flex-1 font-medium">{t(titleKey)}</span>
                      {summary ? (
                        <span
                          dir="auto"
                          className="os-title max-w-[50%] shrink-0 truncate text-small text-text-muted large-text:order-last large-text:max-w-full"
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
              <Link
                to={to}
                viewTransition
                className={cx(row, !showSummaries && 'text-text-muted hover:text-text')}
              >
                <Icon aria-hidden="true" size={20} strokeWidth={1.75} className="shrink-0 text-text-muted" />
                <span className="min-w-0 flex-1 font-medium">{t(titleKey)}</span>
                {showSummaries ? <Chevron /> : null}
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
