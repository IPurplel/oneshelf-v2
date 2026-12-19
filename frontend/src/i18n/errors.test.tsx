import { ApiError } from '../api/client';
import type { ErrorCode } from '../api/types';
import { ERROR_CODES } from '../api/types';
import { errorText } from './errors';
import { ar, en } from './strings';
import { createTranslator } from './translate';

const tEn = createTranslator('en', en).t;
const tAr = createTranslator('ar', ar).t;

const problem = (code: ErrorCode, extra: object = {}) =>
  new ApiError(400, code, 'detail text', {
    type: 'x',
    title: 'x',
    status: 400,
    code,
    detail: 'detail text',
    ...extra,
  });

describe('errorText', () => {
  it.each(ERROR_CODES)('has English and Arabic text for %s', (code) => {
    expect(errorText(problem(code), tEn)).not.toMatch(/^errors\./);
    expect(errorText(problem(code), tAr)).not.toMatch(/^errors\./);
  });
  it('maps NETWORK', () => {
    expect(errorText(new ApiError(0, 'NETWORK', '', null), tEn)).not.toMatch(/^errors\./);
  });
  it('never shows the raw server detail, except the INTERNAL correlation id', () => {
    expect(errorText(problem('SOURCE_FAILED'), tEn)).not.toContain('detail text');
    expect(errorText(new ApiError(500, 'INTERNAL', 'abc123', null), tEn)).toContain('abc123');
  });
  it('fills PIN_INVALID attempts and PIN_LOCKED minutes', () => {
    expect(errorText(problem('PIN_INVALID', { attempts_left: 3 }), tEn)).toContain('3');
    expect(errorText(problem('PIN_LOCKED', { retry_after: 300 }), tEn)).toContain('5');
  });
  it('falls back to a generic message for a non-ApiError', () => {
    expect(errorText(new Error('boom'), tEn)).not.toContain('boom');
  });
});
