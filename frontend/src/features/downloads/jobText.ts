import type { FileJob } from '../../api/types';
import type { I18n } from '../../i18n';
import { en, type StringKey } from '../../i18n/strings';

/** The unit of a row in its two parts, built like the work page's chapter label (`work.chapter`, `work.volume`):
 * the unit title, else the number, and the volume; `unit_label` only when it adds something. */
export function jobUnitParts(job: FileJob, t: I18n['t']): string[] {
  if (job.kind === 'import') return [t('downloads.import')];
  const name =
    job.unit_title ||
    (job.unit_number ? t('work.chapter', { n: job.unit_number }) : null) ||
    (job.unit_label && job.unit_label !== job.work_title ? job.unit_label : null);
  const volume = job.unit_volume ? t('work.volume', { n: job.unit_volume }) : null;
  return [name, volume].filter((part): part is string => Boolean(part));
}

/** The unit in one string, for accessible names and announcements; the row shows the parts side by side. */
export const jobUnitLabel = (job: FileJob, t: I18n['t']): string => jobUnitParts(job, t).join(' · ');

/** One sentence for a failed download, the engine code mapped to `downloads.failed.<CODE>`, `{source}` filled. */
export function jobFailedText(job: FileJob, source: string, t: I18n['t']): string {
  const raw = job.error_code ?? '';
  const code = raw.startsWith('PDF_') ? 'PDF_INVALID' : raw;
  const key = `downloads.failed.${code}` as StringKey;
  if (code && key in en) return t(key, { source: source || t('downloads.sourceFallback') });
  return t('downloads.failed.generic');
}
