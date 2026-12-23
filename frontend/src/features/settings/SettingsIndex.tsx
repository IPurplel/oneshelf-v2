import { ChevronRight } from 'lucide-react';
import { Link } from 'react-router';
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
}

const ROW =
  'relative flex min-h-14 items-center gap-3 px-1 text-body no-underline transition-colors duration-(--dur-fast) ease-standard hover:bg-surface-sunk';

/** The grouped list of settings sections: icon, name, one muted summary, a chevron at inline-end (DESIGN §7). */
export function SettingsIndex({ sections, currentId, showSummaries, summaries, isOwner }: IndexProps) {
  const { t } = useT();
  return (
    <nav aria-label={t('settingsNav.nav')} className="flex flex-col gap-6">
      {GROUPS.map((group) => {
        const rows = sections.filter((s) => s.group === group.id);
        if (rows.length === 0) return null;
        return (
          <section key={group.id} className="flex flex-col gap-1">
            <h2 className="px-1 text-title-3 font-semibold text-text-muted">{t(group.titleKey)}</h2>
            <ul className="flex flex-col divide-y divide-border border-y border-border">
              {rows.map(({ id, icon: Icon, titleKey }) => {
                const current = id === currentId;
                const summary = showSummaries ? summaries[id] : undefined;
                return (
                  <li key={id}>
                    <Link
                      to={`/settings/${id}`}
                      viewTransition
                      aria-current={current ? 'page' : undefined}
                      className={cx(ROW, current && 'bg-surface-sunk')}
                    >
                      {current ? (
                        <span aria-hidden="true" className="absolute inset-y-2 start-0 w-0.5 bg-accent" />
                      ) : null}
                      <Icon aria-hidden="true" size={20} strokeWidth={1.75} className="shrink-0" />
                      <span className="flex min-w-0 flex-1 flex-col">
                        <span className={cx('font-medium', current ? 'text-accent' : 'text-text')}>
                          {t(titleKey)}
                        </span>
                        {summary ? (
                          <span className="truncate text-small text-text-muted">
                            <bdi>{summary}</bdi>
                          </span>
                        ) : null}
                      </span>
                      <Chevron />
                    </Link>
                  </li>
                );
              })}
            </ul>
          </section>
        );
      })}
      <section className="flex flex-col gap-1">
        <h2 className="px-1 text-title-3 font-semibold text-text-muted">
          {t('settingsNav.group.shortcuts')}
        </h2>
        <ul className="flex flex-col divide-y divide-border border-y border-border">
          {SHORTCUTS.filter((s) => isOwner || !s.ownerOnly).map(({ to, icon: Icon, titleKey }) => (
            <li key={to}>
              <Link to={to} viewTransition className={ROW}>
                <Icon aria-hidden="true" size={20} strokeWidth={1.75} className="shrink-0" />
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
