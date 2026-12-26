import { Bookmark, NotebookPen } from 'lucide-react';
import { useT } from '../../i18n';
import { cx } from '../../lib/cx';
import { ChromeIconButton } from '../reader/ChromeControls';

/** The ribbon: filled in the chrome accent when the current position is bookmarked (icon + label, not colour only). */
export function BookmarkToggle({
  set,
  busy,
  onToggle,
  captioned = false,
}: {
  set: boolean;
  busy: boolean;
  onToggle: () => void;
  /** in the bottom bar, with its word under it */
  captioned?: boolean;
}) {
  const { t } = useT();
  return (
    <ChromeIconButton
      label={set ? t('annotations.bookmark.remove') : t('annotations.bookmark.add')}
      icon={Bookmark}
      caption={captioned ? t('reader.tool.bookmark') : undefined}
      disabled={busy}
      onClick={onToggle}
      className={cx(set && '[&_svg]:text-reader-chrome-accent [&_svg]:fill-current')}
    />
  );
}

export function AnnotationsButton({
  onClick,
  captioned = false,
}: {
  onClick: () => void;
  captioned?: boolean;
}) {
  const { t } = useT();
  return (
    <ChromeIconButton
      label={t('annotations.title')}
      icon={NotebookPen}
      caption={captioned ? t('reader.tool.marks') : undefined}
      onClick={onClick}
    />
  );
}
