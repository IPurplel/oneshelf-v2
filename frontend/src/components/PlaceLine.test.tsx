import { render as mount, screen } from '@testing-library/react';
import type { ReactElement } from 'react';
import { I18nProvider } from '../i18n';
import { PlaceLine } from './PlaceLine';

const render = (ui: ReactElement) => mount(<I18nProvider language="ar">{ui}</I18nProvider>);
const ribbon = (root: HTMLElement) => root.querySelector('[data-ribbon]');

describe('PlaceLine', () => {
  it('marks the place reached with a ribbon and says it as a percentage', () => {
    const { container } = render(<PlaceLine value={0.4} label="Read" />);
    const bar = screen.getByRole('progressbar', { name: 'Read' });
    expect(bar).toHaveAttribute('aria-valuenow', '40');
    expect(bar.style.getPropertyValue('--at')).toBe('0.4');
    expect(ribbon(container)).not.toBeNull();
  });

  it('a finished book keeps its line and has no ribbon', () => {
    const { container } = render(<PlaceLine value={1} label="Read" />);
    expect(screen.getByRole('progressbar')).toHaveAttribute('data-begun');
    expect(ribbon(container)).toBeNull();
  });

  it('a book not begun shows no line but still answers a screen reader', () => {
    const { container } = render(<PlaceLine value={0} label="Read" />);
    expect(screen.getByRole('progressbar')).not.toHaveAttribute('data-begun');
    expect(screen.getByRole('progressbar').children).toHaveLength(0);
    expect(ribbon(container)).toBeNull();
  });

  it('without a value it only keeps its room', () => {
    render(<PlaceLine value={null} />);
    expect(screen.queryByRole('progressbar')).toBeNull();
  });

  it('can leave the ribbon out, where another mark says the place', () => {
    const { container } = render(<PlaceLine value={0.4} label="Read" ribbon={false} />);
    expect(screen.getByRole('progressbar')).toHaveAttribute('aria-valuenow', '40');
    expect(ribbon(container)).toBeNull();
  });

  it('keeps a value outside 0..1 on the line', () => {
    render(<PlaceLine value={1.7} label="Read" />);
    expect(screen.getByRole('progressbar')).toHaveAttribute('aria-valuenow', '100');
  });
});
