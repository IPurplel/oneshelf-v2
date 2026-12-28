import type { ReactNode } from 'react';
import { AccountMenu } from '../app/AccountMenu';
import { cx } from '../lib/cx';

/** The first line of a screen: its title, then its own buttons. `account` (a main destination) adds the avatar on phones,
 * where no bar carries it. */
export function PageHeader({
  title,
  actions,
  account = false,
  className,
}: {
  title: ReactNode;
  actions?: ReactNode;
  account?: boolean;
  className?: string;
}) {
  return (
    <div className={cx('flex min-h-11 items-center gap-2 large-text:flex-wrap', className)}>
      <h1 className="min-w-0 flex-1 text-title-2 font-semibold large-text:flex-auto large-text:text-title-3 lg:text-title-1">
        {title}
      </h1>
      {actions}
      {account ? (
        <div className="sm:hidden">
          <AccountMenu place="page" />
        </div>
      ) : null}
    </div>
  );
}
