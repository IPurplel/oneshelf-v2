import { fireEvent, screen } from '@testing-library/react';
import { mockApi, problem, renderWithProviders } from '../../test';
import { PageImage } from './PageImage';

const SRC = '/api/units/u-1/pages/3';
const mount = (language: 'ar' | 'en' = 'en') =>
  renderWithProviders(
    <PageImage src={SRC} alt="Page 4 of 9" source="3asq" priority onSettled={vi.fn()} onRetry={vi.fn()} />,
    { language },
  );

describe('PageImage', () => {
  it('says the source removed the page when the server answers NOT_FOUND', async () => {
    mockApi([{ method: 'GET', path: SRC, status: 404, body: problem('NOT_FOUND', 404) }]);
    mount();
    fireEvent.error(screen.getByRole('img'));
    expect(await screen.findByText(/3asq.* no longer has this page/)).toBeInTheDocument();
    expect(screen.queryByText("This page didn't load.")).not.toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Try again' })).toBeInTheDocument();
  });

  it('says so in Arabic', async () => {
    mockApi([{ method: 'GET', path: SRC, status: 404, body: problem('NOT_FOUND', 404) }]);
    mount('ar');
    fireEvent.error(screen.getByRole('img'));
    expect(await screen.findByText(/لم تعد هذه الصفحة موجودة في .*3asq/)).toBeInTheDocument();
  });

  it('any other failure keeps the plain message', async () => {
    const api = mockApi([
      { method: 'GET', path: SRC, status: 503, body: problem('SOURCE_UNAVAILABLE', 503) },
    ]);
    mount();
    fireEvent.error(screen.getByRole('img'));
    await vi.waitFor(() => expect(api.calls).toHaveLength(1));
    expect(await screen.findByText("This page didn't load.")).toBeInTheDocument();
    expect(screen.queryByText(/no longer has/)).not.toBeInTheDocument();
  });
});
