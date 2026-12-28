import type { ReactNode } from 'react';
import { AccountMenu } from '../../app/AccountMenu';
import { useT } from '../../i18n';
import { ShelfSectionNav } from '../organise/ShelfSectionNav';

/** The one title line of the shelf, the collections and the history: the sections as the title, then the screen's own
 * buttons and, on a phone, the avatar. The page's heading stays "My shelf"; the section is what aria-current says. */
export function ShelfHeader({ actions }: { actions?: ReactNode }) {
  const { t } = useT();
  return (
    <div className="flex min-h-11 flex-wrap items-center gap-x-2 max-[22.4375rem]:gap-x-0">
      <h1 className="sr-only">{t('shelf.title')}</h1>
      <ShelfSectionNav />
      {/* the avatar leans into the page's padding, so the line holds at 320 px */}
      <div className="ms-auto flex shrink-0 items-center max-sm:-me-1.5 sm:gap-1 lg:gap-2">
        {actions}
        <div className="sm:hidden">
          <AccountMenu place="page" />
        </div>
      </div>
    </div>
  );
}
