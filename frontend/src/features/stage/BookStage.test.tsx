import { fireEvent, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { member, mockApi, owner, renderWithProviders, sessionFor } from '../../test';
import { axeViolations } from '../../test/axe';
import { listing } from '../shelf/testdata';
import { BookStage } from './BookStage';
import { standingTitle } from './StandingBook';

const items = ['حيّ بن يقظان', 'Moby-Dick', 'كليلة ودمنة'].map((title, i) =>
  listing({
    source_id: '3asq',
    source_key: `k-${i}`,
    title,
    creator: i === 1 ? 'Herman Melville' : null,
    description: i === 1 ? 'A whale.' : null,
    languages: ['ar'],
    cover_id: `c-${i}`,
  }),
);
const mount = (language: 'ar' | 'en' = 'en', props: Partial<Parameters<typeof BookStage>[0]> = {}) =>
  renderWithProviders(
    <BookStage
      heading="Picks from your sites"
      items={items}
      pending={false}
      sourceName={() => 'العاشق'}
      {...props}
    />,
    {
      route: '/',
      path: '/',
      language,
      session: sessionFor(language === 'ar' ? owner : member),
      routes: [{ path: '/works/:id', element: <p>work reached</p> }],
    },
  );

describe('BookStage', () => {
  it('shows one work large, its place in the row, and the next ones as covers', () => {
    mount();
    expect(screen.getByRole('region', { name: 'Picks from your sites' })).toBeInTheDocument();
    expect(screen.getByRole('heading', { level: 3, name: 'حيّ بن يقظان' })).toBeInTheDocument();
    expect(screen.getByText('1 of 3')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /^Show .*Moby-Dick/ })).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /^Show .*حيّ بن يقظان/ })).toBeNull();
  });

  it('the arrows step one work at a time and go round', async () => {
    mount();
    await userEvent.click(screen.getByRole('button', { name: 'Next book' }));
    expect(screen.getByRole('heading', { level: 3, name: 'Moby-Dick' })).toBeInTheDocument();
    expect(screen.getByText('Herman Melville')).toBeInTheDocument();
    expect(screen.getByText('A whale.')).toBeInTheDocument();
    expect(screen.getByText('2 of 3')).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: 'Previous book' }));
    await userEvent.click(screen.getByRole('button', { name: 'Previous book' }));
    expect(screen.getByRole('heading', { level: 3, name: 'كليلة ودمنة' })).toBeInTheDocument();
  });

  it('a cover in the row brings that work forward; it never moves by itself', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    try {
      mount();
      await vi.advanceTimersByTimeAsync(60_000);
      expect(screen.getByRole('heading', { level: 3, name: 'حيّ بن يقظان' })).toBeInTheDocument();
    } finally {
      vi.useRealTimers();
    }
    await userEvent.click(screen.getByRole('button', { name: /^Show .*كليلة ودمنة/ }));
    expect(screen.getByText('3 of 3')).toBeInTheDocument();
  });

  it('the primary button resolves the work and opens its page', async () => {
    const api = mockApi([
      { method: 'POST', path: '/api/works/resolve', body: { work_id: 'w', track_id: 't', created: true } },
    ]);
    mount();
    await userEvent.click(screen.getByRole('button', { name: 'Open its page' }));
    expect(await screen.findByText('work reached')).toBeInTheDocument();
    expect(api.calls[0]?.body).toEqual({ source_id: '3asq', source_key: 'k-0', language: 'ar' });
  });

  it('colours the top bar while it is on screen, and gives the colour back', async () => {
    const view = mount();
    await waitFor(() => expect(document.documentElement).toHaveAttribute('data-stage'));
    view.unmount();
    expect(document.documentElement).not.toHaveAttribute('data-stage');
    expect(document.documentElement.style.getPropertyValue('--stage-tint')).toBe('');
  });

  it('holds its place while loading and is gone when there is nothing to show', () => {
    const view = mount('en', { items: [], pending: true });
    expect(view.container.querySelector('.os-stage')).not.toBeNull();
    view.unmount();
    expect(mount('en', { items: [] }).container.querySelector('.os-stage')).toBeNull();
    expect(document.documentElement).not.toHaveAttribute('data-stage');
  });

  it('a small cover is not blown up past what its pixels can carry', () => {
    const { container } = mount();
    const box = container.querySelector<HTMLElement>('.os-stage-cover');
    const img = container.querySelector<HTMLImageElement>('.os-stage-cover img') as HTMLImageElement;
    Object.defineProperty(img, 'naturalWidth', { value: 176, configurable: true });
    fireEvent.load(img);
    expect(box?.style.maxWidth).toBe('220px');
  });

  it('the author and the site are cut at their own end, in either language', () => {
    mount('ar', {
      items: [{ ...(items[1] as (typeof items)[number]), creator: 'U.S. Department of Agriculture' }],
      sourceName: () => 'UNT Comics',
    });
    // dir="auto" takes no notice of text inside a <bdi>, so the text has to be the element's own
    for (const text of ['U.S. Department of Agriculture', 'UNT Comics'])
      expect(screen.getByText(text)).toHaveAttribute('dir', 'auto');
  });

  it('the list is named beside the counter and each book says its site, once', () => {
    mount('en', { items: [items[0], items[1]] as typeof items });
    // the heading names the region and is read before the title; the eye gets the name beside the counter
    expect(screen.getByRole('heading', { level: 2, name: 'Picks from your sites' })).toHaveClass('sr-only');
    expect(screen.getByText('Picks from your sites', { selector: 'span' })).toHaveAttribute(
      'aria-hidden',
      'true',
    );
    expect(screen.getByText('العاشق')).toBeInTheDocument();
  });

  it('under Discover’s strip neither the list’s name nor the site is written again', () => {
    mount('en', { top: <p>sites</p> });
    expect(screen.getByRole('region', { name: 'Picks from your sites' })).toBeInTheDocument();
    expect(screen.queryByText('Picks from your sites', { selector: 'span' })).toBeNull();
    expect(screen.queryByText('العاشق')).toBeNull();
  });

  it('a site named after its author is not said twice', () => {
    mount('en', { items: items.slice(1, 2), sourceName: () => 'Herman Melville' });
    expect(screen.getAllByText('Herman Melville')).toHaveLength(1);
  });

  it('beside a cover on a phone too, a long title takes the next size down', () => {
    expect(standingTitle('Billy Bat')).toContain('text-title-2');
    expect(standingTitle('Outdoor Pastimes of an American Hunter')).toContain('text-title-3');
  });

  it('a long title takes a smaller size instead of being cut', () => {
    const title = 'The Ravages of Time: Records of the Three Kingdoms';
    mount('en', { items: [{ ...(items[0] as (typeof items)[number]), title }] });
    expect(screen.getByRole('heading', { level: 3, name: title })).toHaveClass(
      'text-title-1',
      'line-clamp-3',
    );
  });

  it('one work alone has no arrows', () => {
    mount('en', { items: items.slice(0, 1) });
    expect(screen.queryByRole('button', { name: 'Next book' })).toBeNull();
  });

  it.each(['ar', 'en'] as const)('passes axe (%s)', async (language) => {
    const { container } = mount(language);
    expect(await axeViolations(container)).toEqual([]);
  });
});
