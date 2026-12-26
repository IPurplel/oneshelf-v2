import { type MouseEvent, useState } from 'react';
import type { ContinueItem } from '../../api/types';
import type { useT } from '../../i18n';

type T = ReturnType<typeof useT>['t'];

/** The unit a Continue item opens: the saved one, or the next one once it is read. Without one, the work's page. */
export const continueTarget = (item: ContinueItem): string => {
  if (item.state !== 'read') return `/read/${item.unit.id}`;
  return item.next_unit_id ? `/read/${item.next_unit_id}` : `/works/${item.work.id}`;
};

/** «التالي: الفصل 6»: which chapter comes next, by number when it has one. */
export const nextLabel = (item: ContinueItem, t: T): string =>
  item.next_unit?.number
    ? t('home.continue.nextChapter', { chapter: item.next_unit.number })
    : t('home.continue.next');

/** The saved chapter in words; empty when a book's unit only repeats the work's title. */
export const chapterLabel = (item: ContinueItem, t: T): string => {
  if (item.unit.number) return t('home.continue.chapter', { chapter: item.unit.number });
  return item.unit.title && item.unit.title !== item.work.title ? item.unit.title : '';
};

/** The shared cover (DESIGN §6.1): named only while its item is being opened, so a page never has two. A click that
 * opens a new tab leaves no name behind. */
export function useOpeningCover(): {
  cover: { transitionName?: string };
  onClick: (event: MouseEvent) => void;
} {
  const [opening, setOpening] = useState(false);
  return {
    cover: opening ? { transitionName: 'os-cover' } : {},
    onClick: (event) => {
      if (event.button === 0 && !(event.metaKey || event.ctrlKey || event.shiftKey || event.altKey))
        setOpening(true);
    },
  };
}
