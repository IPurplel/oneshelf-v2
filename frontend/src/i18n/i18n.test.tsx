import { render, screen } from '@testing-library/react';
import { I18nProvider, useT } from './index';
import { createTranslator } from './translate';

const dict = {
  'k.hello': 'Hello {name}',
  'k.items.one': '{n} item',
  'k.items.other': '{n} items',
  'k.arItems.zero': 'zero {n}',
  'k.arItems.one': 'one {n}',
  'k.arItems.two': 'two {n}',
  'k.arItems.few': 'few {n}',
  'k.arItems.many': 'many {n}',
  'k.arItems.other': 'other {n}',
};

describe('createTranslator', () => {
  it('replaces {placeholders}', () => {
    expect(createTranslator('en', dict).t('k.hello', { name: 'Sara' })).toBe('Hello Sara');
  });
  it('leaves an unknown key visible instead of throwing', () => {
    expect(createTranslator('en', dict).t('k.missing')).toBe('k.missing');
  });
  it('English plural forms, falling back to other', () => {
    const { tn } = createTranslator('en', dict);
    expect(tn('k.items', 1)).toBe('1 item');
    expect(tn('k.items', 0)).toBe('0 items');
    expect(tn('k.items', 5)).toBe('5 items');
  });
  it.each([
    [0, 'zero 0'],
    [1, 'one 1'],
    [2, 'two 2'],
    [3, 'few 3'],
    [11, 'many 11'],
    [100, 'other 100'],
  ])('Arabic plural for %d', (count, expected) => {
    expect(createTranslator('ar', dict).tn('k.arItems', count)).toBe(expected);
  });
  it('formats the injected {n} with Western digits', () => {
    expect(createTranslator('ar', dict).tn('k.arItems', 1200)).toBe('other 1,200');
  });
});

function Probe() {
  const { lang, dir, t } = useT();
  return (
    <p>
      {lang}/{dir}/{t('common.retry')}
    </p>
  );
}

describe('I18nProvider', () => {
  it('sets <html lang dir> for Arabic and switches back for English', () => {
    const { rerender } = render(
      <I18nProvider language="ar">
        <Probe />
      </I18nProvider>,
    );
    expect(document.documentElement.lang).toBe('ar');
    expect(document.documentElement.dir).toBe('rtl');
    expect(screen.getByText(/^ar\/rtl\//)).toBeInTheDocument();
    rerender(
      <I18nProvider language="en">
        <Probe />
      </I18nProvider>,
    );
    expect(document.documentElement.lang).toBe('en');
    expect(document.documentElement.dir).toBe('ltr');
    expect(screen.getByText('en/ltr/Try again')).toBeInTheDocument();
  });
});
