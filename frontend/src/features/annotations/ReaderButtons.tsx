import { Bookmark, NotebookPen } from 'lucide-react';
import { useT } from '../../i18n';
import { ChromeIconButton } from '../reader/ChromeControls';

/** The reader's own mark: the icon is filled, and the name changes, when the current position is bookmarked. */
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
      className={set ? '[&_svg]:fill-current' : undefined}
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
