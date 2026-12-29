import type { ReactNode } from 'react';
import type { WorkSummary } from '../../api/types';
import type { I18n } from '../../i18n';
import { Creator } from './Creator';

/** The line under a title in a grid of the household's own works: the author, else what kind of work it is, so the line
 * the "⋯" sits on is not left empty under some books and not others. Nothing when neither is known. */
export function tileCaption(work: WorkSummary, t: I18n['t']): ReactNode {
  if (work.creator) return <Creator name={work.creator} />;
  return work.content_type === 'unknown' ? undefined : t(`smart.type.${work.content_type}`);
}
