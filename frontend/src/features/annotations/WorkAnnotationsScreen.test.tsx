import { screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it } from 'vitest';
import type { WorkAnnotations } from '../../api/types';
import { mockApi, problem, renderWithProviders } from '../../test';
import { axeViolations } from '../../test/axe';
import { unit } from '../reader/readerFixtures';
import { atParam } from './anchors';
import { bookmarkRow, highlightRow } from './testSupport';
import WorkAnnotationsScreen from './WorkAnnotationsScreen';

const data = (): WorkAnnotations => ({
  work_id: 'w1',
  groups: [
    {
      unit: unit('u1', '12', 'الحبر الأول'),
      bookmarks: [bookmarkRow('b1', { type: 'pages', page_index: 4, page_count: 18 }, 'the cliff')],
      highlights: [
        highlightRow(
          'h1',
          {
            type: 'epub_text',
            spine_index: 1,
            spine_count: 4,
            start: 0,
            end: 11,
            exact: 'بسم الله الرحمن',
            prefix: '',
            suffix: '',
            sanitizer_version: 1,
          },
          'first line',
        ),
      ],
    },
    {
      unit: unit('u2', '13'),
      bookmarks: [],
      highlights: [
        {
          ...highlightRow('h2', {
            type: 'page_region',
            page_index: 2,
            page_count: 20,
            x: 0,
            y: 0,
            w: 1,
            h: 1,
          }),
          unit_id: 'u2',
        },
      ],
    },
  ],
});

const open = (language: 'ar' | 'en' = 'en') =>
  renderWithProviders(<WorkAnnotationsScreen />, {
    route: '/works/w1/annotations',
    path: '/works/:workId/annotations',
    language,
  });

describe('WorkAnnotationsScreen', () => {
  it('lists groups per unit with quotes, labels and notes, and Open links into the reader', async () => {
    mockApi([{ method: 'GET', path: '/api/works/w1/annotations', body: data() }]);
    open();
    expect(
      await screen.findByRole('heading', { name: 'Bookmarks and highlights', level: 1 }),
    ).toBeInTheDocument();
    expect(await screen.findByRole('heading', { name: /Ch\. 12/ })).toBeInTheDocument();
    expect(screen.getByRole('heading', { name: 'Ch. 13' })).toBeInTheDocument();
    expect(screen.getByText('the cliff')).toBeInTheDocument();
    expect(screen.getByText('بسم الله الرحمن')).toBeInTheDocument();
    expect(screen.getByText('first line')).toBeInTheDocument();
    const links = screen.getAllByRole('link', { name: /Open/ });
    const hrefs = links.map((l) => l.getAttribute('href'));
    expect(hrefs).toContain(`/read/u1?at=${atParam({ type: 'pages', page_index: 4, page_count: 18 })}`);
    expect(hrefs).toContain(`/read/u2?at=${atParam({ type: 'pages', page_index: 2, page_count: 20 })}`);
  });

  it('says so when there is nothing yet', async () => {
    mockApi([{ method: 'GET', path: '/api/works/w1/annotations', body: { work_id: 'w1', groups: [] } }]);
    open();
    expect(await screen.findByText('No bookmarks or highlights yet.')).toBeInTheDocument();
    // and how to make the first one
    expect(screen.getByText(/show the controls and press Bookmark/)).toBeInTheDocument();
  });

  it('edits a highlight note and deletes a bookmark', async () => {
    const api = mockApi([
      { method: 'GET', path: '/api/works/w1/annotations', body: data() },
      { method: 'PATCH', path: '/api/highlights/h1', body: data().groups[0]?.highlights[0] },
      { method: 'DELETE', path: '/api/bookmarks/b1', status: 204 },
    ]);
    open();
    await screen.findByText('first line');
    await userEvent.click(screen.getAllByRole('button', { name: 'Edit note' })[0] as HTMLElement);
    const field = screen.getByLabelText('Note');
    await userEvent.clear(field);
    await userEvent.type(field, 'second thought');
    await userEvent.click(screen.getByRole('button', { name: 'Save' }));
    await waitFor(() =>
      expect(api.calls.find((c) => c.method === 'PATCH')?.body).toEqual({ note: 'second thought' }),
    );
    await userEvent.click(screen.getByRole('button', { name: 'Delete bookmark' }));
    await userEvent.click(within(await screen.findByRole('dialog')).getByRole('button', { name: 'Delete' }));
    await waitFor(() =>
      expect(api.calls.some((c) => c.method === 'DELETE' && c.path === '/api/bookmarks/b1')).toBe(true),
    );
  });

  it('asks before deleting a highlight that has a note, and keeps it on cancel', async () => {
    const api = mockApi([
      { method: 'GET', path: '/api/works/w1/annotations', body: data() },
      { method: 'DELETE', path: '/api/highlights/h1', status: 204 },
    ]);
    open();
    await screen.findByText('first line');
    await userEvent.click(screen.getAllByRole('button', { name: 'Delete highlight' })[0] as HTMLElement);
    const dialog = await screen.findByRole('dialog');
    expect(api.calls.some((c) => c.method === 'DELETE')).toBe(false);
    await userEvent.click(within(dialog).getByRole('button', { name: 'Keep it' }));
    expect(api.calls.some((c) => c.method === 'DELETE')).toBe(false);
    await userEvent.click(screen.getAllByRole('button', { name: 'Delete highlight' })[0] as HTMLElement);
    await userEvent.click(within(await screen.findByRole('dialog')).getByRole('button', { name: 'Delete' }));
    await waitFor(() =>
      expect(api.calls.some((c) => c.method === 'DELETE' && c.path === '/api/highlights/h1')).toBe(true),
    );
  });

  it('works in Arabic and is axe green', async () => {
    mockApi([{ method: 'GET', path: '/api/works/w1/annotations', body: data() }]);
    const { container } = open('ar');
    expect(await screen.findByRole('heading', { name: 'العلامات والتمييزات', level: 1 })).toBeInTheDocument();
    await within(container).findByText('the cliff');
    expect(await axeViolations(container)).toEqual([]);
  });

  it('keeps the edited note open when saving it fails', async () => {
    mockApi([
      { method: 'GET', path: '/api/works/w1/annotations', body: data() },
      { method: 'PATCH', path: '/api/highlights/h1', status: 503, body: problem('INTERNAL', 503) },
    ]);
    open();
    await screen.findByText('first line');
    await userEvent.click(screen.getAllByRole('button', { name: 'Edit note' })[0] as HTMLElement);
    const field = screen.getByLabelText('Note');
    await userEvent.clear(field);
    await userEvent.type(field, 'second thought');
    await userEvent.click(screen.getByRole('button', { name: 'Save' }));
    expect(await screen.findByRole('alert')).toBeInTheDocument();
    expect(screen.getByLabelText('Note')).toHaveValue('second thought');
  });
});
