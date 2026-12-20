import { screen } from '@testing-library/react';
import { renderWithProviders } from '../test';
import { Badge } from './Badge';

describe('Badge', () => {
  it('hides at 0', () => {
    const { container } = renderWithProviders(<Badge tone="count" count={0} />);
    expect(container).toBeEmptyDOMElement();
  });

  it('renders the count tone as an ink chip', () => {
    renderWithProviders(<Badge tone="count" count={5} />);
    expect(screen.getByText('5').className).toContain('bg-text');
  });

  it('renders the new tone as an accent chip with its own text', () => {
    renderWithProviders(
      <Badge tone="new" count={5}>
        5 new
      </Badge>,
    );
    const chip = screen.getByText('5 new');
    expect(chip.className).toContain('bg-accent');
    expect(chip.className).toContain('text-on-accent');
  });

  it('caps the count at 99+ and keeps it left-to-right in an Arabic UI', () => {
    renderWithProviders(<Badge tone="count" count={137} />, { language: 'ar' });
    const chip = screen.getByText('99+');
    expect(chip).toHaveAttribute('dir', 'ltr');
  });

  it('uses logical classes only and never truncates', () => {
    renderWithProviders(
      <Badge tone="new" count={3}>
        3 new
      </Badge>,
    );
    const cls = screen.getByText('3 new').className;
    expect(cls).not.toMatch(/\b(left|right|ml|mr|pl|pr)-/);
    expect(cls).not.toContain('truncate');
    expect(cls).toContain('whitespace-nowrap');
  });
});
