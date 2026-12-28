import { screen, waitFor } from '@testing-library/react';
import { type ComponentProps, useLayoutEffect } from 'react';
import type { ProfileSettings } from '../../api/types';
import { member, mockApi, renderWithProviders, sessionFor } from '../../test';
import { listing, sources } from '../shelf/testdata';
import SearchScreen from './SearchScreen';

const drawn = vi.hoisted(() => new Map<string, number>());
/** how many books stood in the row when its first one appeared */
const firstRow = vi.hoisted(() => ({ books: 0 }));
vi.mock('../../components/BookTile', async (original) => {
  const { BookTile } = await original<typeof import('../../components/BookTile')>();
  return {
    BookTile: (props: ComponentProps<typeof BookTile>) => {
      drawn.set(props.title, (drawn.get(props.title) ?? 0) + 1);
      useLayoutEffect(() => {
        if (props.title === 'Book 0') firstRow.books = document.querySelectorAll('section ul > li').length;
      }, [props.title]);
      return <BookTile {...props} />;
    },
  };
});

const settings: ProfileSettings = {
  content_languages: ['en'],
  reader_pages: { mode: 'paged', direction: 'auto', fit: 'width', spread: 'auto' },
  reader_book: { theme: 'light', font: 'serif', font_scale: 1, line_height: 1.6, measure: 'normal' },
  auto_download: { next_units: 0 },
  discover_sources: null,
  content_filter: { mangadex: ['safe', 'suggestive'] },
};
const page = (source_id: string, titles: string[]) => ({
  source_id,
  query: 'x',
  page: 1,
  items: titles.map((title) => listing({ source_id, source_key: title, title })),
  next_page: null,
  resolved_from_url: false,
  hidden_by_filter: 0,
});

it("one source's answer does not draw the books of the others again", async () => {
  let release = () => {};
  const wait = new Promise<void>((resolve) => {
    release = resolve;
  });
  const [early, late] = sources as [(typeof sources)[number], (typeof sources)[number]];
  mockApi([
    { method: 'GET', path: '/api/sources', body: { items: [early, late] } },
    { method: 'GET', path: '/api/me/settings', body: settings },
    {
      method: 'GET',
      path: `/api/sources/${early.id}/search`,
      body: page(early.id, ['Early one', 'Early two']),
    },
    { method: 'GET', path: `/api/sources/${late.id}/search`, body: page(late.id, ['Late one']), wait },
  ]);
  renderWithProviders(<SearchScreen />, {
    route: '/search?q=zzz',
    path: '/search',
    session: sessionFor(member),
  });
  await screen.findAllByText('Early two');
  await screen.findByText(/1 of 2 sites/);
  const before = new Map(drawn);
  release();
  await screen.findAllByText('Late one');
  await waitFor(() => expect(screen.queryByText(/1 of 2 sites/)).toBeNull());
  for (const title of ['Early one', 'Early two']) expect(drawn.get(title)).toBe(before.get(title));
});

it('a long row appears with the books in sight and is complete right after', async () => {
  const [only] = sources as [(typeof sources)[number]];
  const titles = Array.from({ length: 40 }, (_, i) => `Book ${i}`);
  mockApi([
    { method: 'GET', path: '/api/sources', body: { items: [only] } },
    { method: 'GET', path: '/api/me/settings', body: settings },
    { method: 'GET', path: `/api/sources/${only.id}/search`, body: page(only.id, titles) },
  ]);
  renderWithProviders(<SearchScreen />, {
    route: '/search?q=zzz',
    path: '/search',
    session: sessionFor(member),
  });
  await screen.findAllByText('Book 39');
  expect(firstRow.books).toBe(9);
  expect(document.querySelectorAll('section ul > li')).toHaveLength(40);
});
