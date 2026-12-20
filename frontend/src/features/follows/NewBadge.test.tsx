import { screen } from '@testing-library/react';
import { renderWithProviders } from '../../test';
import { NewBadge } from './NewBadge';

describe('NewBadge', () => {
  it('shows the count with a plural form in English', () => {
    renderWithProviders(<NewBadge count={3} />);
    expect(screen.getByText('3 new')).toBeInTheDocument();
  });

  it('uses the singular form for one', () => {
    renderWithProviders(<NewBadge count={1} />);
    expect(screen.getByText('1 new')).toBeInTheDocument();
  });

  it('uses the Arabic dual form for two', () => {
    renderWithProviders(<NewBadge count={2} />, { language: 'ar' });
    expect(screen.getByText('فصلان جديدان')).toBeInTheDocument();
  });

  it('renders nothing at 0', () => {
    const { container } = renderWithProviders(<NewBadge count={0} />);
    expect(container).toBeEmptyDOMElement();
  });

  it('uses the accent token only, no physical-direction classes, no truncation', () => {
    renderWithProviders(<NewBadge count={3} />);
    const el = screen.getByText('3 new');
    expect(el.className).toContain('bg-accent');
    expect(el.className).toContain('text-on-accent');
    expect(el.className).not.toMatch(/\b(left|right|ml|mr|pl|pr)-/);
    expect(el.className).not.toContain('truncate');
  });
});
