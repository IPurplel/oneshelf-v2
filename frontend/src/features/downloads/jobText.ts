import type { FileJob } from '../../api/types';
import type { I18n } from '../../i18n';
import { en, type StringKey } from '../../i18n/strings';

/** The unit line of a row, built like the work page's chapter label (`work.chapter`, `work.volume`):
 * the unit title, else the number, then the volume; `unit_label` only when it adds something. */
export function jobUnitLabel(job: FileJob, t: I18n['t']): string {
  if (job.kind === 'import') return t('downloads.import');
  const volume = job.unit_volume ? ` · ${t('work.volume', { n: job.unit_volume })}` : '';
  if (job.unit_title) return job.unit_title + volume;
  if (job.unit_number) return t('work.chapter', { n: job.unit_number }) + volume;
  if (job.unit_label && job.unit_label !== job.work_title) return job.unit_label + volume;
  return volume.replace(' · ', '');
}

/** One sentence for a failed download, the engine code mapped to `downloads.failed.<CODE>`, `{source}` filled. */
export function jobFailedText(job: FileJob, source: string, t: I18n['t']): string {
  const raw = job.error_code ?? '';
  const code = raw.startsWith('PDF_') ? 'PDF_INVALID' : raw;
  const key = `downloads.failed.${code}` as StringKey;
  if (code && key in en) return t(key, { source: source || t('downloads.sourceFallback') });
  return t('downloads.failed.generic');
}
