import { screen } from '@testing-library/react';
import WorkAnnotationsScreen from '../features/annotations/WorkAnnotationsScreen';
import CollectionScreen from '../features/collections/CollectionScreen';
import CollectionsScreen from '../features/collections/CollectionsScreen';
import HistoryScreen from '../features/history/HistoryScreen';
import NoteScreen from '../features/organise/NoteScreen';
import SmartShelfScreen from '../features/smart/SmartShelfScreen';
import { renderWithProviders } from '../test';
import { routes } from './routes';

const screens = () => routes.flatMap((r) => r.children ?? []);
const shellChildren = () =>
  screens().find((r) => r.children?.some((c) => c.path === 'shelf'))?.children ?? [];

describe('phase-5 routes (P5-0)', () => {
  it('serves the organise screens inside the shell, under /shelf and the work page', () => {
    const paths = shellChildren().map((c) => c.path);
    for (const p of [
      'shelf/collections',
      'shelf/collections/:collectionId',
      'shelf/smart/:shelfId',
      'shelf/history',
      'works/:workId/annotations',
      'works/:workId/note',
    ]) {
      expect(paths).toContain(p);
    }
  });

  it.each([
    [CollectionsScreen, 'Collections', 'المجموعات'],
    [CollectionScreen, 'Collections', 'المجموعات'],
    [SmartShelfScreen, 'Smart shelves', 'الرفوف الذكية'],
    [HistoryScreen, 'Reading history', 'سجل القراءة'],
    [WorkAnnotationsScreen, 'Bookmarks and highlights', 'العلامات والتمييزات'],
    [NoteScreen, 'Note', 'ملاحظة'],
  ])('the stub screen has its title in both languages', (Screen, en, ar) => {
    const view = renderWithProviders(<Screen />, { language: 'en' });
    expect(screen.getByRole('heading', { level: 1, name: en })).toBeInTheDocument();
    view.unmount();
    renderWithProviders(<Screen />, { language: 'ar' });
    expect(screen.getByRole('heading', { level: 1, name: ar })).toBeInTheDocument();
  });
});
