import { isValidPin, normalizeDigits } from './digits';

describe('normalizeDigits', () => {
  it('maps Arabic-Indic digits to ASCII', () => {
    expect(normalizeDigits('٠١٢٣٤٥٦٧٨٩')).toBe('0123456789');
  });
  it('maps Persian digits to ASCII', () => {
    expect(normalizeDigits('۰۱۲۳۴۵۶۷۸۹')).toBe('0123456789');
  });
  it('leaves ASCII digits and other text alone', () => {
    expect(normalizeDigits('12 ab ٣')).toBe('12 ab 3');
  });
});

describe('isValidPin', () => {
  it.each(['1234', '12345678', '٠٦٤٢', '۱۲۳۴۵۶'])('accepts %s', (pin) => {
    expect(isValidPin(pin)).toBe(true);
  });
  it.each(['', '123', '123456789', '12a4', '12 34', '١٢٣'])('rejects %j', (pin) => {
    expect(isValidPin(pin)).toBe(false);
  });
});
