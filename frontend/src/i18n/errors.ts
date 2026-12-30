import { ApiError } from '../api/client';
import type { I18n } from './index';
import type { StringKey } from './strings';
import type { Vars } from './translate';

/** The site answers, but only to people: the server never gets past that, a browser can. */
export const isVisitorCheck = (error: unknown) =>
  error instanceof ApiError && error.code === 'SOURCE_UNAVAILABLE' && error.body?.reason === 'visitor_check';

/** ApiError.code -> 'errors.<CODE>'. Raw server text is never shown; only the INTERNAL correlation id is. */
export function errorText(error: unknown, t: I18n['t'], vars: Vars = {}): string {
  if (!(error instanceof ApiError)) return t('errors.UNKNOWN');
  const retry = error.body?.retry_after;
  const all: Vars = {
    source: t('errors.thisSource'),
    id: error.detail,
    seconds: retry ?? 0,
    minutes: Math.max(1, Math.ceil((retry ?? 60) / 60)),
    attempts: error.body?.attempts_left ?? 0,
    ...vars,
  };
  if (isVisitorCheck(error)) return t('errors.visitorCheck', all);
  return t(`errors.${error.code}` as StringKey, all);
}
