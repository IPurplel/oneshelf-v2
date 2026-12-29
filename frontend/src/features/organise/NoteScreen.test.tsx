import { act, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { keys } from '../../api/keys';
import type { Note } from '../../api/types';
import { member, mockApi, problem, renderWithProviders, sessionFor } from '../../test';
import { axeViolations } from '../../test/axe';
import { workDetail } from '../shelf/testdata';
import NoteScreen from './NoteScreen';

const at = '2026-12-19T07:00:00Z';
const note = (text: string, revision: number): Note => ({ work_id: 'w-op', text, revision, updated_at: at });

function api(current: Note, extra: object[] = []) {
  return mockApi([
    { method: 'GET', path: '/api/works/w-op', body: workDetail() },
    { method: 'GET', path: '/api/works/w-op/note', body: current },
    ...(extra as never[]),
  ]);
}
const mount = (language: 'ar' | 'en' = 'en') =>
  renderWithProviders(<NoteScreen />, {
    language,
    session: sessionFor(member),
    route: '/works/w-op/note',
    path: '/works/:workId/note',
  });

describe('NoteScreen', () => {
  it('note saves with the base revision', async () => {
    const m = api(note('first', 3), [
      {
        method: 'PUT',
        path: '/api/works/w-op/note',
        handler: ({ body }: { body: { text: string } }) => ({ body: note(body.text, 4) }),
      },
    ]);
    mount();
    const field = await screen.findByLabelText('Your note');
    expect(field).toHaveValue('first');
    await userEvent.clear(field);
    await userEvent.type(field, 'second');
    await userEvent.click(screen.getByRole('button', { name: 'Save' }));
    await waitFor(() => expect(m.calls.some((c) => c.method === 'PUT')).toBe(true));
    expect(m.calls.find((c) => c.method === 'PUT')?.body).toEqual({ text: 'second', base_revision: 3 });
    expect(await screen.findByText('Saved')).toBeInTheDocument();
  });

  it('disables Save until the text changes', async () => {
    api(note('first', 3));
    mount();
    await screen.findByLabelText('Your note');
    expect(screen.getByRole('button', { name: 'Save' })).toBeDisabled();
  });

  it('note conflict offers both versions', async () => {
    let puts = 0;
    const m = mockApi([
      { method: 'GET', path: '/api/works/w-op', body: workDetail() },
      {
        method: 'GET',
        path: '/api/works/w-op/note',
        handler: () => ({ body: puts === 0 ? note('base', 1) : note('from the tablet', 2) }),
      },
      {
        method: 'PUT',
        path: '/api/works/w-op/note',
        handler: ({ body: raw }: { body: unknown }) => {
          const body = raw as { text: string; base_revision: number };
          puts += 1;
          return body.base_revision === 1
            ? { status: 409, body: problem('EDIT_CONFLICT', 409) }
            : { body: note(body.text, 3) };
        },
      },
    ]);
    mount();
    const field = await screen.findByLabelText('Your note');
    await userEvent.clear(field);
    await userEvent.type(field, 'from the phone');
    await userEvent.click(screen.getByRole('button', { name: 'Save' }));
    const dialog = await screen.findByRole('dialog');
    expect(dialog).toHaveTextContent('from the tablet');
    // keep mine: resaves on top of the newer revision
    await userEvent.click(screen.getByRole('button', { name: 'Keep mine' }));
    await waitFor(() => expect(m.calls.filter((c) => c.method === 'PUT')).toHaveLength(2));
    expect(m.calls.filter((c) => c.method === 'PUT')[1]?.body).toEqual({
      text: 'from the phone',
      base_revision: 2,
    });
  });

  it('loading the newer note keeps the draft in a copy field', async () => {
    let puts = 0;
    // the refetch after the conflict answers with the newer note
    mockApi([
      { method: 'GET', path: '/api/works/w-op', body: workDetail() },
      {
        method: 'GET',
        path: '/api/works/w-op/note',
        handler: () => ({ body: puts ? note('newer', 2) : note('base', 1) }),
      },
      {
        method: 'PUT',
        path: '/api/works/w-op/note',
        handler: () => {
          puts += 1;
          return { status: 409, body: problem('EDIT_CONFLICT', 409) };
        },
      },
    ]);
    mount();
    const field = await screen.findByLabelText('Your note');
    await userEvent.clear(field);
    await userEvent.type(field, 'mine');
    await userEvent.click(screen.getByRole('button', { name: 'Save' }));
    await userEvent.click(await screen.findByRole('button', { name: 'Load the newer note' }));
    await waitFor(() => expect(screen.getByLabelText('Your note')).toHaveValue('newer'));
    expect(screen.getByLabelText('Your unsaved text (copy it if you need it)')).toHaveValue('mine');
  });

  it('guards leaving while the copy field holds unsaved text', async () => {
    let puts = 0;
    mockApi([
      { method: 'GET', path: '/api/works/w-op', body: workDetail() },
      {
        method: 'GET',
        path: '/api/works/w-op/note',
        handler: () => ({ body: puts ? note('newer', 2) : note('base', 1) }),
      },
      {
        method: 'PUT',
        path: '/api/works/w-op/note',
        handler: () => {
          puts += 1;
          return { status: 409, body: problem('EDIT_CONFLICT', 409) };
        },
      },
    ]);
    mount();
    const field = await screen.findByLabelText('Your note');
    await userEvent.clear(field);
    await userEvent.type(field, 'mine');
    await userEvent.click(screen.getByRole('button', { name: 'Save' }));
    await userEvent.click(await screen.findByRole('button', { name: 'Load the newer note' }));
    await screen.findByLabelText('Your unsaved text (copy it if you need it)');
    const leave = new Event('beforeunload', { cancelable: true });
    window.dispatchEvent(leave);
    expect(leave.defaultPrevented).toBe(true);
  });

  it('asks before leaving with unsaved changes', async () => {
    api(note('first', 3));
    mount();
    const field = await screen.findByLabelText('Your note');
    await userEvent.type(field, ' more');
    expect(screen.getByRole('button', { name: 'Save' })).toBeEnabled();
    const dirty = new Event('beforeunload', { cancelable: true });
    window.dispatchEvent(dirty);
    expect(dirty.defaultPrevented).toBe(true);
  });

  it.each(['en', 'ar'] as const)('passes axe (%s)', async (language) => {
    api(note('first', 3));
    const { container } = mount(language);
    await screen.findByDisplayValue('first');
    expect(await axeViolations(container)).toEqual([]);
  });

  it('shows newer text that arrives before anything was typed, and does not call it unsaved', async () => {
    let answer = note('old', 1);
    const m = mockApi([
      { method: 'GET', path: '/api/works/w-op', body: workDetail() },
      { method: 'GET', path: '/api/works/w-op/note', handler: () => ({ body: answer }) },
      {
        method: 'PUT',
        path: '/api/works/w-op/note',
        handler: ({ body }: { body: unknown }) => ({ body: note((body as { text: string }).text, 6) }),
      },
    ]);
    const { queryClient } = mount();
    const field = await screen.findByLabelText('Your note');
    expect(field).toHaveValue('old');
    answer = note('from the tablet', 5);
    await act(() => queryClient.invalidateQueries({ queryKey: keys.note('w-op') }));
    await waitFor(() => expect(field).toHaveValue('from the tablet'));
    expect(screen.getByRole('button', { name: 'Save' })).toBeDisabled();
    await userEvent.type(field, '!');
    await userEvent.click(screen.getByRole('button', { name: 'Save' }));
    await waitFor(() =>
      expect(m.calls.find((c) => c.method === 'PUT')?.body).toEqual({
        text: 'from the tablet!',
        base_revision: 5,
      }),
    );
  });

  it('counts what is left only near the limit', async () => {
    api(note('a'.repeat(18_999), 1));
    mount();
    const field = await screen.findByLabelText('Your note');
    expect(field).toHaveAccessibleDescription('Only you can read this note.');
    await userEvent.type(field, 'a');
    expect(field).toHaveAccessibleDescription(/1,000 characters left/);
  });

  it('leads with the title of the work as the way back to it', async () => {
    api(note('first', 3));
    mount();
    const title = workDetail().title;
    const back = await screen.findByRole('link', { name: new RegExp(`Back to .*${title}`) });
    expect(back).toHaveAttribute('href', '/works/w-op');
  });
});
