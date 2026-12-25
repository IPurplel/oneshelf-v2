import { screen, within } from '@testing-library/react';
import type { SourceInfo } from '../../api/types';
import { mockApi, owner, renderWithProviders, sessionFor } from '../../test';
import { FakeImage } from '../../test/fakeImage';
import { listing, sources } from '../shelf/testdata';
import { HomeStage } from './HomeStage';

const mount = (covers: Record<string, string[]>) => {
  mockApi(
    Object.entries(covers).map(([id, list]) => ({
      method: 'GET',
      path: `/api/sources/${id}/latest`,
      body: LATEST(id, list),
    })),
  );
  return renderWithProviders(
    <HomeStage
      sources={Object.keys(covers).map((id) => ({ ...sources[0], id, name: id }) as SourceInfo)}
      ready
    />,
    { route: '/', path: '/', language: 'en', session: sessionFor(owner) },
  );
};
const LATEST = (id: string, covers: string[]) => ({
  source_id: id,
  query: '',
  page: 1,
  items: covers.map((c) =>
    listing({ source_id: id, source_key: c, title: c, content_rating: null, cover_id: `c-${c}` }),
  ),
  next_page: null,
  resolved_from_url: false,
  hidden_by_filter: 0,
});

beforeEach(() => vi.stubGlobal('Image', FakeImage));
afterEach(() => vi.unstubAllGlobals());

describe('HomeStage', () => {
  it('opens on a cover with enough pixels; a small one waits for its turn', async () => {
    mount({ small: ['tiny-175'], large: ['big-600'] });
    expect(await screen.findByText('1 of 2')).toBeInTheDocument();
    const stage = screen.getByRole('region', { name: 'Picks from your sites' });
    expect(within(stage).getByRole('heading', { level: 3, name: 'big-600' })).toBeInTheDocument();
    expect(within(stage).getByRole('button', { name: /^Show .*tiny-175/ })).toBeInTheDocument();
  });

  it('shows small covers when there is nothing better', async () => {
    mount({ small: ['tiny-175'] });
    expect(await screen.findByRole('heading', { level: 3, name: 'tiny-175' })).toBeInTheDocument();
  });
});
