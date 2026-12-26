import { Ellipsis } from 'lucide-react';
import { type ReactNode, useState } from 'react';
import { IconButton } from '../../components/IconButton';
import { Menu, type MenuItem, type MenuTriggerProps } from '../../components/Menu';
import { useT } from '../../i18n';

export type MenuAction = Pick<MenuItem, 'key' | 'label' | 'onSelect' | 'danger'>;

/** The panel's width (Menu's default, w-56). */
const PANEL = 224;

/** The "⋯" row menu (DESIGN §7 Shelf): the shared Menu around an icon button. The panel lines up with the button's end,
 * except where that would take it off the screen (the ⋯ of the first column of a shelf on a phone). */
export function ItemMenu({ label, actions }: { label: string; actions: MenuAction[] }): ReactNode {
  const { dir } = useT();
  const [align, setAlign] = useState<'start' | 'end'>('end');
  const place = (button: HTMLElement) => {
    const { left, right } = button.getBoundingClientRect();
    const off = dir === 'rtl' ? left + PANEL > window.innerWidth : right - PANEL < 0;
    setAlign(off ? 'start' : 'end');
  };
  const trigger = (props: MenuTriggerProps) => (
    <IconButton
      label={label}
      icon={Ellipsis}
      {...props}
      onClick={(event) => {
        place(event.currentTarget);
        props.onClick();
      }}
      onKeyDown={(event) => {
        place(event.currentTarget);
        props.onKeyDown(event);
      }}
    />
  );
  return <Menu items={actions} align={align} trigger={trigger} />;
}
