import { Highlighter, PencilLine } from 'lucide-react';
import type { Bookmark, Highlight, Locator } from '../../api/types';
import { Button } from '../../components/Button';
import { ErrorState } from '../../components/ErrorState';
import { Sheet } from '../../components/Sheet';
import { useT } from '../../i18n';
import { useMediaQuery } from '../reader/useMediaQuery';
import { AnnotationList } from './AnnotationList';
import type { AnnotationMutations } from './annotationsApi';

interface SheetProps {
  open: boolean;
  onClose: () => void;
  bookmarks: Bookmark[];
  highlights: Highlight[];
  mutations: AnnotationMutations;
  unplaced?: ReadonlySet<string>;
  onJump: (target: { locator: Locator; highlightId?: string }) => void;
  /** pages only: whole-page highlight, and the pointer-drawing mode */
  onHighlightPage?: () => void;
  drawing?: boolean;
  onToggleDraw?: () => void;
}

/** This chapter's bookmarks and highlights (DESIGN §7 Reader). Jump on select; the page actions live here too. */
export function AnnotationsSheet({
  open,
  onClose,
  bookmarks,
  highlights,
  mutations,
  unplaced,
  onJump,
  onHighlightPage,
  drawing,
  onToggleDraw,
}: SheetProps) {
  const { t } = useT();
  const empty = bookmarks.length === 0 && highlights.length === 0;
  const pointerFine = useMediaQuery('(pointer: fine)');
  const canDraw = onToggleDraw && pointerFine;
  return (
    <Sheet open={open} onClose={onClose} title={t('annotations.title')}>
      {/* the margin and padding keep a focus ring at the list's edge from being cut off */}
      <div className="-m-1 flex max-h-[60dvh] flex-col gap-4 overflow-y-auto p-1">
        {onHighlightPage || onToggleDraw ? (
          <div className="flex flex-wrap gap-2">
            {onHighlightPage ? (
              <Button
                icon={Highlighter}
                onClick={() => {
                  onHighlightPage();
                  onClose();
                }}
              >
                {t('annotations.page.highlight')}
              </Button>
            ) : null}
            {canDraw ? (
              <Button
                icon={PencilLine}
                onClick={() => {
                  onToggleDraw?.();
                  onClose();
                }}
              >
                {drawing ? t('annotations.page.drawStop') : t('annotations.page.draw')}
              </Button>
            ) : null}
          </div>
        ) : null}
        {mutations.error ? <ErrorState error={mutations.error} /> : null}
        {empty ? (
          <p className="text-body text-text-muted">{t('annotations.empty.unit')}</p>
        ) : (
          <AnnotationList
            bookmarks={bookmarks}
            highlights={highlights}
            mutations={mutations}
            unplaced={unplaced}
            onJump={(target) => {
              onClose();
              onJump(target);
            }}
          />
        )}
      </div>
    </Sheet>
  );
}
