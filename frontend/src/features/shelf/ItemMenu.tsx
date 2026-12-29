import { Ellipsis } from 'lucide-react';
import type { ReactNode } from 'react';
import { IconButton } from '../../components/IconButton';
import { Menu, type MenuItem } from '../../components/Menu';

export type MenuAction = Pick<MenuItem, 'key' | 'label' | 'onSelect' | 'danger'>;

/** The "⋯" row menu (DESIGN §7 Shelf): the shared Menu around an icon button. */
export function ItemMenu({
  label,
  actions,
  tipAtEnd,
}: {
  label: string;
  actions: MenuAction[];
  /** as in IconButton: for a button at the page's edge */
  tipAtEnd?: boolean;
}): ReactNode {
  return (
    <Menu
      items={actions}
      trigger={(props) => <IconButton label={label} icon={Ellipsis} tipAtEnd={tipAtEnd} {...props} />}
    />
  );
}
