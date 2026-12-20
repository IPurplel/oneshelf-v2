import { Bookmark, NotebookPen } from 'lucide-react';
import { useT } from '../../i18n';
import { cx } from '../../lib/cx';
import { ChromeIconButton } from '../reader/ChromeControls';

/** The ribbon: filled in the chrome accent when the current position is bookmarked (icon + label, not colour only). */
export function BookmarkToggle({
  set,
  busy,
  onToggle,
}: {
  set: boolean;
  busy: boolean;
  onToggle: () => void;
}) {
  const { t } = useT();
  return (
    <ChromeIconButton
      label={set ? t('annotations.bookmark.remove') : t('annotations.bookmark.add')}
      icon={Bookmark}
      disabled={busy}
      onClick={onToggle}
      className={cx(set && '[&_svg]:text-reader-chrome-accent [&_svg]:fill-current')}
    />
  );
}

export function AnnotationsButton({ onClick }: { onClick: () => void }) {
  const { t } = useT();
  return <ChromeIconButton label={t('annotations.title')} icon={NotebookPen} onClick={onClick} />;
}
