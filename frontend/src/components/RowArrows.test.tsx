import { fireEvent, render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { I18nProvider } from '../i18n';
import { RowArrows, useRowArrows } from './RowArrows';

function Row({ site = 'a' }: { site?: string }) {
  const { ref, arrows } = useRowArrows<HTMLUListElement>();
  return (
    <>
      <RowArrows {...arrows} name="Manga" />
      <ul key={site} ref={ref} data-testid="row" />
    </>
  );
}
const sizes = (scroll: number, client: number) => {
  vi.spyOn(HTMLElement.prototype, 'scrollWidth', 'get').mockReturnValue(scroll);
  vi.spyOn(HTMLElement.prototype, 'clientWidth', 'get').mockReturnValue(client);
};
const mount = (language: 'ar' | 'en') =>
  render(
    <I18nProvider language={language}>
      <Row />
    </I18nProvider>,
  );

describe('RowArrows', () => {
  it.each([
    ['en', /^Next in/, 1],
    ['ar', /^التالي في/, -1],
  ] as const)('moves almost one screenful in reading direction (%s)', async (language, name, sign) => {
    sizes(3000, 1000);
    const scrollBy = vi.fn();
    HTMLElement.prototype.scrollBy = scrollBy as never;
    mount(language);
    await userEvent.click(screen.getByRole('button', { name }));
    const left = (scrollBy.mock.calls[0] as [ScrollToOptions])[0].left ?? 0;
    expect(Math.sign(left)).toBe(sign);
    expect(Math.abs(left)).toBeGreaterThan(700);
    expect(Math.abs(left)).toBeLessThan(1000);
  });

  it('says which end the row is at, without taking the focus away', () => {
    sizes(3000, 1000);
    mount('en');
    const prev = screen.getByRole('button', { name: 'Back in Manga' });
    const next = screen.getByRole('button', { name: 'Next in Manga' });
    expect(prev).toHaveAttribute('aria-disabled', 'true');
    expect(next).not.toHaveAttribute('aria-disabled');
    const row = screen.getByTestId('row');
    Object.defineProperty(row, 'scrollLeft', { value: 2000, configurable: true });
    fireEvent.scroll(row);
    expect(next).toHaveAttribute('aria-disabled', 'true');
    expect(prev).not.toHaveAttribute('aria-disabled');
    expect(next).not.toBeDisabled();
  });

  it('follows the row when it is replaced by another element', () => {
    sizes(3000, 1000);
    const at = (site: string) => (
      <I18nProvider language="en">
        <Row key="same" site={site} />
      </I18nProvider>
    );
    const view = render(at('a'));
    view.rerender(at('b'));
    const row = screen.getByTestId('row');
    Object.defineProperty(row, 'scrollLeft', { value: 500, configurable: true });
    fireEvent.scroll(row);
    expect(screen.getByRole('button', { name: 'Back in Manga' })).not.toHaveAttribute('aria-disabled');
  });

  it('its tooltips end at the button, so they never widen the page', () => {
    sizes(3000, 1000);
    mount('en');
    for (const button of screen.getAllByRole('button')) {
      expect(button.lastElementChild).toHaveClass('end-0');
      expect(button.lastElementChild).not.toHaveClass('mx-auto');
    }
  });

  it('is not there when everything fits', () => {
    sizes(900, 1000);
    mount('en');
    expect(screen.queryByRole('button')).toBeNull();
  });
});
