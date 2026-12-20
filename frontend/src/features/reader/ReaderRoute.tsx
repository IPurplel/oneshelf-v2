import { useQuery } from '@tanstack/react-query';
import { useEffect } from 'react';
import { useParams, useSearchParams } from 'react-router';
import type { ReaderContext } from '../../api/types';
import { useT } from '../../i18n';
import { parseAt } from '../annotations/anchors';
import { ChromeAnchor } from './ChromeControls';
import { EpubReader } from './EpubReader';
import { PagesReader } from './PagesReader';
import { markOpen } from './perf';
import { InlineError, ReaderFrame, ReaderLoading } from './ReaderFrame';
import { readerContextQuery } from './readerApi';

/** `/read/:unitId`: loads the reader context (E29) and picks the reader for its `kind`. */
export default function ReaderRoute() {
  const { unitId = '' } = useParams();
  return <ReaderForUnit key={unitId} unitId={unitId} />;
}

function ReaderForUnit({ unitId }: { unitId: string }) {
  useEffect(() => markOpen(), []);
  const ctx = useQuery({ ...readerContextQuery(unitId), refetchOnWindowFocus: false });
  if (ctx.isError)
    return (
      <ReaderFrame backTo="/">
        <InlineError error={ctx.error} onRetry={() => void ctx.refetch()} />
      </ReaderFrame>
    );
  if (ctx.isPending) return <ReaderLoading />;
  return <ReaderByKind ctx={ctx.data} />;
}

const safeUrl = (url: string | null): string | null => (url && /^https?:\/\//i.test(url) ? url : null);

function ReaderByKind({ ctx }: { ctx: ReaderContext }) {
  const { t } = useT();
  // `?at=` (an encoded locator) opens at a bookmark.
  const [search] = useSearchParams();
  const at = parseAt(search.get('at'));
  const backTo = `/works/${ctx.work.id}`;
  if (ctx.kind === 'pages') return <PagesReader ctx={ctx} at={at} />;
  if (ctx.kind === 'epub') return <EpubReader ctx={ctx} at={at} />;
  const external = ctx.kind === 'external' ? safeUrl(ctx.unit.external_url) : null;
  return (
    <ReaderFrame backTo={backTo}>
      <div className="flex max-w-sm flex-col items-start gap-4">
        <p className="text-body">
          {ctx.kind === 'external' ? t('reader.external') : t('reader.unavailable')}
        </p>
        {external ? (
          <ChromeAnchor variant="primary" href={external}>
            {t('reader.external.open')}
          </ChromeAnchor>
        ) : null}
      </div>
    </ReaderFrame>
  );
}
